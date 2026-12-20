"""Audit logging for OS automation actions.

All automation actions are logged to ~/.starlight/automation.log
with timestamp, action type, and details. Rotates at 1MB (keeps last 3).
"""

import json
import os
import time
from pathlib import Path

LOG_DIR = Path.home() / ".starlight"
LOG_FILE = LOG_DIR / "automation.log"
MAX_SIZE = 1024 * 1024  # 1MB
KEEP_COUNT = 3


def _rotate():
    """Rotate log file if it exceeds MAX_SIZE."""
    if not LOG_FILE.exists():
        return
    if LOG_FILE.stat().st_size < MAX_SIZE:
        return
    for i in range(KEEP_COUNT - 1, 0, -1):
        old = LOG_FILE.with_suffix(f".log.{i}")
        new = LOG_FILE.with_suffix(f".log.{i + 1}")
        if old.exists():
            old.rename(new)
    LOG_FILE.rename(LOG_FILE.with_suffix(".log.1"))


def log_action(action: str, detail: str = "", window: str = ""):
    """Append an automation action to the audit log.

    Args:
        action: The action type (e.g. "click", "type", "key").
        detail: Human-readable detail (e.g. "(450, 320)" or text typed).
        window: Active window title at time of action (if known).
    """
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        _rotate()
        ts = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
        parts = [ts, action]
        if detail:
            parts.append(detail)
        if window:
            parts.append(f"window={window}")
        line = " | ".join(json.dumps(str(part))[1:-1].replace("|", r"\u007c") for part in parts) + "\n"
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass
