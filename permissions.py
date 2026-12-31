"""Permission model for Starwork.

In ask mode, approvals are handled via the web UI (not the console).
The client sends a `pending_approval` status to the server, which surfaces
it to the browser. The user approves/denies from the web chat, and the
server relays the decision back to this client via WebSocket.
"""

from rich.console import Console
from rich.text import Text

console = Console()

SL_BLUE = "#6d8cc0"
SL_WHITE = "#e8edf5"
SL_DIM = "#8fa0ba"
SL_DIMMER = "#5a6a82"

MODE_READONLY = "readonly"
MODE_ASK = "ask"
MODE_AUTO = "auto"

VALID_MODES = [MODE_READONLY, MODE_ASK, MODE_AUTO]

# OS automation action types
OS_ACTIONS = {
    "os_control", "os_browser", "os_screenshot", "os_click", "os_type", "os_key", "os_hotkey",
    "os_scroll", "os_move", "os_drag", "os_find_image", "os_find_text",
    "os_list_windows", "os_focus_window", "os_get_active_window",
}

# Read-only OS actions (safe, no side effects)
OS_READ_ACTIONS = {"os_screenshot", "os_list_windows", "os_get_active_window"}

# Auto-allow session flag — when user types 'a' at a prompt, all subsequent
# actions in the current session are auto-approved
_auto_allow_session = False

# App allowlist — if non-empty, only these window titles (exact match)
# are allowed for OS automation. Loaded from config and enforced by
# target_allowed() before any driving action runs.
_app_allowlist: list[str] = []


def set_auto_allow(enabled: bool):
    """Enable or disable auto-allow for the current session."""
    global _auto_allow_session
    _auto_allow_session = enabled


def get_auto_allow() -> bool:
    """Check if auto-allow is active for the current session."""
    return _auto_allow_session


def set_app_allowlist(titles: list[str]):
    """Set the app allowlist for OS automation."""
    global _app_allowlist
    _app_allowlist = titles


def get_app_allowlist() -> list[str]:
    """Get the current app allowlist."""
    return _app_allowlist


def target_allowed(action: str, requested_title: str, active_title: str = "") -> bool:
    """Check an OS action against the app allowlist.

    The allowlist is opt-in: empty means no restriction, which is the default
    and keeps the previous behaviour. When it is set, an action that *drives*
    an application must target an allowlisted window - otherwise the model can
    type into, click on or hotkey any window on the machine, which is the whole
    risk of OS automation. Observational actions stay allowed: they cannot act
    on another application.

    Only a focus request names a target. Unknown targets fail closed.
    """
    if not _app_allowlist or action not in OS_ACTIONS or action in OS_READ_ACTIONS:
        return True
    target = requested_title if action == "os_focus_window" else active_title
    return bool(target) and any(target.casefold() == title.casefold() for title in _app_allowlist)


MODE_LABELS = {
    MODE_READONLY: "Read-only  (no writes, no commands)",
    MODE_ASK: "Ask per action",
    MODE_AUTO: "Auto-approve everything",
}


def select_mode_interactive() -> str:
    """Interactively prompt the user to select a permission mode."""
    console.print()
    console.print(Text("  Permission mode", style=f"bold {SL_WHITE}"))
    console.print()
    for i, mode in enumerate(VALID_MODES, 1):
        console.print(Text(f"    {i}. ", style=SL_BLUE), end="")
        console.print(Text(MODE_LABELS[mode], style=SL_DIM))
    console.print()

    while True:
        choice = input("  Choose [1-3]: ").strip()
        if choice in ("1", "2", "3"):
            return VALID_MODES[int(choice) - 1]
        console.print(Text("  Invalid choice. Enter 1, 2, or 3.", style="#999"))


def check_permission(mode: str, action: str, detail: str) -> bool:
    """Check if an action is allowed WITHOUT user interaction.

    This is used for readonly and auto modes. For ask mode, use
    `should_ask_permission()` to detect that approval is needed, then
    handle the approval flow via the web UI (see client.py).
    """
    global _auto_allow_session

    if mode == MODE_ASK and _auto_allow_session:
        return True

    if mode == MODE_AUTO:
        return True

    # Sensitive reads require approval even in read-only mode. Only the
    # approval path may authorize these actions.
    return mode in (MODE_READONLY, MODE_ASK) and action in ("os_list_windows", "os_get_active_window")


def should_ask_permission(mode: str, action: str) -> bool:
    """Read-only permits approved reads only, never a write or command."""
    sensitive = action in ("project_read", "read", "list", "process_list", "clipboard_get", "os_screenshot")
    if mode == MODE_READONLY:
        return sensitive
    if mode != MODE_ASK or _auto_allow_session:
        return False
    return sensitive or action not in OS_READ_ACTIONS
