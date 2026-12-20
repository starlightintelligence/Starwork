# Starwork (beta)

**Starwork is in beta.** It is the open-source desktop bridge for [Starlight](https://starlightapp.org), the large AI laboratory. Starwork connects Starlight to your own Windows PC over a WebSocket, so Starlight's models can run commands, work with files, and automate system actions on your machine, with permission checks you control.

- Website: https://starlightapp.org/starwork
- Source: https://github.com/starlightintelligence/Starwork
- License: MIT (see [LICENSE](LICENSE))

## Download (beta)

**Starwork-Setup.exe, version 1.2.2 (beta), 20 December 2026**

Download: https://github.com/starlightintelligence/Starwork/releases/download/v1.2.2/Starwork-Setup.exe

Release page: https://github.com/starlightintelligence/Starwork/releases/tag/v1.2.2 Size: 72,706,270 bytes
- SHA-256: `6b07dba425cf45d34e196f2d6c9e169876cd7bf66e0e5b67835f0ca0bb7e6c87`

Verify the SHA-256 after downloading and before running the installer.

## Quick start from source

1. Install dependencies:

```bash
pip install -r requirements.txt
```

2. Run the bridge:

```bash
python main.py
```

3. On first run you will be prompted for:
   - Your Starlight API key (get one from Starlight Studio > API Keys)
   - Permission mode (read-only / ask per command / auto-approve)

4. Once connected, chat with Starlight in your browser. The models will use `local_*` tools to run commands on your PC.

## Command-line options

```
python main.py --mode auto --key <your-api-key> --server wss://starlightapp.org
```

- `--mode`: `readonly`, `ask`, or `auto`
- `--key`: Your Starlight API key
- `--server`: Server URL (default: wss://starlightapp.org)
- `--cwd`: Default working directory

## Permission modes

1. **Read-only**: Starlight can read files and list directories, but cannot execute commands or write files.
2. **Ask per command**: Starwork prompts you (y/n) before each action.
3. **Auto-approve**: All actions are approved automatically. Use with caution.

## Build the installer from source (Windows)

```bat
build.bat
```

This installs the Python dependencies, builds the app with Nuitka, compiles the C# launcher and installer, and packages `Starwork-Setup.exe`.

## Config file

Stored at `~/.starlight/bridge.json`:

```json
{
  "api_key": "<your-api-key>",
  "server_url": "wss://starlightapp.org",
  "mode": "ask",
  "default_cwd": "C:\\Users\\you"
}
```

## How it works

1. Starwork opens a WebSocket to `wss://starlightapp.org/api/local/bridge`.
2. When you chat with Starlight, the model detects the bridge is connected and gets `local_*` tools.
3. The model calls `local_exec`, `local_write`, and similar tools; the server routes these to your bridge over the WebSocket.
4. Starwork executes them locally, with permission checks, and sends the results back.
5. The model uses the results and continues.

Connect GitHub directly in Starlight for repository work. Use Starwork to run commands on your own PC.

## Beta status

Starwork is beta software. Expect rough edges, keep the permission mode on **ask** unless you fully trust the task, and report problems via https://starlightapp.org/support.

## License

MIT. Copyright (c) 2026 Kuzey Aral and the Starlight team. See [LICENSE](LICENSE).
