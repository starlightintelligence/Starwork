"""OS automation module for Starwork.

Uses pyautogui for mouse/keyboard control, Pillow for screenshots,
OpenCV for image matching, pytesseract for OCR text finding,
and pygetwindow for window management.

All actions check the abort event before executing.
"""

import asyncio
import base64
import io
import os
import sys

try:
    import pyautogui

    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0.1
except ImportError:
    pyautogui = None

try:
    from PIL import Image
except ImportError:
    Image = None

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None
    np = None

try:
    import pytesseract
except ImportError:
    pytesseract = None

# Auto-configure pytesseract to use bundled Tesseract if available
if pytesseract is not None:
    _tesseract_dir = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "tesseract"
    )
    if sys.platform == "win32":
        _tesseract_bin = os.path.join(_tesseract_dir, "tesseract.exe")
    else:
        _tesseract_bin = os.path.join(_tesseract_dir, "tesseract")
    if os.path.isfile(_tesseract_bin):
        pytesseract.pytesseract.tesseract_cmd = _tesseract_bin
        # Set TESSDATA_PREFIX so Tesseract can find trained data
        _tessdata = os.path.join(_tesseract_dir, "tessdata")
        if os.path.isdir(_tessdata):
            os.environ.setdefault("TESSDATA_PREFIX", _tessdata)

try:
    if sys.platform == "win32":
        import pygetwindow as gw
    else:
        gw = None
except ImportError:
    gw = None

import overlay
import audit_log
import permissions


KEY_NAMES = {"control": "ctrl", "windows": "win", "cmd": "win", "command": "win", "super": "win", "meta": "win",
             "option": "alt", "del": "delete", "ins": "insert", "spacebar": "space", "return": "enter",
             "arrowup": "up", "arrowdown": "down", "arrowleft": "left", "arrowright": "right"}


def _key(name):
    """The name pyautogui knows. It ignores any other one without a word."""
    key = str(name).lower()
    if len(key) > 1:
        key = key.replace("_", "").replace("-", "").replace(" ", "")
    key = KEY_NAMES.get(key, key)
    if not pyautogui.isValidKey(key):
        raise ValueError("Unknown key")
    return key


def _screen():
    """All monitors as one picture, and where its corner is in mouse coordinates."""
    import ctypes
    from PIL import ImageGrab

    left, top = (ctypes.windll.user32.GetSystemMetrics(n) for n in (76, 77))
    return ImageGrab.grab(all_screens=True), left, top


def _find_words(data, text):
    """The box around `text` on one line: whole words first, then a part of a single word."""
    wanted = text.casefold().split()
    if not wanted:
        return None
    lines = {}
    for i, word in enumerate(data["text"]):
        if word.strip():
            place = tuple(data[k][i] for k in ("block_num", "par_num", "line_num"))
            lines.setdefault(place, []).append((word.strip().casefold(), i))

    def same(found, word):
        return found == word or found.strip(".,:;!?()[]\"'…") == word

    def box(hits):
        left, top = min(data["left"][i] for i in hits), min(data["top"][i] for i in hits)
        right = max(data["left"][i] + data["width"][i] for i in hits)
        bottom = max(data["top"][i] + data["height"][i] for i in hits)
        return left, top, right - left, bottom - top, " ".join(data["text"][i].strip() for i in hits)

    for line in lines.values():
        for at in range(len(line) - len(wanted) + 1):
            part = line[at : at + len(wanted)]
            if all(same(found, word) for (found, _), word in zip(part, wanted)):
                return box([i for _, i in part])
    if len(wanted) == 1 and len(wanted[0]) > 1:
        for line in lines.values():
            for found, i in line:
                if wanted[0] in found:
                    return box([i])
    return None


def _check_available() -> dict | None:
    """Check if automation dependencies are available."""
    if pyautogui is None:
        return {
            "status": "error",
            "error": "pyautogui not installed. Run: pip install pyautogui",
        }
    if Image is None:
        return {
            "status": "error",
            "error": "Pillow not installed. Run: pip install Pillow",
        }
    return None


def _check_abort() -> dict | None:
    """Check if the user pressed ESC to abort."""
    if overlay.is_aborted():
        return {"status": "aborted", "error": "Automation aborted by user (ESC)"}
    return None


