"""WebSocket client for Starwork — connects to the server and handles requests."""

import asyncio
import json
import os
import platform
import time
import ssl
from urllib.parse import urlencode, urlparse

import websockets
from websockets.exceptions import ConnectionClosed, ConnectionClosedOK

import executor
import permissions
import ui
from version import APP_VERSION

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


def brief(msg):
    """The command or path of a request, for the list on this PC. Never typed text."""
    field = {
        "exec": "command",
        "app_launch": "command",
        "read": "path",
        "write": "path",
        "list": "path",
        "project": "path",
        "os_focus_window": "title",
        "os_browser": "url",
    }.get(msg.get("type"))
    return " ".join(str(msg.get(field) or "").split())[:200] if field else ""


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
        self.paused = self.sharing = self.connected = False
        self.watch_until = self.share_until = 0
        self.view_generation = 0
        self.tasks, self.grants = {}, {}
        self.activity = ""
        self.project = None
        self.pending_changes = {}
        self.stops = {}
        self.lock = asyncio.Lock()
        self.callback = config.get("callback", lambda *args: None)
        self.resume = config.get("resume", "")
        self.ws = None
        if self.default_cwd:
            from project import Project

            self.project = Project(self.default_cwd)
            self.project.index_enabled = config.get("index_enabled", False)
        self._running = False
        self._reconnect_delay = 1.0
        self._max_reconnect_delay = 30.0
        # Pending approval decisions: request_id -> asyncio.Future
        self._pending_approval_futures: dict[str, asyncio.Future] = {}

    def interrupt(self, action="stop"):
        self.paused = True
        self.sharing = False
        self.grants.clear()
        permissions.set_auto_allow(False)
        if action == "stop":
            _get_overlay()._abort_event.set()
            _get_overlay().hide()
            for task in list(self.tasks.values()):
                task.cancel()

    def continue_work(self):
        _get_overlay().reset_abort()
        self.paused = False

    def _build_ws_url(self) -> str:
        """Build the WebSocket URL with auth and metadata."""
        base = self.server_url.rstrip("/")
        ws_url = base.replace("https://", "wss://").replace("http://", "ws://")
        params = {
            "mode": self.mode,
            "machine": self.machine_name,
            "protocol": "2",
            "remember": "1" if self.config.get("remember") else "0",
        }
        return f"{ws_url}/api/local/bridge?{urlencode(params)}"

    def _auth_headers(self):
        name = (
            "additional_headers"
            if int(websockets.__version__.split(".")[0]) >= 14
            else "extra_headers"
        )
        if self.pairing_code:
            return {name: {"X-Starwork-Code": self.pairing_code}}
        return {name: {"Authorization": f"Bearer {self.resume or self.api_key}"}}

    async def run(self):
        """Main loop — connect, handle messages, reconnect on disconnect."""
        if not self.server_url.startswith(("https://", "wss://")) and urlparse(
            self.server_url
        ).hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("Secure server required")
        self._running = True
        attempt = 0

        while self._running:
            monitor = None
            try:
                url = self._build_ws_url()
                ui.render_info(f"Connecting to {self.server_url}...")
                ssl_ctx = None
                if url.startswith("wss://"):
                    # Mirror auth.py: verify TLS for every non-loopback host.
                    # The WebSocket handshake carries the user's API token (or a
                    # pairing code) and the bridge executes OS automation on
                    # server instructions - accepting any certificate here
                    # let a network attacker capture the token and inject
                    # bridge commands. Self-signed local deployments opt out
                    # explicitly with STARWORK_INSECURE_TLS=1.
                    ssl_ctx = ssl.create_default_context()
                    host = urlparse(self.server_url).hostname or ""
                    insecure = os.environ.get(
                        "STARWORK_INSECURE_TLS", ""
                    ).strip().lower() in ("1", "true", "yes")
                    if host in ("localhost", "127.0.0.1", "::1") or insecure:
                        ssl_ctx.check_hostname = False
                        ssl_ctx.verify_mode = ssl.CERT_NONE
                async with websockets.connect(
                    url,
                    max_size=5_000_000,
                    ping_interval=30,
                    ping_timeout=10,
                    close_timeout=5,
                    ssl=ssl_ctx,
                    **self._auth_headers(),
                ) as ws:
                    # Connected
                    self._reconnect_delay = 1.0
                    attempt = 0

                    data = json.loads(await asyncio.wait_for(ws.recv(), timeout=12))
                    if (
                        data.get("type") != "connected"
                        or data.get("mode") not in permissions.VALID_MODES
                    ):
                        raise ValueError()
                    self.mode = data["mode"]
                    self.connected = True
                    self.ws = ws
                    self.callback("connected", self.mode)
                    if data.get("resume"):
                        self.resume, self.pairing_code = data["resume"], None
                        self.callback("resume", self.resume)
                    from desktop import status

                    monitor = asyncio.create_task(status(self, ws))
                    ui.render_status(
                        True, self.server_url, self.mode, self.machine_name
                    )
                    print()  # blank line

                    # Send initial status
                    await ws.send(
                        json.dumps(
                            {
                                "type": "status",
                                "mode": self.mode,
                                "machine_name": self.machine_name,
                                "app": APP_VERSION,
                            }
                        )
                    )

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

                        if msg_type == "control":
                            action = msg.get("action")
                            if action in ("stop", "pause"):
                                self.interrupt(action)
                            elif action in ("view", "hide"):
                                if action == "hide" or time.monotonic() >= self.watch_until:
                                    self.view_generation += 1
                                self.watch_until = (
                                    time.monotonic() + 4 if action == "view" else 0
                                )
                            continue
                        if msg_type == "cancel":
                            task = self.tasks.get(msg.get("id"))
                            if task:
                                task.cancel()
                            continue
                        # Handle approval decision inline (must not be blocked by tool tasks)
                        if msg_type == "approval_decision":
                            await self._handle_approval_decision(msg)
                            continue

                        # Tool requests run concurrently so the loop keeps receiving
                        if msg.get("id"):
                            if len(self.tasks) >= 12 or msg["id"] in self.tasks:
                                await ws.send(
                                    json.dumps({"id": msg["id"], "status": "blocked"})
                                )
                                continue
                            task = asyncio.create_task(
                                self._handle_tool_request(ws, msg)
                            )
                            self.tasks[msg["id"]] = task
                            task.add_done_callback(
                                lambda t, key=msg["id"]: self.tasks.pop(key, None)
                            )
                            _pending_tasks.add(task)
                            task.add_done_callback(_pending_tasks.discard)

            except ConnectionClosedOK:
                ui.render_disconnect()
            except ConnectionClosed as e:
                ui.render_disconnect()
                if e.rcvd and e.rcvd.code in (4401, 4403):
                    self.callback("forget", "")
                    break
            except Exception as e:
                refused = (
                    getattr(getattr(e, "response", None), "status_code", 0) == 403
                )
                self.callback("trouble", (refused, bool(self.pairing_code)))
                if refused:
                    if self.resume:
                        self.callback("forget", "")
                    break
            except KeyboardInterrupt:
                break

            finally:
                self.connected = self.sharing = False
                self.watch_until = 0
                self.ws = None
                self.callback("disconnected", "")
                self.grants.clear()
                permissions.set_auto_allow(False)
                tasks = [*self.tasks.values()] + ([monitor] if monitor else [])
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                self.tasks.clear()
            if not self._running:
                break

            # Pairing codes are single-use — can't reconnect
            if self.pairing_code:
                ui.render_info("Pairing code sessions cannot reconnect.")
                ui.render_info("Generate a new code from the browser and restart.")
                break

            # Reconnect with backoff
            attempt += 1
            self._reconnect_delay = min(
                self._reconnect_delay * 2, self._max_reconnect_delay
            )
            ui.render_reconnecting(attempt, self._reconnect_delay)
            try:
                await asyncio.sleep(self._reconnect_delay)
            except asyncio.CancelledError:
                break

    async def stop(self):
        """Stop the client."""
        self._running = False
        self.interrupt()
        if self.ws:
            await self.ws.close()

    async def _handle_approval_decision(self, msg):
        """Handle an approval decision from the web UI."""
        request_id = msg.get("id", "")
        approved = msg.get("approved", False)
        auto_allow = msg.get("auto_allow", False)

        future = self._pending_approval_futures.pop(request_id, None)
        if future and not future.done():
            if approved and auto_allow and self.mode == "ask":
                permissions.set_auto_allow(True)
            future.set_result({"approved": approved, "grant": msg.get("grant")})

    async def _handle_tool_request(self, ws, msg):
        """Handle a tool request from the server."""
        key, kind = msg.get("id", ""), msg.get("type", "")
        outcome = ""
        try:
            if self.paused:
                await ws.send(json.dumps({"id": key, "status": "blocked"}))
                return
            import threading

            self.stops[key] = threading.Event()
            self.activity = kind
            self.callback("started", (key, kind, brief(msg)))
            await self._request(ws, dict(msg))
        except asyncio.CancelledError:
            outcome = "aborted"
            if self.connected:
                await ws.send(json.dumps({"id": key, "status": "aborted"}))
            raise
        except Exception as exc:
            outcome = "error"
            ui.render_error(f"{kind} failed ({type(exc).__name__})")
            if not isinstance(exc, ConnectionClosed):
                reason = executor.failure(exc)["reason"]
                await ws.send(json.dumps({"id": key, "status": "error", "reason": reason}))
        finally:
            if key in self.stops:
                self.stops.pop(key).set()
            self.activity = ""
            self.pending_changes.pop(key, None)
            self._pending_approval_futures.pop(key, None)
            # Without a result this request was denied, blocked or ran out of time.
            self.callback("finished", (key, outcome))

    async def _request(self, ws, msg):
        msg_id = msg.get("id", "")
        msg_type = msg.get("type", "")
        ts = ui.now()

        if msg_type.startswith("os_") and not self.config.get(
            "automation_enabled", True
        ):
            await ws.send(
                json.dumps(
                    {"id": msg_id, "status": "blocked", "reason": "Automation disabled"}
                )
            )
            return

        if msg_type == "os_browser":
            import browser

            try:
                msg["_page"] = await browser.where(msg)
            except (browser.Problem, OSError) as why:
                reason = str(why) if isinstance(why, browser.Problem) else "no_page"
                self.callback("result", (msg, "error"))
                await ws.send(
                    json.dumps({"id": msg_id, "status": "error", "reason": reason})
                )
                return

        # Build a human-readable detail string for display and permission check
        kind = msg_type
        action = msg.get("action", "")
        if msg_type == "clipboard" and action == "get":
            kind = "clipboard_get"
        if msg_type == "project" and action in (
            "search",
            "inventory",
            "duplicates",
            "extract",
            "history",
        ):
            kind = "project_read"
        if (
            msg_type in ("read", "write", "list", "exec", "app_launch", "project")
            and self.project
        ):
            key = "cwd" if msg_type in ("exec", "app_launch") else "path"
            msg[key] = str(self.project.path(msg.get(key)))
        if msg_type == "write":
            msg["action"] = "write"
        if msg_type in ("write", "project") and kind != "project_read" and self.project:
            if self.mode == "readonly" or (msg_type == "project" and action == "write"):
                await ws.send(json.dumps({"id": msg_id, "status": "blocked"}))
                return
            changes = await asyncio.to_thread(self.project.prepare, msg)
            self.pending_changes[msg_id] = changes
            detail = self.project.preview(changes, msg)
            self.callback(
                "diff",
                await asyncio.to_thread(
                    lambda: "\n".join(self.project.diff(changes))[:50000]
                ),
            )
        else:
            detail = self._describe_request(msg)
        ui.render_command(ts, msg_type, msg_type)

        # App allowlist, enforced BEFORE the approval prompt so that "auto"
        # mode cannot drive an application the user never allowlisted. Checked
        # against the active window, because a click or keystroke does not name
        # its target.
        active_title = None
        if msg_type in permissions.OS_ACTIONS and permissions.get_app_allowlist():
            active_title = ""
            try:
                if msg_type == "os_browser":  # Acts in its own window, not the active one.
                    active_title = browser.NAME
                else:
                    active_title = _get_automation()._get_active_window_title()
            except Exception:
                active_title = ""
            if not permissions.target_allowed(
                msg_type, msg.get("title", ""), active_title
            ):
                reason = "Blocked by the OS automation app allowlist: " + (
                    active_title or detail
                )
                ui.render_blocked(reason)
                await ws.send(
                    json.dumps(
                        {
                            "id": msg_id,
                            "status": "blocked",
                            "reason": reason,
                        }
                    )
                )
                return

        # Check if this action needs interactive approval via web UI
        if self.project and msg_type in {
            "os_type",
            "os_hotkey",
            "os_key",
            "os_control",
            "os_click",
            "os_drag",
            "os_scroll",
        }:
            import win32gui

            import windows

            msg["_handle"] = win32gui.GetForegroundWindow()
            msg["_owner"] = windows.owner(msg["_handle"])
            detail = win32gui.GetWindowText(msg["_handle"]) + "\n" + detail
        scope = ""
        if (
            self.mode == "ask"
            and kind in {"read", "list", "project_read"}
            and self.project
        ):
            scope = str(self.project.root)
        if (
            self.project
            and self.mode == "ask"
            and kind == "os_control"
            and action in ("inspect", "wait")
        ):
            scope = f"{win32gui.GetWindowText(msg['_handle'])} · {msg['_handle']}"
        if msg_type == "os_browser" and self.mode == "ask" and action in browser.READS:
            scope = f"{browser.NAME} · {msg['_page'][1]}"
        allowed = scope and (
            self.grants.get((scope, msg.get("task")), 0) > time.monotonic()
            or self.grants.get((scope, "timed"), 0) > time.monotonic()
        )
        if not allowed and (
            permissions.should_ask_permission(self.mode, kind)
            or self.mode == "ask"
            and self.project
            and kind
            in {
                "exec",
                "process_kill",
                "app_launch",
                "clipboard",
                "write",
                "project",
                "os_type",
                "os_browser",
            }
        ):
            loop = asyncio.get_event_loop()
            approval_future: asyncio.Future = loop.create_future()
            self._pending_approval_futures[msg_id] = approval_future
            self.callback("approval", (msg_id, msg_type))
            # Send pending_approval status to server (relayed to web UI)
            ui.render_pending_approval(msg_type, msg_type)
            await ws.send(
                json.dumps(
                    {
                        "id": msg_id,
                        "status": "pending_approval",
                        "action": msg_type,
                        "detail": detail,
                        "scope": scope,
                    }
                )
            )

            # Wait for the web UI approval decision
            try:
                decision = await asyncio.wait_for(
                    approval_future, timeout=APPROVAL_TIMEOUT
                )
            except asyncio.TimeoutError:
                self._pending_approval_futures.pop(msg_id, None)
                ui.render_approval_timeout()
                await ws.send(
                    json.dumps(
                        {
                            "id": msg_id,
                            "status": "denied",
                            "reason": "Approval timed out",
                        }
                    )
                )
                return

            if not decision.get("approved"):
                ui.render_denied_by_web()
                await ws.send(
                    json.dumps(
                        {
                            "id": msg_id,
                            "status": "denied",
                            "reason": "User denied this action",
                        }
                    )
                )
                return

            if scope and decision.get("grant") in ("task", "timed") and msg.get("task"):
                key = (scope, "timed" if decision["grant"] == "timed" else msg["task"])
                self.grants[key] = time.monotonic() + 900
            ui.render_approved()

        elif not allowed:
            # Non-interactive permission check (readonly / auto / read-only safe actions)
            allowed = permissions.check_permission(self.mode, msg_type, detail)
            if not allowed:
                if self.mode == permissions.MODE_READONLY:
                    reason = "Read-only mode: this action is not allowed"
                    ui.render_blocked(reason)
                    await ws.send(
                        json.dumps(
                            {
                                "id": msg_id,
                                "status": "blocked",
                                "reason": reason,
                            }
                        )
                    )
                else:
                    ui.render_denied("User denied")
                    await ws.send(
                        json.dumps(
                            {
                                "id": msg_id,
                                "status": "denied",
                                "reason": "User denied this action",
                            }
                        )
                    )
                return

        async with self.lock:
            if self.paused or self.project and _get_overlay().is_aborted():
                await ws.send(json.dumps({"id": msg_id, "status": "blocked"}))
                return
            if msg.get("_handle"):
                import win32gui

                import windows

                # Answering in the browser put that in front. Go back to the approved window, no other.
                if win32gui.GetForegroundWindow() != msg["_handle"] and not (
                    msg["_owner"]
                    and windows.owner(msg["_handle"]) == msg["_owner"]
                    and await asyncio.to_thread(windows.bring_up, msg["_handle"])
                ):
                    await ws.send(json.dumps({"id": msg_id, "status": "blocked"}))
                    return
            try:
                await self._perform(ws, msg, active_title)
            finally:
                if msg_type in permissions.OS_ACTIONS:
                    _get_overlay().hide()
                    if _get_overlay().is_aborted():
                        self.paused = True

    async def _perform(self, ws, msg, active_title):
        msg_id, msg_type = msg["id"], msg["type"]
        detail = msg_type.replace("_", " ")
        if msg_type in ("os_click", "os_move", "os_drag"):
            detail += (
                " · "
                + str(msg.get("x", msg.get("x1")))
                + ", "
                + str(msg.get("y", msg.get("y1")))
            )
        # Show overlay for OS automation actions
        is_os_action = msg_type in permissions.OS_ACTIONS
        if is_os_action:
            overlay_mod = _get_overlay()
            if msg_type not in {
                "os_screenshot",
                "os_find_text",
                "os_find_image",
                "os_list_windows",
                "os_get_active_window",
            }:
                overlay_mod.show(detail)
            if overlay_mod.is_aborted():
                ui.render_denied("Aborted (ESC)")
                await ws.send(
                    json.dumps(
                        {
                            "id": msg_id,
                            "status": "aborted",
                            "reason": "Automation aborted by user (ESC)",
                        }
                    )
                )
                overlay_mod.hide()
                return

        # Execute the request
        if (
            active_title is not None
            and msg_type in ("os_type", "os_key", "os_hotkey")
            and _get_automation()._get_active_window_title() != active_title
        ):
            result = {
                "status": "blocked",
                "reason": "Focused window changed during approval",
            }
        else:
            result = await self._execute_request(msg)

        self.callback(
            "result",
            (msg, "failed" if result.get("exit_code") else result.get("status")),
        )
        if self.project:
            import audit_log

            audit_log.log_action(msg_type, result.get("status"))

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
                    ui.render_output(
                        f"{marker} {e.get('name', '')} ({e.get('size', '')})"
                    )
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
        if msg_type == "os_browser":
            from browser import describe

            return describe(msg)
        if msg_type in ("project", "os_control"):
            return json.dumps(
                {k: v for k, v in msg.items() if k not in ("id", "task", "payload")},
                ensure_ascii=False,
            )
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
            return (
                f"clipboard set {json.dumps(msg.get('content', ''))}"
                if action == "set"
                else f"clipboard {action}"
            )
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
            signal = self.stops.get(msg["id"])

            def stopped():
                return (
                    self.paused
                    or (signal and signal.is_set())
                    or _get_overlay().is_aborted()
                )

            if msg["id"] in self.pending_changes:
                return await asyncio.to_thread(
                    self.project.commit,
                    self.pending_changes[msg["id"]],
                    msg.get("action") == "undo",
                    stopped,
                )
            if msg_type == "project":
                output = await asyncio.to_thread(self.project.scan, msg, stopped)
                return {"status": "ok", "result": output}
            if msg_type == "os_control":
                from desktop import controls

                result = await asyncio.to_thread(controls, msg, stopped, msg["_handle"])
                return {"status": "ok", "result": result}
            if msg_type == "os_browser":
                from browser import request

                return await request(msg, stopped)
            if msg_type == "exec":
                return await executor.execute_exec(
                    command=msg.get("command", ""),
                    cwd=msg.get("cwd", ""),
                    timeout=msg.get("timeout", 30),
                    output=lambda t: self.callback(
                        "output", (msg["id"], msg.get("command", ""), t)
                    ),
                    stopped=stopped,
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
                if self.config.get("notify"):  # The desktop window shows it from the tray.
                    if self.config["notify"]():
                        self.callback("message", (msg.get("title", ""), msg.get("message", "")))
                        return {"status": "ok"}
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
                    title=msg.get("title", ""),
                    exact=bool(permissions.get_app_allowlist()),
                )
            elif msg_type == "os_get_active_window":
                return await automation_mod.execute_get_active_window()
            else:
                return {"status": "error", "error": f"Unknown request type: {msg_type}"}
        except Exception as e:
            return {"status": "error", "error": str(e)}
