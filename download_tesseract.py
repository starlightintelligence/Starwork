"""Download and install a bundled Tesseract OCR binary for Windows.

Bundles Tesseract into starlight-bridge/tesseract/ so users don't need
to install it system-wide. Run this once during setup:

    python download_tesseract.py

Uses the UB Mannheim NSIS installer in silent mode with /D= to install
into the local tesseract/ directory.
"""

import os
import sys
import subprocess
import urllib.request
from pathlib import Path

# UB Mannheim Tesseract — stable release with Windows installer
TESSERACT_URL = "https://github.com/tesseract-ocr/tesseract/releases/download/5.5.3/tesseract-ocr-w64-setup-5.5.3.20260724.exe"

SCRIPT_DIR = Path(__file__).parent
TESSERACT_DIR = SCRIPT_DIR / "tesseract"
INSTALLER_PATH = SCRIPT_DIR / "tesseract_installer.exe"


def is_installed() -> bool:
    """Check if Tesseract is already bundled."""
    if sys.platform == "win32":
        return (TESSERACT_DIR / "tesseract.exe").exists()
    return (TESSERACT_DIR / "tesseract").exists()


def download_and_install():
    """Download and install Tesseract to the tesseract/ directory."""
    if is_installed():
        print(f"Tesseract already bundled at {TESSERACT_DIR}")
        return

    if sys.platform != "win32":
        print(f"Auto-install is Windows-only. On {sys.platform}, install Tesseract via your package manager.")
        print(f"  macOS: brew install tesseract")
        print(f"  Linux: sudo apt install tesseract-ocr")
        sys.exit(1)

    # Download the installer
    print(f"Downloading Tesseract installer...")
    print(f"URL: {TESSERACT_URL}")

    try:
        req = urllib.request.Request(TESSERACT_URL, headers={"User-Agent": "Starwork-Bridge"})
        with urllib.request.urlopen(req, timeout=180) as resp:
            data = resp.read()
        print(f"Downloaded {len(data) / 1024 / 1024:.1f} MB")
        INSTALLER_PATH.write_bytes(data)
    except Exception as e:
        print(f"Download failed: {e}")
        print(f"\nManual install: download from {TESSERACT_URL}")
        print(f"Run silently: {INSTALLER_PATH} /S /D={TESSERACT_DIR}")
        sys.exit(1)

    # Run the installer silently into our directory
    print(f"Installing to {TESSERACT_DIR}...")
    TESSERACT_DIR.mkdir(parents=True, exist_ok=True)

    try:
        result = subprocess.run(
            [str(INSTALLER_PATH), "/S", f"/D={TESSERACT_DIR}"],
            timeout=120,
            capture_output=True,
        )
        print(f"Installer exit code: {result.returncode}")
    except subprocess.TimeoutExpired:
        print("Installer timed out")
        sys.exit(1)
    except Exception as e:
        print(f"Installer failed: {e}")
        sys.exit(1)
    finally:
        # Clean up the installer
        try:
            INSTALLER_PATH.unlink()
        except Exception:
            pass

    if is_installed():
        print(f"\nTesseract bundled successfully at {TESSERACT_DIR}")
        print(f"Binary: {TESSERACT_DIR / 'tesseract.exe'}")
        # Verify it runs
        try:
            r = subprocess.run(
                [str(TESSERACT_DIR / "tesseract.exe"), "--version"],
                capture_output=True, text=True, timeout=10,
            )
            print(f"Version: {r.stdout.strip().split(chr(10))[0]}")
        except Exception:
            pass
    else:
        print("ERROR: tesseract.exe not found after installation")
        print(f"Contents of {TESSERACT_DIR}:")
        for p in TESSERACT_DIR.iterdir():
            print(f"  {p.name}")
        sys.exit(1)


if __name__ == "__main__":
    download_and_install()
