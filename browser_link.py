"""Single-use requests relayed through a user-opened Chromium extension."""

import asyncio
import json
import os
from pathlib import Path
import re
import struct
import sys
import time
import uuid

ROOT = Path(os.getenv("LOCALAPPDATA", str(Path.home()))) / "Starwork" / "browser"


def register(extension):
    import winreg

    if not re.fullmatch("[a-p]{32}", extension) or not getattr(sys, "frozen", False):
        raise ValueError()
    ROOT.mkdir(parents=True, exist_ok=True)
    manifest = ROOT / "host.json"
    manifest.write_text(
        json.dumps(
            dict(
                name="org.starlightapp.starwork",
                description="Starwork",
                path=sys.executable,
                type="stdio",
                allowed_origins=[f"chrome-extension://{extension}/"],
            )
        ),
        encoding="utf8",
    )
    for brand in ("Google\\Chrome", "Microsoft\\Edge", "Chromium"):
        with winreg.CreateKey(
            winreg.HKEY_CURRENT_USER,
            f"Software\\{brand}\\NativeMessagingHosts\\org.starlightapp.starwork",
        ) as key:
            winreg.SetValueEx(key, None, 0, winreg.REG_SZ, str(manifest))


async def request(msg, stop):
    from project import atomic

    ROOT.mkdir(parents=True, exist_ok=True)
    key = uuid.uuid4().hex
    cmd, reply = ROOT / (key + ".request"), ROOT / (key + ".reply")
    body = {k: msg.get(k, "") for k in ("action", "name", "text")}
    if (
        body["action"] not in ("inspect", "invoke", "fill", "wait")
        or len(body["text"]) > 4000
    ):
        raise ValueError()
    atomic(cmd, json.dumps({**body, "key": key, "expires": time.time() + 60}).encode())
    try:
        for _ in range(300):
            if stop():
                return {"status": "aborted"}
            if reply.exists():
                return json.loads(reply.read_bytes())
            await asyncio.sleep(0.2)
        return {"status": "denied"}
    finally:
        cmd.unlink(missing_ok=True)
        reply.unlink(missing_ok=True)


def native():
    from project import atomic
    import msvcrt

    msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
    msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)

    def receive():
        (size,) = struct.unpack("<I", sys.stdin.buffer.read(4))
        if size > 150000:
            raise ValueError()
        return json.loads(sys.stdin.buffer.read(size))

    def send(value):
        buf = json.dumps(value).encode()
        sys.stdout.buffer.write(struct.pack("<I", len(buf)) + buf)
        sys.stdout.buffer.flush()

    if receive().get("type") != "next":
        return
    for path in ROOT.glob("*.request"):
        cmd = json.loads(path.read_bytes())
        if cmd["expires"] < time.time():
            path.unlink(missing_ok=True)
            continue
        send(cmd)
        if (
            receive().get("key") != cmd["key"]
            or not path.exists()
            or cmd["expires"] < time.time()
        ):
            return
        # Claim once. A lost result never reopens this action.
        path.unlink()
        send({"ready": True})
        result = receive()
        if result.get("status") in ("ok", "error", "denied"):
            atomic(
                path.with_suffix(".reply"),
                json.dumps(
                    {"status": result["status"], "result": result.get("result")}
                ).encode(),
            )
        send({"done": True})
        return
    send({"empty": True})