def _window_at(x, y):
    # The bridge supports window discovery on Windows only. Check the
    # topmost window at the point, including when another window overlaps.
    import ctypes
    from ctypes import wintypes

    api = ctypes.windll.user32
    api.WindowFromPoint.argtypes = [wintypes.POINT]
    api.WindowFromPoint.restype = wintypes.HWND
    api.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    api.GetAncestor.restype = wintypes.HWND
    return api.GetAncestor(api.WindowFromPoint(wintypes.POINT(x, y)), 2)  # GA_ROOT


def _check_input_target(*points):
    if not permissions.get_app_allowlist():
        return
    window = gw.getActiveWindow() if gw else None
    if not window or not permissions.target_allowed("os_key", "", window.title):
        raise PermissionError("Active window is not allowed")
    for x, y in points:
        if (
            type(x) is not int
            or type(y) is not int
            or not window.left <= x < window.right
            or not window.top <= y < window.bottom
            or _window_at(x, y) != window._hWnd
        ):
            raise PermissionError("Pointer target is not the allowed window")


def _get_active_window_title() -> str:
    """Get the active window title for audit logging."""
    if gw is None:
        return ""
    try:
        w = gw.getActiveWindow()
        return w.title if w else ""
    except Exception:
        return ""


async def execute_screenshot(region: str = "") -> dict:
    """Capture a screenshot of the full screen or a region.

    Args:
        region: Optional "x,y,w,h" to capture a specific area.

    Returns:
        dict with base64-encoded PNG image and dimensions.
    """
    err = _check_available()
    if err:
        return err
    err = _check_abort()
    if err:
        return err

    try:
        from PIL import ImageGrab

        box = None
        if region:
            x, y, w, h = [int(p.strip()) for p in region.split(",")]
            if min(w, h) <= 0 or w * h > 20000000:
                raise ValueError()
            box = (x, y, x + w, y + h)
        shot = ImageGrab.grab(bbox=box, all_screens=True)
        if not box:
            import ctypes

            x, y = (ctypes.windll.user32.GetSystemMetrics(n) for n in (76, 77))
        buf = io.BytesIO()
        kind = "PNG"
        shot.save(buf, format=kind)
        if buf.tell() > 6_000_000:  # Several large monitors would break the connection.
            kind, buf = "JPEG", io.BytesIO()
            shot.convert("RGB").save(buf, format=kind, quality=85)
        img_data = base64.b64encode(buf.getvalue()).decode("utf-8")

        audit_log.log_action("screenshot", region or "full")

        return {
            "status": "ok",
            "image": img_data,
            "mime_type": "image/" + kind.lower(),
            "origin": [x, y],
            "width": shot.width,
            "height": shot.height,
        }
    except Exception as e:
        return {"status": "error", "error": str(e)}


async def execute_click(x: int, y: int, button: str = "left", clicks: int = 1) -> dict:
    """Click at the given screen coordinates.

    Args:
        x: X coordinate.
        y: Y coordinate.
        button: "left", "right", or "middle".
        clicks: Number of clicks (1=single, 2=double).
    """
    err = _check_available()
    if err:
        return err
    err = _check_abort()
    if err:
        return err

    try:
        overlay.update_text(f"Click {button} at ({x}, {y})")
        if permissions.get_app_allowlist():
            for _ in range(clicks):
                _check_input_target((x, y))
                pyautogui.click(x=x, y=y, button=button)
        else:
            pyautogui.click(x=x, y=y, button=button, clicks=clicks)
        win = _get_active_window_title()
        audit_log.log_action("click", f"({x}, {y}) {button} x{clicks}", win)
        return {"status": "ok", "x": x, "y": y, "button": button, "clicks": clicks}
    except Exception as e:
        return {"status": "error", "error": str(e)}


