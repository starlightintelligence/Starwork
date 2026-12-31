# Starwork 2.0 for Windows

Starwork connects a Windows PC to [Starlight](https://starlightapp.org/chat). The desktop app runs with your Windows account's permissions. Review each request before approving it.

[Download the Windows installer](https://github.com/starlightintelligence/Starwork/releases/download/v2.0.0/Starwork-Setup.exe) · [Release notes and checksum](https://github.com/starlightintelligence/Starwork/releases/tag/v2.0.0)

## Upgrade from 1.2.2

Close Starwork, download Starwork-Setup.exe and check its SHA-256 against the release. Run the installer and pair again. This beta is unsigned. Version 1.2.2 will not install it automatically. The dashboard checks for new versions on startup and offers a manual download.

## Connect a PC

1. Open Starwork from Starlight chat. Choose **Ask** or **Read-only** before pairing. Use **Connect Starwork** on the same computer and verify the matching code, or enter the code in the desktop window. Never pair with someone else's code.
2. For automatic reconnection, tick **Remember this PC** before entering the code manually. Windows protects the device credential. It expires with the authorizing session. Signing out of that session, revoking the PC or resetting the account's sessions ends access. Reconnect after changing a folder or settings.
3. Choose **Agent mode** in a personal chat. Select the Starwork badge to switch PCs, view status or revoke access. A running tool cannot switch machines. The selected PC applies to the account.
4. In the desktop window, **Pause** holds further actions. **Stop** or Ctrl+Alt+End also requests cancellation. Resume locally. Escape interrupts supported automation. An action already underway may partially complete. Check actual results before retrying.

## Try a task

- Choose a folder while disconnected. Ask for an inventory, duplicate report, a phrase search, an exact text patch or a batch of file moves. The optional local search cache lives in memory. Search checks up to 5,000 entries and 64 MB per scan, with up to 100 results. It skips hidden folders and reads bounded text excerpts.
- Review the **Changes** tab before approving. Undo restores the last supported edit if the affected files have not changed. Ten changes are kept in memory per client. The 2 MB project limit applies to individual files. Moves copy file contents, so filesystem metadata can change. Keep backups. Undo does not cover commands, clicks or external services.
- Create DOCX paragraphs, tab-separated XLSX rows, PPTX slides or a PDF. Replace matching text runs in Office files or append pages to a PDF. Advanced Office formatting, formulas and embedded objects may not survive conversion. Use copies for important documents. Ask Agent to deliver an existing Starlight file to your folder.
- Use **Workflows → Teach** to collect supported successful actions. **Capture** samples a named button, menu item or link after a countdown. Finish, edit and save the JSON locally. **Copy to Agent** places a prompt on the clipboard for review in Starlight. Review the data before pasting it. Workflow files can contain paths, searches and document text.
- On Flare and Nova, use Windows accessibility controls, OCR and coordinate actions. To share your desktop, enable **Share screen** on the PC and **View screen** in the browser. This sends reduced snapshots of all monitors through Starlight while viewed, for up to 15 minutes. Close sensitive windows first.
- **Settings → Browser extension** opens a folder. Use Load unpacked in Chrome or Edge and enter the extension ID in Starwork. When an Agent browser request is waiting, open the extension on the intended tab. Review the origin and action. Keep the popup open until the result returns. Each request requires a separate choice. Navigation can close the popup before the result arrives.

## Privacy and permissions

Orbit and higher support local tools. Flare and Nova add desktop automation. In Ask mode, you can allow reads in the selected folder or supported window for the current task or 15 minutes. Clear grants on the PC. The folder limits direct file operations. Shell commands and GUI actions can affect other locations. Auto mode grants broad access. Do not use it for unfamiliar tasks. Avoid working with credentials, payment data and private material. Approved tool results can leave the computer.

## Build and check

Use Windows x64, Python 3.12 and the .NET Framework C# compiler. Install the dependencies with `python -m pip install -r requirements.txt pyinstaller`. Provide Tesseract with its DLLs and English trained data under `tesseract/` or pass `-OCR` to `build.ps1`. Run `python -m unittest test_projects`, then `./build.ps1`. The script compiles the app, launcher and installer, then runs the packaged self-test.

Run from source with `python main.py`. For the terminal interface, use `python main.py --console --cwd "C:\Projects"`. The optional browser extension needs the installed executable.
