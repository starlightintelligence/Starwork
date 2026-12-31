"""Automatic updates.

starlightapp.org names the current version with the size and SHA-256 of its installer. The
app already trusts that site with every action it takes. The installer itself comes from
GitHub and only runs if it is exactly the file the site named, so whoever can change the
GitHub releases alone cannot put a program on this PC.
"""

import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import urllib.request

from version import APP_VERSION

FEED = "https://starlightapp.org/api/starwork/release"
FILES = "https://github.com/starlightintelligence/Starwork/releases/download/v{0}/Starwork-Setup.exe"
FOLDER = Path(os.getenv("LOCALAPPDATA", str(Path.home()))) / "Starwork" / "updates"
LARGEST = 400 * 1024 * 1024


def numbers(version):
    return tuple(int(part) for part in version.split("."))


def check():
    """The newer release, or None. Raises when the answer is missing or makes no sense."""
    request = urllib.request.Request(FEED, headers={"User-Agent": "Starwork"})
    with urllib.request.urlopen(request, timeout=15) as answer:
        found = json.loads(answer.read(10_000))
    version, digest, size = found["version"], found["sha256"], found["size"]
    if (
        not re.fullmatch(r"\d{1,4}\.\d{1,4}\.\d{1,4}", version)
        or not re.fullmatch("[0-9a-f]{64}", digest)
        or type(size) is not int
        or not 0 < size <= LARGEST
    ):
        raise ValueError("Unexpected release")
    if numbers(version) <= numbers(APP_VERSION):
        return None
    return {"version": version, "sha256": digest, "size": size}


def path(release):
    return FOLDER / f"Starwork-Setup-{release['version']}.exe"


def intact(release):
    try:
        with open(path(release), "rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
        return path(release).stat().st_size == release["size"] and hmac.compare_digest(digest, release["sha256"])
    except OSError:
        return False


def download(release):
    """Fetch the installer unless it is already here. Raises if it is not the announced file."""
    FOLDER.mkdir(parents=True, exist_ok=True)
    for old in FOLDER.iterdir():
        if old != path(release):
            old.unlink(missing_ok=True)
    if intact(release):
        return
    part = path(release).with_suffix(".part")
    request = urllib.request.Request(FILES.format(release["version"]), headers={"User-Agent": "Starwork"})
    size = 0
    with urllib.request.urlopen(request, timeout=60) as source, open(part, "wb") as target:
        while chunk := source.read(1 << 20):
            size += len(chunk)
            if size > release["size"]:
                raise ValueError("Too large")
            target.write(chunk)
    os.replace(part, path(release))
    if not intact(release):
        path(release).unlink(missing_ok=True)
        raise ValueError("Not the announced file")


def install(release, restart=True, background=False):
    """Start the installer. It waits for this app to close. False if the file is not right."""
    from launch import own_libraries

    if not getattr(sys, "frozen", False) or not intact(release):
        return False
    options = ["/S"] + ([] if restart else ["/norestart"]) + (["/background"] if background else [])
    try:
        with own_libraries():
            subprocess.Popen(
                [str(path(release)), *options], cwd=str(FOLDER), close_fds=True,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
            )
        return True
    except OSError:
        return False
