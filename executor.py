"""Executor module for Starwork — runs commands and file ops locally."""

import asyncio
import base64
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


async def execute_exec(command: str, cwd: str = "", timeout: int = 30) -> dict:
    """Execute a shell command locally.

    Returns dict with stdout, stderr, exit_code.
    """
    if not cwd:
        cwd = str(Path.home())

    # Use PowerShell on Windows, sh on Unix
    if sys.platform == "win32":
        shell_args = ["powershell", "-NoProfile", "-Command", command]
    else:
        shell_args = ["sh", "-c", command]

    try:
        proc = await asyncio.create_subprocess_exec(
            *shell_args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=cwd if os.path.isdir(cwd) else None,
        )
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            return {
                "status": "ok",
                "stdout": stdout.decode("utf-8", errors="replace"),
                "stderr": stderr.decode("utf-8", errors="replace"),
                "exit_code": proc.returncode or 0,
            }
        except asyncio.TimeoutError:
            try:
                proc.kill()
            except Exception:
                pass
            return {
                "status": "error",
                "error": f"Command timed out after {timeout}s",
            }
    except Exception as e:
        return {
            "status": "error",
            "error": str(e),
        }


async def execute_write(path: str, content: str) -> dict:
    """Write a file locally."""
    try:
        p = Path(path)
        if not p.is_absolute():
            p = Path.home() / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return {
            "status": "ok",
            "path": str(p),
            "bytes": len(content),
        }
    except Exception as e:
        return {"status": "error", "error": str(e)}


async def execute_read(path: str) -> dict:
    """Read a file locally."""
    try:
        p = Path(path)
        if not p.is_absolute():
            p = Path.home() / path
        if not p.exists():
            return {"status": "error", "error": f"File not found: {p}"}
        if p.stat().st_size > MAX_READ_SIZE:
            content = p.read_text(encoding="utf-8", errors="replace")[:MAX_READ_SIZE]
            content += "\n... (truncated, file too large) ..."
        else:
            content = p.read_text(encoding="utf-8", errors="replace")
        return {"status": "ok", "content": content}
    except Exception as e:
        return {"status": "error", "error": str(e)}


async def execute_list(path: str = "") -> dict:
    """List directory contents locally."""
    try:
        p = Path(path) if path else Path.home()
        if not p.is_absolute():
            p = Path.home() / p
        if not p.exists():
            return {"status": "error", "error": f"Directory not found: {p}"}
        entries = []
        for item in sorted(p.iterdir()):
            try:
                stat = item.stat()
                entries.append({
                    "name": item.name,
                    "is_dir": item.is_dir(),
                    "size": f"{stat.st_size}" if not item.is_dir() else "-",
                })
            except Exception:
                entries.append({"name": item.name, "is_dir": item.is_dir(), "size": "?"})
        return {"status": "ok", "path": str(p), "entries": entries}
    except Exception as e:
        return {"status": "error", "error": str(e)}


async def execute_process_list() -> dict:
    """List running processes."""
    try:
        procs = []
        for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info"]):
            try:
                info = p.info
                mem_mb = info["memory_info"].rss / 1024 / 1024 if info.get("memory_info") else 0
                procs.append({
                    "pid": info["pid"],
                    "name": info["name"],
                    "cpu_percent": round(info.get("cpu_percent", 0) or 0, 1),
                    "memory_mb": round(mem_mb, 1),
                })
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        procs.sort(key=lambda x: x["memory_mb"], reverse=True)
        return {"status": "ok", "processes": procs}
    except Exception as e:
        return {"status": "error", "error": str(e)}


async def execute_process_kill(pid: int) -> dict:
    """Kill a process by PID."""
    try:
        p = psutil.Process(pid)
        p.terminate()
        try:
            p.wait(timeout=5)
        except psutil.TimeoutExpired:
            p.kill()
        return {"status": "ok"}
    except psutil.NoSuchProcess:
        return {"status": "error", "error": f"Process {pid} not found"}
    except psutil.AccessDenied:
        return {"status": "error", "error": f"Access denied killing process {pid}"}
    except Exception as e:
        return {"status": "error", "error": str(e)}


async def execute_app_launch(command: str, cwd: str = "") -> dict:
    """Launch an application in the background."""
    if not cwd:
        cwd = str(Path.home())

    if sys.platform == "win32":
        shell_args = ["cmd", "/c", "start", "", "/b", command]
    else:
        shell_args = ["sh", "-c", f"{command} &"]

    try:
        subprocess.Popen(
            shell_args,
            cwd=cwd if os.path.isdir(cwd) else None,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
        )
        return {"status": "ok"}
    except Exception as e:
        return {"status": "error", "error": str(e)}


async def execute_clipboard(action: str, content: str = "") -> dict:
    """Read from or write to the system clipboard."""
    if pyperclip is None:
        return {"status": "error", "error": "Clipboard support not available (pyperclip not installed)"}
    try:
        if action == "get":
            return {"status": "ok", "content": pyperclip.paste()}
        elif action == "set":
            pyperclip.copy(content)
            return {"status": "ok"}
        else:
            return {"status": "error", "error": f"Unknown clipboard action: {action}"}
    except Exception as e:
        return {"status": "error", "error": str(e)}


async def execute_notify(title: str, message: str) -> dict:
    """Show a desktop notification."""
    try:
        if sys.platform == "win32":
            # Use PowerShell toast notification
            ps_script = (
                f"[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null; "
                f"$template = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02); "
                f"$textNodes = $template.GetElementsByTagName('text'); "
                f"$textNodes.Item(0).AppendChild($template.CreateTextNode($env:STARWORK_TITLE)) > $null; "
                f"$textNodes.Item(1).AppendChild($template.CreateTextNode($env:STARWORK_MESSAGE)) > $null; "
                f"$toast = [Windows.UI.Notifications.ToastNotification]::new($template); "
                f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('Starwork').Show($toast);"
            )
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_script],
                env={**os.environ, "STARWORK_TITLE": title, "STARWORK_MESSAGE": message},
                capture_output=True, timeout=10,
            )
        elif sys.platform == "darwin":
            subprocess.run(
                ["osascript", "-e", "on run argv", "-e",
                 "display notification (item 2 of argv) with title (item 1 of argv)",
                 "-e", "end run", "--", title, message],
                capture_output=True, timeout=10,
            )
        else:
            subprocess.run(
                ["notify-send", "--", title, message],
                capture_output=True, timeout=10,
            )
        return {"status": "ok"}
    except Exception as e:
        return {"status": "error", "error": str(e)}
