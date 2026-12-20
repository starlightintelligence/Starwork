"""Config management for Starwork."""

import json
import os
import tempfile
from pathlib import Path


CONFIG_DIR = Path.home() / ".starlight"
CONFIG_FILE = CONFIG_DIR / "bridge.json"

DEFAULT_CONFIG = {
    "api_key": "",
    "server_url": "wss://starlightapp.org",
    "mode": "ask",
    "default_cwd": str(Path.home()),
    "automation_enabled": True,
    "app_allowlist": [],
    "auto_allow_automation": False,
}


def load_config() -> dict:
    """Load config from file, merging with defaults."""
    config = dict(DEFAULT_CONFIG)
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
                config.update(saved)
        except Exception:
            pass
    return config


def save_config(config: dict):
    """Save config to file."""
    CONFIG_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == "posix":
        CONFIG_DIR.chmod(0o700)
    # mkstemp creates a private file before any credentials are written.
    fd, name = tempfile.mkstemp(dir=CONFIG_DIR)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=2)
        os.replace(name, CONFIG_FILE)
    finally:
        Path(name).unlink(missing_ok=True)


def get_config_path() -> Path:
    """Return the config file path."""
    return CONFIG_FILE
