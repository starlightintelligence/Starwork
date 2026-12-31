"""Live overlay window for OS automation.

Shows a small always-on-top window with the current action text,
and listens for ESC to abort the automation session.
"""

import threading
import sys

# Lazy imports — only needed when automation is active
_tk = None
_keyboard = None


def _lazy_imports():
    global _tk, _keyboard
    if _tk is not None:
        return True
    try:
        import tkinter as _tk_module

        _tk = _tk_module
    except ImportError:
        _tk = None
    try:
        if sys.platform == "win32":
            import keyboard as _keyboard_module

            _keyboard = _keyboard_module
        else:
            _keyboard = None
    except ImportError:
        _keyboard = None
    return _tk is not None


_abort_event = threading.Event()
_dashboard = None
_active = False
_overlay_root = None
_overlay_label = None
_overlay_thread = None


def is_aborted() -> bool:
    """Check if the user pressed ESC to abort."""
    return _abort_event.is_set()


def reset_abort():
    """Clear the abort flag (call when starting a new automation session)."""
    _abort_event.clear()


def _on_esc(e=None):
    """ESC handler — set abort flag."""
    _abort_event.set()
    if _dashboard:
        _dashboard("stop", "")
    hide()


def _overlay_loop(text: str):
    """Run the overlay window in a background thread."""
    global _overlay_root, _overlay_label
    if not _lazy_imports() or _tk is None:
        return
    try:
        _overlay_root = _tk.Tk()
        _overlay_root.overrideredirect(True)
        _overlay_root.attributes("-topmost", True)
        _overlay_root.configure(bg="#1a1a2e")

        screen_w = _overlay_root.winfo_screenwidth()
        w, h = 300, 50
        x = screen_w - w - 20
        y = 20
        _overlay_root.geometry(f"{w}x{h}+{x}+{y}")

        _overlay_label = _tk.Label(
            _overlay_root,
            text=text,
            fg="#e8edf5",
            bg="#1a1a2e",
            font=("Segoe UI", 9),
            wraplength=280,
        )
        _overlay_label.pack(expand=True, fill="both", padx=8, pady=4)

        _overlay_root.bind("<Escape>", _on_esc)
        # Never take keyboard focus from the target window.

        _overlay_root.mainloop()
    except Exception:
        pass
    finally:
        _overlay_root = None
        _overlay_label = None


def show(text: str = "Automation active"):
    """Show the overlay window with the given text."""
    global _overlay_thread, _overlay_root, _overlay_label, _active
    _active = True
    if _dashboard:
        _dashboard("overlay", text)
        return

    if _overlay_root is not None:
        try:
            if _overlay_label is not None:
                _overlay_label.config(text=text)
            return
        except Exception:
            pass

    _lazy_imports()
    _overlay_thread = threading.Thread(target=_overlay_loop, args=(text,), daemon=True)
    _overlay_thread.start()

    global _remove_escape
    if _keyboard is not None:
        try:
            _remove_escape = _keyboard.on_press_key("esc", _on_esc)
        except Exception:
            pass


def update_text(text: str):
    """Update the overlay text without recreating the window."""
    global _overlay_label
    if _dashboard:
        _dashboard("overlay", text)
        return
    if _overlay_label is not None:
        try:
            _overlay_label.config(text=text)
        except Exception:
            pass


def hide():
    """Hide the overlay window."""
    global _overlay_root, _active
    _active = False
    if _dashboard:
        _dashboard("overlay", "")
        return
    if _overlay_root is not None:
        try:
            _overlay_root.after(0, _overlay_root.destroy)
        except Exception:
            pass
    if _keyboard is not None:
        try:
            _remove_escape()
        except Exception:
            pass
