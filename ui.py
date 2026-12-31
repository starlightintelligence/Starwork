"""UI module for Starwork — clean, minimalistic terminal display.

Inspired by Claude Code. Colors: white, gray, Starlight gray-blue (#6d8cc0).
"""

from datetime import datetime
from rich.console import Console
from rich.text import Text as RichText
import re


def Text(value, **kwargs):
    """Render untrusted text without terminal control sequences."""
    cleaned = re.sub(r"[\x00-\x1f\x7f-\x9f]", lambda m: ascii(m.group())[1:-1], str(value))
    return RichText(cleaned, **kwargs)


import sys
if hasattr(sys.stdout, "reconfigure") and not sys.stdout.isatty():
    sys.stdout.reconfigure(encoding="utf-8",errors="replace")
console = Console(legacy_windows=False)

# Starlight brand colors (gray-blue palette)
SL_BLUE = "#6d8cc0"
SL_BLUE_DIM = "#4a6492"
SL_WHITE = "#e8edf5"
SL_DIM = "#8fa0ba"
SL_DIMMER = "#5a6a82"


def render_banner():
    """Render the startup banner — minimalistic with star logo."""
    console.print()
    console.print(Text("  *  ", style=f"bold {SL_BLUE}"), end="")
    console.print(Text("Starwork", style=f"bold {SL_WHITE}"))
    console.print(Text("  Local agent for Starlight AI", style=f"italic {SL_DIMMER}"))
    console.print()


def render_status(connected: bool, server_url: str, mode: str, machine_name: str = ""):
    """Render a clean one-line connection status."""
    console.print()
    if connected:
        console.print(Text("  * ", style=f"bold {SL_BLUE}"), end="")
        console.print(Text("Connected", style=f"bold {SL_WHITE}"), end="")
    else:
        console.print(Text("  x ", style="bold #888"), end="")
        console.print(Text("Disconnected", style="bold #888"), end="")

    parts = []
    parts.append(f"  {server_url}")
    parts.append(f"  mode: {mode}")
    if machine_name:
        parts.append(f"  {machine_name}")
    console.print(Text("".join(parts), style=SL_DIM))
    console.print(Text("  " + "-" * 52, style=SL_DIMMER))
    console.print()


def render_command(timestamp: str, action: str, detail: str):
    """Render an incoming command — clean prompt style."""
    console.print()
    console.print(Text(f"  {timestamp} ", style=SL_DIMMER), end="")
    console.print(Text("> ", style=f"bold {SL_BLUE}"), end="")
    console.print(Text(action, style=f"bold {SL_WHITE}"), end="")
    console.print(Text(f"  {detail}", style=SL_DIM))


def render_output(text: str, indent: int = 4):
    """Render command output with clean indentation."""
    prefix = " " * indent
    for line in text.splitlines():
        console.print(Text(f"{prefix}{line}", style="#aaaaaa"))


def render_success(exit_code: int = 0, extra: str = ""):
    """Render a success indicator — minimal."""
    msg = f"  done (exit {exit_code})"
    if extra:
        msg += f"  {extra}"
    console.print(Text(msg, style=SL_DIM))


def render_failure(exit_code: int = 1, extra: str = ""):
    """Render a failure indicator — minimal."""
    msg = f"  failed (exit {exit_code})"
    if extra:
        msg += f"  {extra}"
    console.print(Text(msg, style="#999"))


def render_denied(reason: str = ""):
    """Render a denied indicator."""
    msg = "  denied"
    if reason:
        msg += f"  {reason}"
    console.print(Text(msg, style="#999"))


def render_blocked(reason: str = ""):
    """Render a blocked indicator."""
    msg = "  blocked"
    if reason:
        msg += f"  {reason}"
    console.print(Text(msg, style="#999"))


def render_error(error: str):
    """Render an error — clean, no shouting."""
    console.print(Text(f"  ! {error}", style="#999"))


def render_info(msg: str):
    """Render an info message — subtle gray."""
    console.print(Text(f"  {msg}", style=SL_DIM))


def render_reconnecting(attempt: int, delay: float):
    """Render a reconnection message."""
    console.print(Text(f"  reconnecting in {delay:.0f}s (attempt {attempt})", style=SL_DIMMER))


def render_disconnect():
    """Render a disconnect message."""
    console.print(Text("  connection closed", style="#888"))


def render_automation_start():
    """Render a notice when OS automation session begins."""
    console.print()
    console.print(Text("  * Automation active — press ESC to abort", style=f"bold {SL_BLUE}"))


def render_automation_end():
    """Render a notice when OS automation session ends."""
    console.print(Text("  * Automation ended", style=SL_DIM))


def render_aborted():
    """Render an abort message."""
    console.print(Text("  * Automation aborted by user", style="bold #e74c3c"))


def render_pending_approval(action: str, detail: str):
    """Render a notice that an action is awaiting web UI approval."""
    console.print(Text(f"  ⏳ awaiting approval — {action}: {detail}", style=f"italic {SL_DIMMER}"))


def render_approved():
    """Render a notice that the user approved the action via web UI."""
    console.print(Text("  ✓ approved (web UI)", style=SL_BLUE))


def render_denied_by_web():
    """Render a notice that the user denied the action via web UI."""
    console.print(Text("  ✗ denied (web UI)", style="#999"))


def render_approval_timeout():
    """Render a notice that the approval request timed out."""
    console.print(Text("  ! approval timed out", style="#999"))


def now() -> str:
    """Return current timestamp string."""
    return datetime.now().strftime("%H:%M:%S")
