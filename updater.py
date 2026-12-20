"""Auto-update system for Starwork.

Checks GitHub releases for a newer version on startup.
If found, downloads the installer and runs it silently.
"""

import json
import hashlib
import hmac
import os
import subprocess
import sys
import tempfile
import urllib.request

from version import APP_VERSION

REPO = "starlightintelligence/Starwork"
API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"


def _parse_version(tag: str) -> tuple:
    """Parse a version tag like 'v1.2.3' into (1, 2, 3)."""
    tag = tag.lstrip("v")
    parts = tag.split(".")
    try:
        return tuple(int(p) for p in parts)
    except ValueError:
        return (0, 0, 0)


def check_for_update() -> dict | None:
    """Check GitHub for a newer release. Returns release dict or None."""
    try:
        req = urllib.request.Request(API_URL, headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "Starwork-Updater",
        })
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        latest_tag = data.get("tag_name", "")
        latest_version = _parse_version(latest_tag)
        current_version = _parse_version(APP_VERSION)

        if latest_version > current_version:
            return data
    except Exception:
        pass

    return None


def _find_installer_asset(release: dict) -> dict | None:
    """Find the installer and its GitHub-published digest."""
    for asset in release.get("assets", []):
        if asset.get("name", "").lower() == "starwork-setup.exe":
            return asset
    return None


def _verify_publisher_signature(path: str) -> bool:
    """Refuse automatic execution unless the Windows signature matches our pinned signer."""
    expected = os.environ.get("STARWORK_SIGNER_THUMBPRINT", "").replace(" ", "").upper()
    if sys.platform != "win32" or len(expected) != 40:
        return False
    quoted_path = path.replace("'", "''")
    script = (
        "$s = Get-AuthenticodeSignature -LiteralPath '" + quoted_path + "'; "
        "if ($s.Status -ne 'Valid' -or $null -eq $s.SignerCertificate) {exit 2}; "
        "Write-Output $s.SignerCertificate.Thumbprint"
    )
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True, text=True, timeout=25,
    )
    return result.returncode == 0 and hmac.compare_digest(
        result.stdout.strip().upper(), expected
    )


def download_and_install(download_url: str, new_version: str, expected_digest: str) -> bool:
    """Verify release digest and trusted publisher signature before executing an update."""
    from urllib.parse import urlparse
    parsed = urlparse(download_url)
    if parsed.scheme != "https" or parsed.hostname != "github.com":
        return False
    if not parsed.path.startswith("/starlightintelligence/Starwork/releases/download/"):
        return False
    if not expected_digest.startswith("sha256:") or len(expected_digest) != 71:
        return False
    expected_hash = expected_digest[7:].lower()
    if any(ch not in "0123456789abcdef" for ch in expected_hash):
        return False
    if not os.environ.get("STARWORK_SIGNER_THUMBPRINT"):
        return False  # Deployment must pin the expected code-signing certificate.
    installer_path = ""
    launched = False
    try:
        with tempfile.NamedTemporaryFile(prefix="starwork-", suffix=".exe", delete=False) as tmp:
            installer_path = tmp.name
            digest = hashlib.sha256()
            total = 0
            req = urllib.request.Request(download_url, headers={"User-Agent": "Starwork-Updater"})
            with urllib.request.urlopen(req, timeout=120) as response:
                while True:
                    chunk = response.read(65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > 200 * 1024 * 1024:
                        return False
                    digest.update(chunk)
                    tmp.write(chunk)
        if not hmac.compare_digest(digest.hexdigest(), expected_hash):
            return False
        if not _verify_publisher_signature(installer_path):
            return False
        subprocess.Popen(
            [installer_path, "/S"],
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )
        launched = True
        return True
    except Exception:
        return False
    finally:
        if installer_path and not launched:
            try:
                os.unlink(installer_path)
            except OSError:
                pass


def run_update_check():
    """Check for update and install if available. Exits process on update."""
    release = check_for_update()
    if not release:
        return

    new_version = release.get("tag_name", "unknown")
    installer = _find_installer_asset(release)

    if not installer:
        return
    # The current published v1.2.2 installer has no Authenticode signature.
    # Remain fail-closed until releases are publisher-signed and the trusted
    # signing certificate thumbprint is explicitly configured.
    if not os.environ.get("STARWORK_SIGNER_THUMBPRINT", "").strip():
        print("  Starwork auto-update disabled: trusted publisher certificate is not configured.")
        print("  Release information: https://github.com/starlightintelligence/Starwork/releases/latest")
        return

    print(f"  Update available: {new_version}")
    print(f"  Downloading and installing...")
    print()

    success = download_and_install(installer.get("browser_download_url", ""), new_version, installer.get("digest") or "")
    if success:
        print(f"  Installing update... Starwork will restart shortly.")
        sys.exit(0)
    else:
        print(f"  Update download failed. Continuing with current version.")
        print()
