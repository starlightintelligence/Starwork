"""Open an app, a file or a web page, and say honestly whether that worked."""

import contextlib
import os
from pathlib import Path
import re
import shutil
import sys

ERROR_FILE_NOT_FOUND = (2, 3)


@contextlib.contextmanager
def own_libraries():
    """A packaged app points Windows at its own DLL folder. Programs it starts must not inherit that."""
    inside = getattr(sys, "_MEIPASS", None)
    if not inside:
        yield
        return
    import ctypes

    put = ctypes.windll.kernel32.SetDllDirectoryW
    put(None)
    try:
        yield
    finally:
        put(inside)


def app_paths(name):
    """Where Windows has an app registered under this name, for example chrome."""
    import winreg

    name = name if name.lower().endswith(".exe") else name + ".exe"
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        with contextlib.suppress(OSError):
            key = r"Software\Microsoft\Windows\CurrentVersion\App Paths" + "\\" + name
            found = os.path.expandvars(winreg.QueryValue(root, key)).strip('"')
            if os.path.isfile(found):
                yield found


def split(command):
    """(program, rest as typed). `start chrome x` means the same as `chrome x`."""
    text = command.strip()
    start = re.match(r'(?:cmd(?:\.exe)?\s+/c\s+)?start\s+(?:"[^"]*"\s+(?=\S))?(?:/b\s+)?', text, re.I)
    if start:
        # In `start "C:\a b.exe"` the quoted part is a title for Windows, but never what was meant.
        text = text[start.end():]
    if re.match(r"https?://\S+$", text.strip('"'), re.I):
        return text.strip('"'), ""
    if os.path.exists(text):  # A path with spaces and no quotes.
        return text, ""
    if text.startswith('"'):
        program, _, rest = text[1:].partition('"')
    else:
        program, _, rest = text.partition(" ")
    return program, rest.strip()


def resolve(program):
    if re.match(r"[a-z][a-z0-9+.-]+:", program, re.I) or os.path.dirname(program):
        return program  # An address such as https: or ms-settings:, or a path.
    # The project folder is never searched for programs: a file there may be named like one.
    old = os.environ.get("NoDefaultCurrentDirectoryInExePath")
    os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"
    try:
        return next(app_paths(program), None) or shutil.which(program) or program
    finally:
        if old is None:
            del os.environ["NoDefaultCurrentDirectoryInExePath"]
        else:
            os.environ["NoDefaultCurrentDirectoryInExePath"] = old


def launch(command, cwd=""):
    import pywintypes
    import win32con
    import win32event
    import win32process
    from win32com.shell import shell, shellcon

    program, rest = split(command)
    if not program:
        return {"status": "error", "reason": "not_found"}
    try:
        with own_libraries():
            started = shell.ShellExecuteEx(
                fMask=shellcon.SEE_MASK_NOCLOSEPROCESS | shellcon.SEE_MASK_FLAG_NO_UI,
                lpFile=resolve(program),
                lpParameters=rest,
                lpDirectory=cwd if os.path.isdir(cwd) else str(Path.home()),
                nShow=win32con.SW_SHOWNORMAL,
            )
    except pywintypes.error as e:
        return {"status": "error", "reason": "not_found" if e.winerror in ERROR_FILE_NOT_FOUND else "failed"}
    process = started.get("hProcess")
    # A browser that is already open passes the page on and ends with 0.
    if process and win32event.WaitForSingleObject(process, 1500) == win32event.WAIT_OBJECT_0:
        if win32process.GetExitCodeProcess(process):
            return {"status": "error", "reason": "ended"}
    return {"status": "ok"}
