"""Executor module for Starwork — runs commands and file ops locally."""

import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path

import psutil

try:
    import pyperclip
except ImportError:
    pyperclip = None


MAX_READ_SIZE = 1024 * 1024  # 1MB
# Without this PowerShell answers in an old code page and every ü or ğ is lost.
UTF8 = "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);$OutputEncoding=[Console]::OutputEncoding;"


def failure(e):
    """An error with a reason that the server knows by name."""
    reason = "failed"
    if isinstance(e, (FileNotFoundError, NotADirectoryError, psutil.NoSuchProcess)):
        reason = "missing"
    elif isinstance(e, (PermissionError, psutil.AccessDenied)):
        reason = "no_access"
    return {"status": "error", "reason": reason, "error": str(e)}


async def execute_exec(
    command: str, cwd: str = "", timeout: int = 30, output=None, stopped=lambda: False
) -> dict:
    args = (
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", UTF8 + command]
        if sys.platform == "win32"
        else ["sh", "-c", command]
    )
    proc = await asyncio.create_subprocess_exec(
        *args,
        cwd=cwd or Path.home(),
        stdin=subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )

    async def stream(pipe):
        import codecs

        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        kept = ""
        while chunk := await pipe.read(4096):
            text = decoder.decode(chunk)
            if output:
                output(text)
            kept = (kept + text)[-64000:]
        return kept + decoder.decode(b"", final=True)

    work = asyncio.gather(stream(proc.stdout), stream(proc.stderr), proc.wait())
    try:
        deadline = time.monotonic() + timeout
        while not work.done():
            if stopped() or time.monotonic() >= deadline:
                return {
                    "status": "aborted" if stopped() else "error",
                    "timed_out": not stopped(),
                    "error": "Command interrupted",
                }
            await asyncio.wait([work], timeout=0.15)
        out, err, code = work.result()
        return {"status": "ok", "stdout": out, "stderr": err, "exit_code": code}
    finally:
        if proc.returncode is None:
            try:
                parent = psutil.Process(proc.pid)
                for child in reversed(parent.children(recursive=True)):
                    try:
                        child.kill()
                    except psutil.Error:
                        pass
                parent.kill()
            except psutil.Error:
                pass
        if not work.done():
            work.cancel()
            await asyncio.gather(work, return_exceptions=True)


async def execute_write(path: str, content: str) -> dict:
    """Write a file locally."""
    try:
        p = Path(path)
        if not p.is_absolute():
            p = Path.home() / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8", newline="")
        return {
            "status": "ok",
            "path": str(p),
            "bytes": len(content.encode()),
        }
    except Exception as e:
        return failure(e)


async def execute_read(path: str) -> dict:
    """Read a file locally."""
    try:
        p = Path(path)
        if not p.is_absolute():
            p = Path.home() / path
        if not p.exists():
            raise FileNotFoundError(p)
        if p.stat().st_size > MAX_READ_SIZE:
            with p.open("rb") as f:
                content = f.read(MAX_READ_SIZE).decode("utf-8", "replace")
            content += "\n... (truncated, file too large) ..."
        else:
            content = p.read_text(encoding="utf-8", errors="replace")
        return {"status": "ok", "content": content}
    except Exception as e:
        return failure(e)


async def execute_list(path: str = "") -> dict:
    """List directory contents locally."""
    try:
        p = Path(path) if path else Path.home()
        if not p.is_absolute():
            p = Path.home() / p
        if not p.exists():
            raise FileNotFoundError(p)
        entries = []
        for item in p.iterdir():
            if len(entries) >= 1000:
                break
            try:
                stat = item.stat()
                entries.append(
                    {
                        "name": item.name,
                        "is_dir": item.is_dir(),
                        "size": f"{stat.st_size}" if not item.is_dir() else "-",
                    }
                )
            except Exception:
                entries.append(
                    {"name": item.name, "is_dir": item.is_dir(), "size": "?"}
                )
        return {"status": "ok", "path": str(p), "entries": entries}
    except Exception as e:
        return failure(e)


async def execute_process_list() -> dict:
    """List running processes."""
    try:
        procs = []
        for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info"]):
            try:
                info = p.info
                mem_mb = (
                    info["memory_info"].rss / 1024 / 1024
                    if info.get("memory_info")
                    else 0
                )
                procs.append(
                    {
                        "pid": info["pid"],
                        "name": info["name"],
                        "cpu_percent": round(info.get("cpu_percent", 0) or 0, 1),
                        "memory_mb": round(mem_mb, 1),
                    }
                )
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        procs.sort(key=lambda x: x["memory_mb"], reverse=True)
        return {"status": "ok", "processes": procs}
    except Exception as e:
        return failure(e)


async def execute_process_kill(pid: int) -> dict:
    """Kill a process by PID."""
    try:
        p = psutil.Process(pid)
        p.terminate()
        try:
            p.wait(timeout=5)
        except psutil.TimeoutExpired:
            p.kill()
            p.wait(timeout=5)
        return {"status": "ok"}
    except Exception as e:
        return failure(e)


async def execute_app_launch(command: str, cwd: str = "") -> dict:
    """Launch an application in the background."""
    if not cwd:
        cwd = str(Path.home())

    if sys.platform == "win32":
        from launch import launch

        return await asyncio.to_thread(launch, command, cwd)
    try:
        subprocess.Popen(
            ["sh", "-c", f"{command} &"],
            cwd=cwd if os.path.isdir(cwd) else None,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
        )
        return {"status": "ok"}
    except Exception:
        return {"status": "error", "reason": "failed"}


async def execute_clipboard(action: str, content: str = "") -> dict:
    """Read from or write to the system clipboard."""
    if pyperclip is None:
        return {
            "status": "error",
            "error": "Clipboard support not available (pyperclip not installed)",
        }
    try:
        if action == "get":
            return {"status": "ok", "content": pyperclip.paste()}
        elif action == "set":
            pyperclip.copy(content)
            return {"status": "ok"}
        else:
            return {"status": "error", "error": f"Unknown clipboard action: {action}"}
    except Exception as e:
        return failure(e)


async def execute_notify(title: str, message: str) -> dict:
    """Show a desktop notification."""
    try:
        if sys.platform == "win32":
            # Windows shows nothing for a sender it does not know, so this one speaks as PowerShell.
            ps_script = (
                "$ErrorActionPreference='Stop'; "
                "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null; "
                "$template = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02); "
                "$textNodes = $template.GetElementsByTagName('text'); "
                "$textNodes.Item(0).AppendChild($template.CreateTextNode($env:STARWORK_TITLE)) > $null; "
                "$textNodes.Item(1).AppendChild($template.CreateTextNode($env:STARWORK_MESSAGE)) > $null; "
                "$toast = [Windows.UI.Notifications.ToastNotification]::new($template); "
                "$sender = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe'; "
                "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($sender).Show($toast);"
            )
            args, env = ["powershell", "-NoProfile", "-Command", ps_script], {
                **os.environ, "STARWORK_TITLE": title, "STARWORK_MESSAGE": message,
            }
        elif sys.platform == "darwin":
            args, env = [
                "osascript", "-e", "on run argv", "-e",
                "display notification (item 2 of argv) with title (item 1 of argv)", "-e", "end run", "--",
                title, message,
            ], None
        else:
            args, env = ["notify-send", "--", title, message], None
        shown = await asyncio.to_thread(
            subprocess.run, args, env=env, capture_output=True, timeout=10,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        return {"status": "ok"} if shown.returncode == 0 else {"status": "error", "reason": "failed"}
    except Exception as e:
        return failure(e)
