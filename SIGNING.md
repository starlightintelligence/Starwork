# Windows release checks

This branch prepares a future release. Do not replace the published 2.2.1 files. The existing desktop updater still checks the release feed and SHA-256 only. A release check does not change the trust policy on installed PCs.

## Build order

Use a fresh Windows x64 checkout, Windows PowerShell 5.1 and the prerequisites in README. Assign a new release version in version.py, installer.cs and both manifests. Use the same reviewed commit throughout. Record the commit, runner image, Python, compiler and PyInstaller versions, resolved dependency hashes, OCR source and hashes, licenses and CI run URL. Confirm all bundled components and notices are eligible. Keep signing credentials outside the build.

1. Run the README tests plus `python -m unittest test_version test_signing`. The resource fixture needs Mono, OpenSSL and osslsigncode on a separate test host. The default `./build.ps1` is an unsigned development build only.
2. Run `./build.ps1 -Stage Components`. Submit only dist/starwork-app.exe and dist/starwork.exe from the reviewed build through the approved signing integration. Approve the request manually. Restore the signed outputs under those exact names in dist. Do not sign OCR, Qt or other upstream binaries as Starwork.
3. Obtain the expected certificate thumbprint independently from the trusted signing administrator. Set `$expected` to that value in the release shell. Never derive it from the submitted executable. Run `./build.ps1 -Stage Package -SignerThumbprint $expected`. It checks Windows signature status, timestamp presence, certificate, product and version before embedding the two programs as managed resources. Request a second manual approval to sign Starwork-Setup.exe. Replace the unsigned package in the clean workspace with that output.
4. Run `./build.ps1 -Stage Verify -SignerThumbprint $expected`. Only this release stage checks all three signed files together. Keep the final hash and size. Reject stale or mismatched outputs. Repeat the checks on a clean Windows VM. Install, compare both installed SHA-256 values with the approved component files, launch, test a denied write with disposable data, upgrade from the previous beta, then uninstall. Test a tampered package against the checks without executing it.
5. Confirm public documentation, privacy notices, expected publisher and signing attribution match the actual release. After release authorization, download the published bytes and recheck signatures, hashes and sizes before updating the website or feed. A new feed entry can start unattended upgrades.

## Signing service requirements

Obtain approval for the specific build and nested signing process first. Configure the service to restrict each first-party binary to product Starwork, one common version and its exact filename, with signed build provenance from a protected revision. Require manual release approval. Keep secrets out of untrusted builds. Do not accept arbitrary local uploads as a substitute for approved CI provenance. See [Foundation terms](https://signpath.org/terms).
