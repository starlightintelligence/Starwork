param([string]$Python="python",[string]$OCR="$PSScriptRoot\tesseract")
$ErrorActionPreference="Stop"
Set-Location $PSScriptRoot
if (!(Test-Path "$OCR\tesseract.exe") -or !(Test-Path "$OCR\tessdata\eng.traineddata")) { throw "Missing Tesseract and English data" }
$icon=if (Test-Path .\star.ico) {".\star.ico"} else {"..\star.ico"}
$env:STARWORK_ICON=(Resolve-Path $icon).Path
$env:STARWORK_OCR=(Resolve-Path $OCR).Path
& $Python -m PyInstaller --noconfirm starwork.spec
if ($LASTEXITCODE) { throw "Desktop build failed" }
$fx="$env:windir\Microsoft.NET\Framework64\v4.0.30319"
foreach($target in @("launcher","installer")){
    $file=if($target -eq "launcher"){"starwork"}else{"Installer"}
    & "$fx\csc.exe" /nologo /target:winexe "/out:dist\$file.exe" "/win32icon:$icon" "/win32manifest:$target.manifest" "/reference:$fx\WPF\PresentationFramework.dll" "/reference:$fx\WPF\PresentationCore.dll" "/reference:$fx\WPF\WindowsBase.dll" "/reference:$fx\System.Xaml.dll" "/reference:$fx\Microsoft.CSharp.dll" "$target.cs"
    if ($LASTEXITCODE) { throw "Compilation failed" }
}
& $Python build_installer.py
if ($LASTEXITCODE) { throw "Installer packaging failed" }
# A windowed program returns at once and prints nothing, so wait and read its log.
$test=Start-Process .\dist\starwork-app.exe --self-test -Wait -PassThru
Get-Content "$env:TEMP\starwork-self-test.log"
if ($test.ExitCode) { throw "Desktop self-test failed" }
Get-FileHash Starwork-Setup.exe
