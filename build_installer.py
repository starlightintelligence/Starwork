"""Build the self-extracting Starwork-Setup.exe installer.

Appends the starwork-app.exe, starwork.exe (launcher), and star.ico
payloads to the Installer.exe, then writes metadata at the end.

Format:
    [Installer.exe code]
    [starwork-app.exe bytes]
    [starwork.exe bytes]
    [star.ico bytes]
    [app_length (8 bytes LE)]
    [launcher_length (8 bytes LE)]
    [icon_length (8 bytes LE)]
    [magic "STWRKPKG" (8 bytes)]
"""

import os
import struct
import shutil

MAGIC = b"STWRKPKG"

def main():
    base = os.path.dirname(os.path.abspath(__file__))
    dist = os.path.join(base, "dist")

    installer_exe = os.path.join(dist, "Installer.exe")
    app_exe = os.path.join(dist, "starwork-app.exe")
    launcher_exe = os.path.join(dist, "starwork.exe")
    icon_file = os.path.join(base, "..", "star.ico")
    if os.path.exists(os.path.join(base,"star.ico")):
        icon_file = os.path.join(base,"star.ico")
    output = os.path.join(base, "Starwork-Setup.exe")

    # Verify inputs exist
    for f in [installer_exe, app_exe, launcher_exe, icon_file]:
        if not os.path.isfile(f):
            print(f"Error: {f} not found")
            return False

    # Read payloads
    with open(app_exe, "rb") as f:
        app_bytes = f.read()
    with open(launcher_exe, "rb") as f:
        launcher_bytes = f.read()
    with open(icon_file, "rb") as f:
        icon_bytes = f.read()

    # Copy installer to output
    shutil.copy2(installer_exe, output)

    # Append payloads + metadata
    with open(output, "ab") as f:
        f.write(app_bytes)
        f.write(launcher_bytes)
        f.write(icon_bytes)
        f.write(struct.pack("<q", len(app_bytes)))
        f.write(struct.pack("<q", len(launcher_bytes)))
        f.write(struct.pack("<q", len(icon_bytes)))
        f.write(MAGIC)

    total_size = os.path.getsize(output)
    print(f"Starwork-Setup.exe: {total_size:,} bytes")
    print(f"  starwork-app.exe: {len(app_bytes):,} bytes")
    print(f"  starwork.exe:     {len(launcher_bytes):,} bytes")
    print(f"  star.ico:         {len(icon_bytes):,} bytes")
    return True

if __name__ == "__main__":
    success = main()
    if not success:
        exit(1)
