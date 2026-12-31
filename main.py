"""Starwork — Local agent desktop app.

Connects to the Starlight server via WebSocket and executes
commands, file operations, and system actions on the user's PC.

Usage:
    python main.py [--mode readonly|ask|auto] [--key sk-starlight-...] [--code 123456]
"""

import argparse
import asyncio
import os
import subprocess
import sys

# The desktop build has no console, so these are missing without a pipe.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

if (
    __name__ == "__main__"
    and len(sys.argv) > 1
    and sys.argv[1].startswith("chrome-extension://")
):
    from browser_link import native

    native()
    sys.exit()

import auth
import config as config_module
import permissions
import ui
import updater
from client import BridgeClient


def parse_args():
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Starwork — Local agent connection for Starlight AI",
    )
    parser.add_argument(
        "--mode",
        choices=permissions.VALID_MODES,
        help="Permission mode: readonly, ask, or auto",
    )
    parser.add_argument(
        "--key",
        help="Starlight API key (sk-starlight-...)",
    )
    parser.add_argument(
        "--server",
        help="Server URL (e.g. wss://starlightapp.org)",
    )
    parser.add_argument(
        "--cwd",
        help="Default working directory",
    )
    parser.add_argument(
        "--code",
        help="Pairing code from the browser (alternative to --key)",
    )
    parser.add_argument("--pair-link")
    parser.add_argument("--console", action="store_true")
    parser.add_argument(
        "--background", action="store_true", help="Start in the tray"
    )
    parser.add_argument("--self-test", action="store_true")
    return parser.parse_args()


def _is_admin() -> bool:
    """Check if the current process is running with admin/root privileges."""
    try:
        if sys.platform == "win32":
            import ctypes

            return ctypes.windll.shell32.IsUserAnAdmin() != 0
        else:
            return os.geteuid() == 0
    except Exception:
        return False


def _debug_log(msg: str):
    """Write a debug message to the launcher log file."""
    try:
        import tempfile

        log_path = os.path.join(tempfile.gettempdir(), "starwork-launcher.log")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"[app] {msg}\n")
    except Exception:
        pass