async def execute_type(text: str, interval: float = 0.0) -> dict:
    """Type text at the current cursor focus.

    Args:
        text: The text to type.
        interval: Delay between keystrokes in seconds.
    """
    err = _check_available()
    if err:
        return err
    err = _check_abort()
    if err:
        return err

    try:
        overlay.update_text(f"Typing {len(text)} characters")
        window = gw.getActiveWindow() if gw else None
        start_pointer = pyautogui.position()
        for char in text:
            cur = pyautogui.position()
            if (
                isinstance(cur, tuple)
                and abs(cur[0] - start_pointer[0]) + abs(cur[1] - start_pointer[1]) > 18
            ):
                overlay._on_esc()
                return {"status": "aborted"}
            if overlay.is_aborted():
                return {"status": "aborted"}
            _check_input_target()
            if window and getattr(gw.getActiveWindow(), "_hWnd", None) != window._hWnd:
                return {"status": "aborted"}
            if sys.platform == "win32" and char not in ("\n", "\t"):
                from pywinauto.win32functions import SendInput
                from pywinauto.win32structures import INPUT
                import ctypes

                raw = char.encode("utf-16-le")
                for i in range(0, len(raw), 2):
                    for flags in (4, 6):
                        event = INPUT()
                        event.type = 1
                        event.ki.wScan = int.from_bytes(raw[i : i + 2], "little")
                        event.ki.dwFlags = flags
                        if not SendInput(1, ctypes.byref(event), ctypes.sizeof(event)):
                            raise OSError()
            else:
                pyautogui.write(char, _pause=False)
            await asyncio.sleep(max(0, min(interval, 1)))
        audit_log.log_action("type", f"{len(text)} characters")
        return {"status": "ok"}
    except Exception as e:
        return {"status": "error", "error": str(e)}


async def execute_key(key: str, duration_ms: int = 100) -> dict:
    """Press and hold a single key.

    Args:
        key: Key name (e.g. "enter", "escape", "tab", "f5").
        duration_ms: How long to hold the key in milliseconds.
    """
    err = _check_available()
    if err:
        return err
    err = _check_abort()
    if err:
        return err

    try:
        overlay.update_text(f"Key: {key}")
        if type(duration_ms) not in (int, float) or not 0 <= duration_ms <= 10000:
            return {"status": "error", "error": "Key duration must be 0–10000 ms"}
        key = _key(key)
        _check_input_target()
        try:
            pyautogui.keyDown(key)
            await asyncio.sleep(duration_ms / 1000.0)
        finally:
            pyautogui.keyUp(key)
        win = _get_active_window_title()
        audit_log.log_action("key", f"{key} ({duration_ms}ms)", win)
        return {"status": "ok", "key": key, "duration_ms": duration_ms}
    except Exception as e:
        return {"status": "error", "error": str(e)}


async def execute_hotkey(keys: list[str]) -> dict:
    """Press a key combination (e.g. ["ctrl", "c"]).

    Args:
        keys: List of keys to press together.
    """
    err = _check_available()
    if err:
        return err
    err = _check_abort()
    if err:
        return err

    try:
        keys = [_key(key) for key in keys]
        if not keys:
            raise ValueError("No keys")
        combo = "+".join(keys)
        overlay.update_text(f"Hotkey: {combo}")
        _check_input_target()
        pyautogui.hotkey(*keys)
        win = _get_active_window_title()
        audit_log.log_action("hotkey", combo, win)
        return {"status": "ok", "keys": keys}
    except Exception as e:
        return {"status": "error", "error": str(e)}


async def execute_scroll(amount: int, x: int = 0, y: int = 0) -> dict:
    """Scroll the mouse wheel.

    Args:
        amount: Scroll amount (positive=down, negative=up).
        x: X coordinate to scroll at (0 = current position).
        y: Y coordinate to scroll at (0 = current position).
    """
    err = _check_available()
    if err:
        return err
    err = _check_abort()
    if err:
        return err

    try:
        overlay.update_text(f"Scroll {amount}")
        if x and y:
            _check_input_target((x, y))
            pyautogui.moveTo(x, y)
        else:
            if permissions.get_app_allowlist():
                _check_input_target(tuple(int(n) for n in pyautogui.position()))
        # Windows counts 120 for each notch of the wheel, and up is positive.
        pyautogui.scroll(-max(-100, min(int(amount), 100)) * 120)
        audit_log.log_action("scroll", str(amount))
        return {"status": "ok", "amount": amount}
    except Exception as e:
        return {"status": "error", "error": str(e)}


