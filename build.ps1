param([string]$Python="python",[string]$OCR="$PSScriptRoot\tesseract")
$ErrorActionPreference="Stop"
Set-Location $PSScriptRoot
if (!(Test-Path "$OCR\tesseract.exe") -or !(Test-Path "$OCR\tessdata\eng.traineddata")) { throw "Missing Tesseract and English data" }
$icon=if (Test-Path .\star.ico) {".\star.ico"} else {"..\star.ico"}
& $Python -m PyInstaller --noconfirm --onefile --name starwork-app --icon $icon --add-data "$icon;." --add-data "$OCR;tesseract" --add-data "extension;extension" --hidden-import pystray._win32 --hidden-import pywinauto.controls.uiawrapper --hidden-import pywinauto.controls.uia_controls --hidden-import websockets.asyncio.client --hidden-import websockets.legacy.client --exclude-module pytest --exclude-module pandas --exclude-module matplotlib --exclude-module scipy --exclude-module IPython --exclude-module google --exclude-module fastapi --exclude-module playwright --exclude-module torch --exclude-module uvicorn --exclude-module sqlalchemy --exclude-module jupyter main.py
if ($LASTEXITCODE) { throw "Desktop build failed" }
$fx="$env:windir\Microsoft.NET\Framework64\v4.0.30319"
foreach($target in @("launcher","installer")){
    $file=if($target -eq "launcher"){"starwork"}else{"Installer"}
    & "$fx\csc.exe" /nologo /target:winexe "/out:dist\$file.exe" "/win32icon:$icon" "/win32manifest:$target.manifest" "/reference:$fx\WPF\PresentationFramework.dll" "/reference:$fx\WPF\PresentationCore.dll" "/reference:$fx\WPF\WindowsBase.dll" "/reference:$fx\System.Xaml.dll" "/reference:$fx\Microsoft.CSharp.dll" "$target.cs"
    if ($LASTEXITCODE) { throw "Compilation failed" }
}
& $Python build_installer.py
if ($LASTEXITCODE) { throw "Installer packaging failed" }
& .\dist\starwork-app.exe --self-test
if ($LASTEXITCODE) { throw "Desktop self-test failed" }
Get-FileHash Starwork-Setup.exe
