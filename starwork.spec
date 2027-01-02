# -*- mode: python ; coding: utf-8 -*-
# Used by build.ps1, which passes the icon and the Tesseract folder.
import os
import sys

icon, ocr = os.environ["STARWORK_ICON"], os.environ["STARWORK_OCR"]
a = Analysis(
    ["main.py"],
    datas=[(icon, "."), (ocr, "tesseract"), ("assets", "assets")],
    hiddenimports=[
        "pywinauto.controls.uiawrapper",
        "pywinauto.controls.uia_controls",
        "websockets.asyncio.client",
        "websockets.legacy.client",
    ],
    excludes=[
        "pytest", "pandas", "matplotlib", "scipy", "IPython", "google", "fastapi",
        "playwright", "torch", "uvicorn", "sqlalchemy", "jupyter",
        "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtPdf", "PySide6.QtOpenGL",
    ],
)
# Tesseract runs from its own folder, so its libraries are not needed beside the app
# as well. Python may need one of the same name (libffi) and then gets its own copy.
# The app draws without OpenGL and reads no video.
own = os.path.normcase(os.path.abspath(ocr)) + os.sep


def wanted(item):
    name, source, kind = item
    if name.lower().endswith("opengl32sw.dll") or "opencv_videoio_ffmpeg" in name:
        return None
    if os.path.dirname(name) or not os.path.normcase(source).startswith(own):
        return item
    for folder in (sys.base_prefix, os.path.join(sys.base_prefix, "DLLs")):
        if os.path.exists(os.path.join(folder, name)):
            return name, os.path.join(folder, name), kind
    return None


a.binaries = [item for item in map(wanted, a.binaries) if item]
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="starwork-app",
    icon=icon,
    version=os.path.join(SPECPATH, "dist", "Starwork.version"),
    console=False,  # A console program would open an empty terminal behind the window.
    upx=False,
)