async def execute_move(x: int, y: int) -> dict:
    """Move the mouse to the given coordinates without clicking.

    Args:
        x: X coordinate.
        y: Y coordinate.
    """
    err = _check_available()
    if err:
        return err
    err = _check_abort()
    if err:
        return err

    try:
        _check_input_target((x, y))
        pyautogui.moveTo(x, y)
        audit_log.log_action("move", f"({x}, {y})")
        return {"status": "ok", "x": x, "y": y}
    except Exception as e:
        return {"status": "error", "error": str(e)}


async def execute_drag(
    x1: int, y1: int, x2: int, y2: int, duration: float = 0.5
) -> dict:
    """Drag from one point to another.

    Args:
        x1: Start X.
        y1: Start Y.
        x2: End X.
        y2: End Y.
        duration: Drag duration in seconds.
    """
    err = _check_available()
    if err:
        return err
    err = _check_abort()
    if err:
        return err

    try:
        overlay.update_text(f"Drag ({x1},{y1}) -> ({x2},{y2})")
        _check_input_target((x1, y1), (x2, y2))
        pyautogui.moveTo(x1, y1)
        _check_input_target((x1, y1), (x2, y2))
        if not 0 <= duration <= 10:
            raise ValueError()
        steps = max(1, int(duration * 40))
        try:
            pyautogui.mouseDown(_pause=False)
            last = (x1, y1)
            for step in range(1, steps + 1):
                pointer = pyautogui.position()
                if abs(pointer[0] - last[0]) + abs(pointer[1] - last[1]) > 18:
                    overlay._on_esc()
                    return {"status": "aborted"}
                if overlay.is_aborted():
                    return {"status": "aborted"}
                point = (
                    round(x1 + (x2 - x1) * step / steps),
                    round(y1 + (y2 - y1) * step / steps),
                )
                _check_input_target(point)
                pyautogui.moveTo(*point, _pause=False)
                last = point
                await asyncio.sleep(duration / steps)
        finally:
            pyautogui.mouseUp(_pause=False)
        audit_log.log_action("drag", f"({x1},{y1})->({x2},{y2})")
        return {"status": "ok", "x1": x1, "y1": y1, "x2": x2, "y2": y2}
    except Exception as e:
        return {"status": "error", "error": str(e)}


async def execute_find_image(image_b64: str, confidence: float = 0.8) -> dict:
    """Find a sub-image on screen using OpenCV template matching.

    Args:
        image_b64: Base64-encoded PNG image to search for.
        confidence: Match confidence threshold (0-1).

    Returns:
        dict with center coordinates (x, y) of the best match, or not_found=True.
    """
    err = _check_available()
    if err:
        return err
    err = _check_abort()
    if err:
        return err

    if cv2 is None or np is None:
        return {
            "status": "error",
            "error": "opencv-python-headless not installed. Run: pip install opencv-python-headless numpy",
        }

    try:
        if len(image_b64) > 4 * 1024 * 1024:
            return {"status": "error", "error": "Template image too large"}
        template_bytes = base64.b64decode(image_b64, validate=True)
        with Image.open(io.BytesIO(template_bytes), formats=["PNG", "JPEG"]) as source:
            if source.width * source.height > 16_000_000:
                return {"status": "error", "error": "Template dimensions too large"}
            template = cv2.cvtColor(
                np.asarray(source.convert("RGB")), cv2.COLOR_RGB2BGR
            )

        screenshot, off_x, off_y = _screen()
        screen_np = np.array(screenshot.convert("RGB"))
        screen_np = cv2.cvtColor(screen_np, cv2.COLOR_RGB2BGR)

        th, tw = template.shape[:2]
        sh, sw = screen_np.shape[:2]
        if tw > sw or th > sh:
            return {"status": "ok", "not_found": True}

        result = cv2.matchTemplate(screen_np, template, cv2.TM_CCOEFF_NORMED)
        min_val, max_val, min_loc, max_loc = cv2.minMaxLoc(result)

        if max_val >= confidence:
            cx = max_loc[0] + tw // 2 + off_x
            cy = max_loc[1] + th // 2 + off_y
            audit_log.log_action(
                "find_image", f"found at ({cx}, {cy}) conf={max_val:.2f}"
            )
            return {
                "status": "ok",
                "found": True,
                "x": cx,
                "y": cy,
                "confidence": round(max_val, 3),
            }
        else:
            audit_log.log_action("find_image", f"not found (best={max_val:.2f})")
            return {
                "status": "ok",
                "not_found": True,
                "best_confidence": round(max_val, 3),
            }
    except Exception as e:
        return {"status": "error", "error": str(e)}


