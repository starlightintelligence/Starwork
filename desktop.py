"""Local UI Automation and explicitly shared screen previews."""

import asyncio
import base64
import io
import time

from version import APP_VERSION


def controls(msg, stop, handle):
    import pythoncom

    pythoncom.CoInitialize()
    try:
        import win32gui
        from pywinauto import Desktop
        from permissions import target_allowed

        action, name = msg["action"], msg.get("name", "")
        deadline = time.monotonic() + 8

        def check():
            if (
                stop()
                or not handle
                or win32gui.GetForegroundWindow() != handle
                or not target_allowed("os_control", "", win32gui.GetWindowText(handle))
            ):
                raise InterruptedError()

        check()
        window = Desktop(backend="uia").window(handle=handle).wrapper_object()
        while True:
            check()
            items, targets = [], []
            for element in window.descendants(depth=8)[:400]:
                try:
                    if (
                        not element.is_visible()
                        or element.element_info.element.CurrentIsPassword
                    ):
                        continue
                    label = element.window_text()
                    if not label:
                        continue
                    items.append([element.element_info.control_type, label[:160]])
                    if label == name and element.is_enabled():
                        targets.append(element)
                except Exception:
                    continue
            if action == "inspect":
                return items[:120]
            if len(targets) == 1:
                break
            if action != "wait" or time.monotonic() >= deadline:
                raise ValueError()
            time.sleep(0.25)
        check()
        element = targets[0]
        if action == "invoke":
            element.invoke()
        elif action == "fill":
            element.iface_value.SetValue(msg["text"])
            if element.iface_value.CurrentValue != msg["text"]:
                raise ValueError()
        elif action != "wait":
            raise ValueError()
        return {
            "action": action,
            "name": name,
            "foreground": win32gui.GetWindowText(win32gui.GetForegroundWindow()),
        }
    finally:
        pythoncom.CoUninitialize()


def frame():
    from PIL import ImageGrab

    image = ImageGrab.grab(all_screens=True)
    image.thumbnail((960, 600))
    buf = io.BytesIO()
    image.convert("RGB").save(buf, "JPEG", quality=48)
    return base64.b64encode(buf.getvalue()).decode()


async def status(client, ws):
    import json

    last = None
    previous = None
    sent = 0
    while True:
        if client.sharing and client.share_until < time.monotonic():
            client.sharing = False
        current = dict(
            type="status",
            mode=client.mode,
            machine_name=client.machine_name,
            app=APP_VERSION,
            paused=client.paused,
            sharing=client.sharing,
            project=client.project.root.name if client.project else "",
            activity=client.activity,
        )
        if last != current:
            await ws.send(json.dumps(current))
            last = current
        if (
            client.sharing
            and not client.paused
            and time.monotonic() < client.watch_until
        ):
            try:
                image = await asyncio.to_thread(frame)
            except Exception:
                client.sharing = False
                continue
            if (
                client.sharing
                and not client.paused
                and len(image) < 180000
                and (image != previous or time.monotonic() - sent > 3)
            ):
                previous, sent = image, time.monotonic()
                await ws.send(json.dumps({"type": "frame", "image": image}))
            await asyncio.sleep(1.2)
        await asyncio.sleep(0.3)
