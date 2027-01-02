param(
    [string]$Python="python",
    [string]$OCR="$PSScriptRoot\tesseract",
    [ValidateSet("Development","Components","Package","Verify")][string]$Stage="Development",
    [string]$SignerThumbprint=""
)
$ErrorActionPreference="Stop"
Set-Location $PSScriptRoot
$icon=if (Test-Path .\star.ico) {".\star.ico"} else {"..\star.ico"}
$env:STARWORK_ICON=(Resolve-Path $icon).Path
$fx="$env:windir\Microsoft.NET\Framework64\v4.0.30319"
$version = & $Python -c "from version import APP_VERSION; print(APP_VERSION)"
if ($LASTEXITCODE -or $version -notmatch '^\d+\.\d+\.\d+$') { throw "Invalid version" }

function Confirm-StarworkBinary([string]$Path) {
    $item = Get-Item -LiteralPath $Path
    $info = $item.VersionInfo
    if ($info.ProductName -cne "Starwork" -or $info.ProductVersion -cne $version) {
        throw "Unexpected product or version for $Path"
    }
    if ($Stage -in @("Package","Verify")) {
        $signature = Get-AuthenticodeSignature -LiteralPath $item.FullName
        if ($signature.Status -ne "Valid" -or !$signature.TimeStamperCertificate -or
            $SignerThumbprint -notmatch '^[0-9a-f]{40}$' -or
            $signature.SignerCertificate.Thumbprint -ne $SignerThumbprint) {
            throw "Expected a trusted, timestamped signature from the approved signer on $Path"
        }
    }
}

function Build-StarworkTarget([string]$Target, [string]$Output, [string[]]$Resources) {
    & "$fx\csc.exe" /nologo /target:winexe "/out:$Output" "/win32icon:$icon" "/win32manifest:$Target.manifest" "/reference:$fx\WPF\PresentationFramework.dll" "/reference:$fx\WPF\PresentationCore.dll" "/reference:$fx\WPF\WindowsBase.dll" "/reference:$fx\System.Xaml.dll" "/reference:$fx\Microsoft.CSharp.dll" @Resources dist\StarworkVersion.cs "$Target.cs"
    if ($LASTEXITCODE) { throw "Compilation failed for $Target" }
}

if ($Stage -ne "Verify") {
    & $Python -m unittest test_version
    if ($LASTEXITCODE) { throw "Version check failed" }
    & $Python build_installer.py
    if ($LASTEXITCODE) { throw "Version resource generation failed" }
}
if ($Stage -in @("Development","Components")) {
    if (!(Test-Path "$OCR\tesseract.exe") -or !(Test-Path "$OCR\tessdata\eng.traineddata")) { throw "Missing Tesseract and English data" }
    $env:STARWORK_OCR=(Resolve-Path $OCR).Path
    & $Python -m PyInstaller --noconfirm starwork.spec
    if ($LASTEXITCODE) { throw "Desktop build failed" }
    Build-StarworkTarget launcher dist\starwork.exe @()
    $test=Start-Process .\dist\starwork-app.exe --self-test -Wait -PassThru
    if ($test.ExitCode) { throw "Desktop self-test failed" }
}
Confirm-StarworkBinary dist\starwork-app.exe
Confirm-StarworkBinary dist\starwork.exe
if ($Stage -eq "Components") { return }
if ($Stage -ne "Verify") {
    Build-StarworkTarget installer Starwork-Setup.exe @(
        "/resource:dist\starwork-app.exe,starwork-app.exe",
        "/resource:dist\starwork.exe,starwork.exe",
        "/resource:$icon,star.ico"
    )
}
if ($Stage -eq "Package") {
    Write-Warning "Installer awaits a separate signing approval. Do not distribute."
    return
}
Confirm-StarworkBinary .\Starwork-Setup.exe
if ($Stage -eq "Development") { Write-Warning "Unsigned development build only" }
Get-FileHash .\Starwork-Setup.exe -Algorithm SHA256