async def execute_find_text(text: str) -> dict:
    """Find text on screen using OCR (pytesseract).

    Args:
        text: The text to search for on screen.

    Returns:
        dict with bounding box coordinates of the found text, or not_found=True.
    """
    err = _check_available()
    if err:
        return err
    err = _check_abort()
    if err:
        return err

    if pytesseract is None:
        return {
            "status": "error",
            "error": "pytesseract not installed. Run: pip install pytesseract (also requires Tesseract OCR engine on your OS)",
        }

    try:
        screenshot, off_x, off_y = _screen()
        data = await asyncio.to_thread(
            pytesseract.image_to_data,
            screenshot,
            lang="eng+tur"
            if os.path.exists(
                os.path.join(os.environ.get("TESSDATA_PREFIX", ""), "tur.traineddata")
            )
            else "eng",
            output_type=pytesseract.Output.DICT,
            timeout=12,
        )

        if found := _find_words(data, text):
            x, y, w, h, words = found
            x, y = x + off_x, y + off_y
            audit_log.log_action("find_text")
            return {
                "status": "ok",
                "found": True,
                "x": x + w // 2,
                "y": y + h // 2,
                "left": x,
                "top": y,
                "width": w,
                "height": h,
                "matched_word": words,
            }

        audit_log.log_action("find_text")
        return {"status": "ok", "not_found": True}
    except Exception as e:
        return {"status": "error", "error": str(e)}


async def execute_list_windows() -> dict:
    """List all open windows with titles and positions.

    Returns:
        dict with a list of window info dicts.
    """
    if gw is None:
        return {
            "status": "error",
            "error": "pygetwindow not installed or not supported on this platform. Run: pip install pygetwindow",
        }

    try:
        windows = gw.getAllWindows()
        active = getattr(gw.getActiveWindow(), "_hWnd", None)
        result = []
        for w in windows:
            if not w.title.strip() or not w.visible:
                continue
            result.append(
                {
                    "title": w.title,
                    "left": w.left,
                    "top": w.top,
                    "width": w.width,
                    "height": w.height,
                    "is_active": w._hWnd == active,
                }
            )
        return {"status": "ok", "windows": result}
    except Exception as e:
        return {"status": "error", "error": str(e)}


async def execute_focus_window(title: str, exact: bool = False) -> dict:
    """Focus/activate a window by title (fuzzy match).

    Args:
        title: Window title to search for (case-insensitive partial match).
    """
    if gw is None:
        return {
            "status": "error",
            "error": "pygetwindow not installed or not supported on this platform",
        }

    try:
        import windows

        wanted = title.casefold().strip()
        if not wanted:
            return {"status": "ok", "not_found": True}
        found = [w for w in gw.getAllWindows() if w.visible and (
            w.title.casefold() == wanted if exact else wanted in w.title.casefold())]
        found.sort(key=lambda w: w.title.casefold() != wanted)
        if not found:
            return {"status": "ok", "not_found": True}
        if not await asyncio.to_thread(windows.bring_up, found[0]._hWnd):
            return {"status": "error", "error": "Focus did not change"}
        audit_log.log_action("focus_window", found[0].title)
        return {"status": "ok", "title": found[0].title}
    except Exception as e:
        return {"status": "error", "error": str(e)}


async def execute_get_active_window() -> dict:
    """Get the currently active window info.

    Returns:
        dict with active window title and bounds.
    """
    if gw is None:
        return {
            "status": "error",
            "error": "pygetwindow not installed or not supported on this platform",
        }

    try:
        w = gw.getActiveWindow()
        if w is None:
            return {"status": "ok", "title": "", "not_found": True}
        return {
            "status": "ok",
            "title": w.title,
            "left": w.left,
            "top": w.top,
            "width": w.width,
            "height": w.height,
        }
    except Exception as e:
        return {"status": "error", "error": str(e)}
