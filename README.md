# Starwork 2.2.1 for Windows

Starwork connects a Windows PC to [Starlight](https://starlightapp.org/chat). The desktop app runs with your Windows account's permissions. Review each request before approving it.

[Download the Windows installer](https://github.com/starlightintelligence/Starwork/releases/download/v2.2.1/Starwork-Setup.exe) · [Release notes and checksum](https://github.com/starlightintelligence/Starwork/releases/tag/v2.2.1)

## Upgrade

Close Starwork, download Starwork-Setup.exe and check its SHA-256 against the release. Run the installer. A PC that 2.0 or 2.1 remembered stays paired, 1.2.2 has to pair again. This beta is unsigned.

From 2.2 on Starwork updates itself. It looks for a new version every three hours, downloads the installer from this repository and runs it only if its size and SHA-256 are the ones starlightapp.org names. It installs while the window is in the tray or minimized and nothing has happened for ten minutes, or when you quit. **Restart to update** does it at once. Turn it off under **Settings → Update automatically**.

## Connect a PC

1. Open Starwork from Starlight chat. Choose **Ask** or **Read-only** before pairing. Use **Open Starwork** on the same computer and compare the codes, or enter the code in the desktop window. Never pair with someone else's code.
2. For automatic reconnection, turn on **Remember this PC** before entering the code manually. Windows protects the device credential. It expires with the authorizing session. Signing out of that session, revoking the PC or resetting the account's sessions ends access. Changing the folder reconnects a remembered PC. Settings apply right away.
3. Choose **Agent mode** in a personal chat. Select the Starwork badge to switch PCs, view status or revoke access. A running tool cannot switch machines. The selected PC applies to the account.
4. In the desktop window, **Pause** holds further actions. **Stop** or Ctrl+Alt+End also requests cancellation. Resume locally. Escape interrupts supported automation. An action already underway may partially complete. Check actual results before retrying.

## Try a task

- Choose a folder while disconnected. Ask for an inventory, duplicate report, a phrase search, an exact text patch or a batch of file moves. The optional local search cache lives in memory. Search checks up to 5,000 entries and 64 MB per scan, with up to 100 results. It skips hidden folders and reads bounded text excerpts.
- Review the **Changes** page before approving. Undo restores the last supported edit if the affected files have not changed. Ten changes are kept in memory per client. The 2 MB project limit applies to individual files. Moves copy file contents, so filesystem metadata can change. Keep backups. Undo does not cover commands, clicks or external services.
- Create DOCX paragraphs, tab-separated XLSX rows, PPTX slides or a PDF. Replace matching text runs in Office files or append pages to a PDF. Advanced Office formatting, formulas and embedded objects may not survive conversion. Use copies for important documents. Ask Agent to deliver an existing Starlight file to your folder.
- Use **Workflows → Record** to collect supported successful actions. **Add a click** samples a named button, menu item or link after a countdown. Finish, remove steps or edit them as text, and save the file locally. **Copy for Starlight** places a prompt on the clipboard for review in Starlight. Review the data before pasting it. Workflow files can contain paths, searches and document text.
- On Flare and Nova, use Windows accessibility controls, OCR and coordinate actions. To share your desktop, choose **Share screen** on the PC and **View screen** in the browser. This sends reduced snapshots of all monitors through Starlight while viewed, for up to 15 minutes. Close sensitive windows first.
- On Flare and Nova, Starlight can browse in the **Starwork browser**: its own window of your Chrome, Edge or Brave with a separate profile. Your normal browser, its sign-ins and history stay out of it. Starlight opens pages, reads them, clicks, types and presses keys there. In Ask mode you see each action and its site first, and can allow reads of one site for the task or 15 minutes. Password, one-time-code and card fields are never read or filled. To let Starlight use an account, sign in yourself under **Settings → Starwork browser → Open**. **Clear data** closes the window and deletes that profile. While the window is open, other programs of your Windows account could also control it.

## Privacy and permissions

Orbit and higher support local tools. Flare and Nova add desktop automation. In Ask mode, you can allow reads in the selected folder or supported window for the current task or 15 minutes. Reset them on the PC under **Settings → Allowed approvals**. The folder limits direct file operations. Shell commands and GUI actions can affect other locations. Auto mode grants broad access. Do not use it for unfamiliar tasks. Avoid working with credentials, payment data and private material. Approved tool results can leave the computer.

## Build and check

Use Windows x64, Python 3.12 and the .NET Framework C# compiler. Install the dependencies with `python -m pip install -r requirements.txt pyinstaller`. Provide Tesseract with its DLLs and English trained data under `tesseract/` or pass `-OCR` to `build.ps1`. Run `python -m unittest test_dashboard test_projects test_actions test_updater test_browser`, then `./build.ps1`. The script builds the app and launcher, runs the packaged app self-test, then builds the installer.

The window is `dashboard.py` (Qt, PySide6) with its look in `theme.py`. The bundled Instrument Sans and Instrument Serif fonts are under the SIL Open Font License (`assets/fonts`).

Run from source with `python main.py`. For the terminal interface, use `python main.py --console --cwd "C:\Projects"`.

## Code signing policy

Starwork 2.2.1 is unsigned. The published SHA-256 checks the downloaded bytes against the announced file. No signing service has approved this project. See the [release checks](SIGNING.md) and [privacy policy](https://starlightapp.org/privacy). The desktop client connects to a paid service. Tool output and screen snapshots can leave the device. Automatic updates contact the release service and download files from GitHub.
