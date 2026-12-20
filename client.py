"""WebSocket client for Starwork — connects to the server and handles requests."""

import asyncio
import json
import os
import platform
import ssl
import sys
from urllib.parse import urlencode, urlparse

import websockets
from websockets.exceptions import ConnectionClosed, ConnectionClosedOK

import executor
import permissions
import ui

# Lazy imports — only loaded when needed to reduce startup time
_overlay = None
_automation = None


def _get_overlay():
    """Lazy-load the overlay module (for OS automation)."""
    global _overlay
    if _overlay is None:
        import overlay as _overlay_mod
        _overlay = _overlay_mod
    return _overlay


def _get_automation():
    """Lazy-load the automation module (for OS actions)."""
    global _automation
    if _automation is None:
        import automation as _automation_mod
        _automation = _automation_mod
    return _automation


# Timeout for waiting on web UI approval (seconds)
APPROVAL_TIMEOUT = 120


class BridgeClient:
    """WebSocket client that connects to the Starlight server and handles tool requests."""

    def __init__(self, config: dict):
        self.config = config
        self.api_key = config.get("api_key", "")
        self.pairing_code = config.get("pairing_code")
        self.server_url = config["server_url"]
        self.mode = config.get("mode", "ask")
        self.default_cwd = config.get("default_cwd", "")
        self.machine_name = platform.node()
        self._running = False
        self._reconnect_delay = 1.0
        self._max_reconnect_delay = 30.0
        # Pending approval decisions: request_id -> asyncio.Future
        self._pending_approval_futures: dict[str, asyncio.Future] = {}

    def _build_ws_url(self) -> str:
        """Build the WebSocket URL with auth and metadata."""
        base = self.server_url.rstrip("/")
        ws_url = base.replace("https://", "wss://").replace("http://", "ws://")
        params = {"mode": self.mode, "machine": self.machine_name}
        if self.pairing_code:
            params["code"] = self.pairing_code
        return f"{ws_url}/api/local/bridge?{urlencode(params)}"

    def _auth_headers(self):
        if self.pairing_code:
            return {}
        name = "additional_headers" if int(websockets.__version__.split(".")[0]) >= 14 else "extra_headers"
        return {name: {"Authorization": f"Bearer {self.api_key}"}}

    async def run(self):
        """Main loop — connect, handle messages, reconnect on disconnect."""
        self._running = True
        attempt = 0

        while self._running:
            try:
                url = self._build_ws_url()
                ui.render_info(f"Connecting to {self.server_url}...")
                ssl_ctx = None
                if self.server_url.startswith("wss://"):
                    # Mirror auth.py: verify TLS for every non-loopback host.
                    # The WebSocket handshake carries the user's API token (or a
                    # pairing code) and the bridge executes OS automation on
                    # server instructions - accepting any certificate here
                    # let a network attacker capture the token and inject
                    # bridge commands. Self-signed local deployments opt out
                    # explicitly with STARWORK_INSECURE_TLS=1.
                    ssl_ctx = ssl.create_default_context()
                    host = (urlparse(self.server_url).hostname or "")
                    insecure = os.environ.get("STARWORK_INSECURE_TLS", "").strip().lower() in ("1", "true", "yes")
                    if host in ("localhost", "127.0.0.1", "::1") or insecure:
                        ssl_ctx.check_hostname = False
                        ssl_ctx.verify_mode = ssl.CERT_NONE
                async with websockets.connect(
                    url,
                    ping_interval=30,
                    ping_timeout=10,
                    close_timeout=5,
                    ssl=ssl_ctx,
                    **self._auth_headers(),
                ) as ws:
                    # Connected
                    self._reconnect_delay = 1.0
                    attempt = 0

                    # Wait for server to send resolved mode (from pairing code)
                    try:
                        first_msg = await asyncio.wait_for(ws.recv(), timeout=10)
                        data = json.loads(first_msg)
                        if data.get("type") == "connected" and data.get("mode"):
                            self.mode = data["mode"]
                    except (asyncio.TimeoutError, json.JSONDecodeError, Exception):
                        pass

                    ui.render_status(True, self.server_url, self.mode, self.machine_name)
                    print()  # blank line

                    # Send initial status
                    await ws.send(json.dumps({
                        "type": "status",
                        "mode": self.mode,
                        "machine_name": self.machine_name,
                    }))

                    # Handle messages — each tool request runs as a task
                    # so the loop can still receive approval_decision messages
                    # while a tool request is awaiting approval.
                    _pending_tasks: set = set()
                    async for raw in ws:
                        msg = None
                        try:
                            msg = json.loads(raw)
                        except (json.JSONDecodeError, TypeError):
                            continue

                        msg_type = msg.get("type", "")

                        # Handle ping/pong inline
                        if msg_type == "ping":
                            await ws.send(json.dumps({"type": "pong"}))
                            continue
                        if msg_type == "pong":
                            continue

                        # Handle approval decision inline (must not be blocked by tool tasks)
                        if msg_type == "approval_decision":
                            await self._handle_approval_decision(msg)
                            continue

                        # Tool requests run concurrently so the loop keeps receiving
                        if msg.get("id"):
                            task = asyncio.create_task(self._handle_tool_request(ws, msg))
                            _pending_tasks.add(task)
                            task.add_done_callback(_pending_tasks.discard)

            except ConnectionClosedOK:
                ui.render_disconnect()
            except ConnectionClosed as e:
                ui.render_disconnect()
                ui.render_info(f"Connection closed: {e}")
            except Exception as e:
                ui.render_error(f"Connection error: {e}")
            except KeyboardInterrupt:
                break

            if not self._running:
                break

            # Pairing codes are single-use — can't reconnect
            if self.pairing_code:
                ui.render_info("Pairing code sessions cannot reconnect.")
                ui.render_info("Generate a new code from the browser and restart.")
                break

            # Reconnect with backoff
            attempt += 1
            self._reconnect_delay = min(self._reconnect_delay * 2, self._max_reconnect_delay)
            ui.render_reconnecting(attempt, self._reconnect_delay)
            try:
                await asyncio.sleep(self._reconnect_delay)
            except asyncio.CancelledError:
                break

    async def stop(self):
        """Stop the client."""
        self._running = False

    async def _handle_approval_decision(self, msg):
        """Handle an approval decision from the web UI."""
        request_id = msg.get("id", "")
        approved = msg.get("approved", False)
        auto_allow = msg.get("auto_allow", False)

        if auto_allow:
            permissions.set_auto_allow(True)

        future = self._pending_approval_futures.pop(request_id, None)
        if future and not future.done():
            future.set_result({"approved": approved, "auto_allow": auto_allow})

    async def _handle_tool_request(self, ws, msg):
        """Handle a tool request from the server."""
        msg_id = msg.get("id", "")
        msg_type = msg.get("type", "")
        ts = ui.now()

        if msg_type.startswith("os_") and not self.config.get("automation_enabled", True):
            await ws.send(json.dumps({"id": msg_id, "status": "blocked", "reason": "Automation disabled"}))
            return

        # Build a human-readable detail string for display and permission check
        detail = self._describe_request(msg)
        ui.render_command(ts, msg_type, detail)

        # App allowlist, enforced BEFORE the approval prompt so that "auto"
        # mode cannot drive an application the user never allowlisted. Checked
        # against the active window, because a click or keystroke does not name
        # its target.
        active_title = None
        if msg_type in permissions.OS_ACTIONS and permissions.get_app_allowlist():
            active_title = ""
            try:
                active_title = _get_automation()._get_active_window_title()
            except Exception:
                active_title = ""
            if not permissions.target_allowed(msg_type, msg.get("title", ""), active_title):
                reason = "Blocked by the OS automation app allowlist: " + (active_title or detail)
                ui.render_blocked(reason)
                await ws.send(json.dumps({
                    "id": msg_id,
                    "status": "blocked",
                    "reason": reason,
                }))
                return

        # Check if this action needs interactive approval via web UI
        if permissions.should_ask_permission(self.mode, msg_type):
            # Send pending_approval status to server (relayed to web UI)
            ui.render_pending_approval(msg_type, detail)
            await ws.send(json.dumps({
                "id": msg_id,
                "status": "pending_approval",
                "action": msg_type,
                "detail": detail,
            }))

            # Wait for the web UI approval decision
            loop = asyncio.get_event_loop()
            approval_future: asyncio.Future = loop.create_future()
            self._pending_approval_futures[msg_id] = approval_future

            try:
                decision = await asyncio.wait_for(approval_future, timeout=APPROVAL_TIMEOUT)
            except asyncio.TimeoutError:
                self._pending_approval_futures.pop(msg_id, None)
                ui.render_approval_timeout()
                await ws.send(json.dumps({
                    "id": msg_id,
                    "status": "denied",
                    "reason": "Approval timed out",
                }))
                return

            if not decision.get("approved"):
                ui.render_denied_by_web()
                await ws.send(json.dumps({
                    "id": msg_id,
                    "status": "denied",
                    "reason": "User denied this action",
                }))
                return

            ui.render_approved()

        else:
            # Non-interactive permission check (readonly / auto / read-only safe actions)
            allowed = permissions.check_permission(self.mode, msg_type, detail)
            if not allowed:
                if self.mode == permissions.MODE_READONLY:
                    reason = "Read-only mode: this action is not allowed"
                    ui.render_blocked(reason)
                    await ws.send(json.dumps({
                        "id": msg_id,
                        "status": "blocked",
                        "reason": reason,
                    }))
                else:
                    ui.render_denied("User denied")
                    await ws.send(json.dumps({
                        "id": msg_id,
                        "status": "denied",
                        "reason": "User denied this action",
                    }))
                return

        # Show overlay for OS automation actions
        is_os_action = msg_type in permissions.OS_ACTIONS
        if is_os_action:
            overlay_mod = _get_overlay()
            overlay_mod.show(detail)
            if overlay_mod.is_aborted():
                ui.render_denied("Aborted (ESC)")
                await ws.send(json.dumps({
                    "id": msg_id,
                    "status": "aborted",
                    "reason": "Automation aborted by user (ESC)",
                }))
                overlay_mod.hide()
                return

        # Execute the request
        if (active_title is not None and msg_type in ("os_type", "os_key", "os_hotkey")
                and _get_automation()._get_active_window_title() != active_title):
            result = {"status": "blocked", "reason": "Focused window changed during approval"}
        else:
            result = await self._execute_request(msg)

        # Hide overlay after OS action
        if is_os_action:
            _get_overlay().hide()

        # Display result
        status = result.get("status", "error")
        if status == "ok":
            if msg_type == "exec":
                exit_code = result.get("exit_code", 0)
                stdout = result.get("stdout", "")
                stderr = result.get("stderr", "")
                if stdout:
                    ui.render_output(stdout)
                if stderr:
                    ui.render_output(stderr)
                if exit_code == 0:
                    ui.render_success(exit_code)
                else:
                    ui.render_failure(exit_code)
            elif msg_type == "write":
                ui.render_success(extra=f"{result.get('bytes', 0)} bytes")
            elif msg_type == "read":
                content = result.get("content", "")
                if content:
                    lines = content.splitlines()
                    preview = "\n".join(lines[:20])
                    if len(lines) > 20:
                        preview += f"\n... ({len(lines)} lines total)"
                    ui.render_output(preview)
                ui.render_success()
            elif msg_type == "list":
                entries = result.get("entries", [])
                path = result.get("path", "")
                for e in entries[:30]:
                    marker = "[DIR]" if e.get("is_dir") else "[FILE]"
                    ui.render_output(f"{marker} {e.get('name', '')} ({e.get('size', '')})")
                if len(entries) > 30:
                    ui.render_output(f"... ({len(entries)} entries total)")
                ui.render_success(extra=path)
            else:
                ui.render_success()
        elif status == "error":
            ui.render_error(result.get("error", "unknown error"))

        # Send result back to server
        result["id"] = msg_id
        await ws.send(json.dumps(result))
        print()  # blank line after each command

    def _describe_request(self, msg: dict) -> str:
        """Build a human-readable description of a request for display."""
        msg_type = msg.get("type", "")
        if msg_type == "exec":
            cmd = msg.get("command", "")
            cwd = msg.get("cwd", "")
            detail = cmd
            if cwd:
                detail += f" (in: {cwd})"
            return detail
        elif msg_type == "write":
            path = msg.get("path", "")
            content = msg.get("content", "")
            return f"Write to {json.dumps(path)}: {json.dumps(content)}"
        elif msg_type == "read":
            return msg.get("path", "")
        elif msg_type == "list":
            return msg.get("path", "") or "(home)"
        elif msg_type == "process_list":
            return "list all processes"
        elif msg_type == "process_kill":
            return f"PID {msg.get('pid', '?')}"
        elif msg_type == "app_launch":
            return msg.get("command", "")
        elif msg_type == "clipboard":
            action = msg.get("action", "get")
            return f"clipboard set {json.dumps(msg.get('content', ''))}" if action == "set" else f"clipboard {action}"
        elif msg_type == "notify":
            return f"{msg.get('title', '')}: {msg.get('message', '')}"
        elif msg_type == "os_screenshot":
            region = msg.get("region", "")
            return f"screenshot {region}" if region else "screenshot"
        elif msg_type == "os_click":
            return f"click {msg.get('button', 'left')} at ({msg.get('x', 0)}, {msg.get('y', 0)}) x{msg.get('clicks', 1)}"
        elif msg_type == "os_type":
            text = msg.get("text", "")
            return f"type {json.dumps(text)}"
        elif msg_type == "os_key":
            return f"key {msg.get('key', '')} ({msg.get('duration_ms', 100)}ms)"
        elif msg_type == "os_hotkey":
            return f"hotkey {'+'.join(msg.get('keys', []))}"
        elif msg_type == "os_scroll":
            return f"scroll {msg.get('amount', 0)}"
        elif msg_type == "os_move":
            return f"move to ({msg.get('x', 0)}, {msg.get('y', 0)})"
        elif msg_type == "os_drag":
            return f"drag ({msg.get('x1', 0)},{msg.get('y1', 0)}) -> ({msg.get('x2', 0)},{msg.get('y2', 0)})"
        elif msg_type == "os_find_image":
            return f"find image (conf={msg.get('confidence', 0.8)})"
        elif msg_type == "os_find_text":
            return f"find text '{msg.get('text', '')}'"
        elif msg_type == "os_list_windows":
            return "list windows"
        elif msg_type == "os_focus_window":
            return f"focus '{msg.get('title', '')}'"
        elif msg_type == "os_get_active_window":
            return "get active window"
        return msg_type

    async def _execute_request(self, msg: dict) -> dict:
        """Execute a tool request and return the result dict."""
        msg_type = msg.get("type", "")

        # Lazy-load automation module only when OS actions are needed
        automation_mod = None
        if msg_type.startswith("os_"):
            if not self.config.get("automation_enabled", True):
                return {"status": "blocked", "reason": "Automation disabled"}
            automation_mod = _get_automation()

        try:
            if msg_type == "exec":
                return await executor.execute_exec(
                    command=msg.get("command", ""),
                    cwd=msg.get("cwd", ""),
                    timeout=msg.get("timeout", 30),
                )
            elif msg_type == "write":
                return await executor.execute_write(
                    path=msg.get("path", ""),
                    content=msg.get("content", ""),
                )
            elif msg_type == "read":
                return await executor.execute_read(
                    path=msg.get("path", ""),
                )
            elif msg_type == "list":
                return await executor.execute_list(
                    path=msg.get("path", ""),
                )
            elif msg_type == "process_list":
                return await executor.execute_process_list()
            elif msg_type == "process_kill":
                return await executor.execute_process_kill(
                    pid=msg.get("pid", 0),
                )
            elif msg_type == "app_launch":
                return await executor.execute_app_launch(
                    command=msg.get("command", ""),
                    cwd=msg.get("cwd", ""),
                )
            elif msg_type == "clipboard":
                return await executor.execute_clipboard(
                    action=msg.get("action", "get"),
                    content=msg.get("content", ""),
                )
            elif msg_type == "notify":
                return await executor.execute_notify(
                    title=msg.get("title", ""),
                    message=msg.get("message", ""),
                )
            elif msg_type == "os_screenshot":
                return await automation_mod.execute_screenshot(
                    region=msg.get("region", ""),
                )
            elif msg_type == "os_click":
                return await automation_mod.execute_click(
                    x=msg.get("x", 0),
                    y=msg.get("y", 0),
                    button=msg.get("button", "left"),
                    clicks=msg.get("clicks", 1),
                )
            elif msg_type == "os_type":
                return await automation_mod.execute_type(
                    text=msg.get("text", ""),
                    interval=msg.get("interval", 0.0),
                )
            elif msg_type == "os_key":
                return await automation_mod.execute_key(
                    key=msg.get("key", ""),
                    duration_ms=msg.get("duration_ms", 100),
                )
            elif msg_type == "os_hotkey":
                return await automation_mod.execute_hotkey(
                    keys=msg.get("keys", []),
                )
            elif msg_type == "os_scroll":
                return await automation_mod.execute_scroll(
                    amount=msg.get("amount", 0),
                    x=msg.get("x", 0),
                    y=msg.get("y", 0),
                )
            elif msg_type == "os_move":
                return await automation_mod.execute_move(
                    x=msg.get("x", 0),
                    y=msg.get("y", 0),
                )
            elif msg_type == "os_drag":
                return await automation_mod.execute_drag(
                    x1=msg.get("x1", 0),
                    y1=msg.get("y1", 0),
                    x2=msg.get("x2", 0),
                    y2=msg.get("y2", 0),
                    duration=msg.get("duration", 0.5),
                )
            elif msg_type == "os_find_image":
                return await automation_mod.execute_find_image(
                    image_b64=msg.get("image", ""),
                    confidence=msg.get("confidence", 0.8),
                )
            elif msg_type == "os_find_text":
                return await automation_mod.execute_find_text(
                    text=msg.get("text", ""),
                )
            elif msg_type == "os_list_windows":
                return await automation_mod.execute_list_windows()
            elif msg_type == "os_focus_window":
                return await automation_mod.execute_focus_window(
                    title=msg.get("title", ""), exact=bool(permissions.get_app_allowlist()),
                )
            elif msg_type == "os_get_active_window":
                return await automation_mod.execute_get_active_window()
            else:
                return {"status": "error", "error": f"Unknown request type: {msg_type}"}
        except Exception as e:
            return {"status": "error", "error": str(e)}