def _signal_ready():
    """Signal the launcher process that the app is ready.

    The launcher creates a named event 'StarworkReady' and waits on it.
    When we set the event, the launcher closes the splash screen.
    Silently fails if the launcher isn't running (e.g. direct command-line use).
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32

        # Proper 64-bit handle declarations (default restype=c_int truncates on 64-bit)
        kernel32.OpenEventW.restype = wintypes.HANDLE
        kernel32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.SetEvent.restype = wintypes.BOOL
        kernel32.SetEvent.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

        EVENT_MODIFY_STATE = 0x0002
        event = kernel32.OpenEventW(EVENT_MODIFY_STATE, False, "StarworkReady")
        _debug_log(f"OpenEventW returned: {event} (error: {ctypes.GetLastError()})")
        if event:
            result = kernel32.SetEvent(event)
            _debug_log(f"SetEvent returned: {result}")
            kernel32.CloseHandle(event)
        else:
            _debug_log("Event not found (launcher not running)")
    except Exception as e:
        _debug_log(f"Exception: {e}")


def _open_console():
    """The terminal interface of the desktop build brings its own console."""
    import ctypes

    if not getattr(sys, "frozen", False) or not ctypes.windll.kernel32.AllocConsole():
        return
    ctypes.windll.kernel32.SetConsoleTitleW("Starwork")
    sys.stdin = open("CONIN$", encoding="utf-8")
    sys.stdout = sys.stderr = open("CONOUT$", "w", encoding="utf-8", buffering=1)


def _self_test():
    """The desktop build cannot print, so a failure is also written to a file."""
    import tempfile
    import traceback

    log = os.path.join(tempfile.gettempdir(), "starwork-self-test.log")
    try:
        from dashboard import smoke

        smoke()
        text, code = "Starwork self-test passed", 0
    except BaseException:
        text, code = traceback.format_exc(), 1
    with open(log, "w", encoding="utf-8") as f:
        f.write(text)
    print(text, flush=True)
    os._exit(code)


def main():
    """Entry point."""
    args = parse_args()
    if args.pair_link:
        import re

        if len(sys.argv) != 3 or not re.fullmatch(
            "starwork://pair/[a-f0-9]{16}/?", args.pair_link
        ):
            return
    if args.self_test:
        _self_test()
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.SetProcessDpiAwarenessContext(-4)
    terminal = sys.platform != "win32" or args.console or args.code or args.key
    if terminal and sys.platform == "win32":
        _open_console()
    if terminal:
        sys.stdout.write("\x1b]2;Starwork\x07")

    if _is_admin():
        if sys.platform == "win32":
            # Relaunch as non-admin via explorer.exe (runs as the standard user)
            exe_path = sys.executable
            subprocess.Popen(["explorer.exe", exe_path])
            sys.exit(0)
        else:
            print("  ! Starwork cannot run as administrator/root for security reasons.")
            print("  ! Please run as a normal user.")
            try:
                input("\n  Press Enter to exit...")
            except (EOFError, KeyboardInterrupt):
                pass
            sys.exit(1)

    config = config_module.load_config()

    # Apply CLI overrides
    if args.key:
        config["api_key"] = args.key
    if args.server:
        config["server_url"] = args.server
    if args.mode:
        config["mode"] = args.mode
    if args.cwd:
        config["default_cwd"] = args.cwd

    if not terminal:
        from dashboard import start

        if args.pair_link:
            config["server_url"] = "wss://starlightapp.org"
        # The launcher closes its splash screen once the window is up.
        start(config, args.pair_link, args.background, _signal_ready)
        return
    ui.render_banner()
    _signal_ready()
    # Check for updates before connecting
    updater.run_update_check()

    # Determine auth method: pairing code, API key, or interactive prompt
    pairing_code = args.code
    api_key = args.key

    # If neither is provided via CLI, ask interactively
    if not pairing_code and not api_key:
        ui.render_info("Connect via:")
        ui.render_info("    1. Pairing code  (from browser — recommended)")
        ui.render_info("    2. API key  (from Starlight Studio)")
        print()
        try:
            choice = input("  Choose [1/2] (default 1): ").strip()
            # Clear the 5 lines: Connect via / option 1 / option 2 / blank / input line
            print("\r\033[5A\033[J", end="")
            if choice == "2":
                api_key = input("  API key: ").strip()
                if not api_key:
                    ui.render_error("API key is required.")
                    sys.exit(1)
                config["api_key"] = api_key
            else:
                pairing_code = input("  Pairing code: ").strip()
                if not pairing_code:
                    ui.render_error("Pairing code is required.")
                    sys.exit(1)
        except (EOFError, KeyboardInterrupt):
            ui.render_error("Cancelled.")
            sys.exit(1)

    # Connect using whichever method we have
    if pairing_code:
        ui.render_info("Connecting...")
        config["pairing_code"] = pairing_code
        config["api_key"] = ""
    elif api_key or config.get("api_key"):
        key = api_key or config["api_key"]
        ui.render_info("Validating API key...")
        user_info = auth.validate_api_key(key, config["server_url"])
        if user_info is None:
            ui.render_error("Could not validate API key.")
            ui.render_info(f"Server: {config['server_url']}")
            sys.exit(1)
        ui.render_info("API key valid.")
        config["api_key"] = key
        config["pairing_code"] = None
    else:
        ui.render_error("No pairing code or API key provided.")
        sys.exit(1)

    # Default mode if not set (mode selection happens on the website)
    if not config.get("mode") or config["mode"] not in permissions.VALID_MODES:
        config["mode"] = "ask"

    # Save config
    # Credentials supplied for this run stay in memory.

    # Apply automation config to permissions
    if config.get("auto_allow_automation"):
        permissions.set_auto_allow(True)
    if config.get("app_allowlist"):
        permissions.set_app_allowlist(config["app_allowlist"])

    # Create and run client
    client = BridgeClient(config)

    try:
        asyncio.run(client.run())
    except KeyboardInterrupt:
        ui.render_info("\nShutting down...")
    except Exception as e:
        ui.render_error(f"Fatal error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
