"""Generate matching Windows version metadata for both C# targets and PyInstaller."""
from pathlib import Path
import re

from version import APP_VERSION


def metadata(target):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", APP_VERSION):
        raise ValueError("Expected a numeric three-part version")
    target.mkdir(exist_ok=True)
    numeric = tuple(map(int, APP_VERSION.split("."))) + (0,)
    (target / "StarworkVersion.cs").write_text(f"""using System.Reflection;
[assembly: AssemblyProduct("Starwork")]
[assembly: AssemblyFileVersion("{APP_VERSION}.0")]
[assembly: AssemblyInformationalVersion("{APP_VERSION}")]
""", encoding="ascii")
    (target / "Starwork.version").write_text(f"""VSVersionInfo(
    ffi=FixedFileInfo(filevers={numeric}, prodvers={numeric}, mask=0x3f,
                      flags=0, OS=0x40004, fileType=1, subtype=0, date=(0, 0)),
    kids=[StringFileInfo([StringTable('040904B0', [
        StringStruct('ProductName', 'Starwork'),
        StringStruct('ProductVersion', '{APP_VERSION}'),
        StringStruct('FileVersion', '{APP_VERSION}.0'),
        StringStruct('OriginalFilename', 'starwork-app.exe')
    ])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])])
""", encoding="ascii")


if __name__ == "__main__":
    metadata(Path(__file__).resolve().parent / "dist")
