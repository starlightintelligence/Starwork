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
    sent = next_capture = 0
    while True:
        if client.sharing and client.share_until <= time.monotonic():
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
        now = time.monotonic()
        if not _viewing(client, now):
            previous = None
            next_capture = 0
        elif now >= next_capture:
            session = (client.share_until, client.view_generation)
            try:
                image = await asyncio.to_thread(frame)
            except Exception:
                if session == (client.share_until, client.view_generation):
                    client.sharing = False
                continue
            now = time.monotonic()
            if session != (client.share_until, client.view_generation) or not _viewing(client, now):
                previous = image = None
                next_capture = 0
                continue
            next_capture = now + 1.5
            if len(image) < 180000:
                fingerprint = hash(image)
                if fingerprint != previous or now - sent > 3:
                    previous, sent = fingerprint, now
                    await ws.send(json.dumps({"type": "frame", "image": image}))
            image = None
        # Status and Stop should not have to wait for the next frame.
        await asyncio.sleep(0.3)


def _viewing(client, now):
    return client.sharing and not client.paused and now < min(client.watch_until, client.share_until)
