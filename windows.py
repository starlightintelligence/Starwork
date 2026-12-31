"""Bring a window to the front. Windows ignores a program in the background that just asks."""

import time


def owner(handle):
    import win32gui
    import win32process

    if not handle or not win32gui.IsWindow(handle):
        return None
    return win32process.GetWindowThreadProcessId(handle)


def bring_up(handle):
    """True once the window really is in front."""
    import win32api
    import win32con
    import win32gui

    if not owner(handle):
        return False
    if win32gui.IsIconic(handle):
        win32gui.ShowWindow(handle, win32con.SW_RESTORE)
    for attempt in range(3):
        if win32gui.GetForegroundWindow() == handle:
            return True
        try:
            if attempt:
                # The program that got the last key may choose the front window. This key does nothing.
                win32api.keybd_event(0xE8, 0, 0, 0)
                win32api.keybd_event(0xE8, 0, win32con.KEYEVENTF_KEYUP, 0)
            win32gui.SetForegroundWindow(handle)
        except win32gui.error:
            pass
        until = time.monotonic() + 0.4
        while time.monotonic() < until:
            if win32gui.GetForegroundWindow() == handle:
                return True
            time.sleep(0.03)
    return False
