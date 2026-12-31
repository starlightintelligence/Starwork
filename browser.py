"""Starwork's own browser window: the Chrome or Edge of this PC with a separate profile.

Starwork starts it and speaks to it through the browser's own debugging connection, which
listens on this PC only and refuses web pages. The person's normal browser profile, with its
sign-ins and history, is never touched. Whoever wants Starlight to use an account signs in
to it in this window.
"""

import asyncio
import contextlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import urllib.request
from urllib.parse import urlsplit

HOME = Path(os.getenv("LOCALAPPDATA", str(Path.home()))) / "Starwork" / "browser"
NAME = "Starwork browser"
READS = ("inspect", "read", "wait")
ACTIONS = READS + ("open", "back", "invoke", "fill", "press")
KEYS = {
    "Enter": 13, "Tab": 9, "Escape": 27, "Space": 32, "PageUp": 33, "PageDown": 34, "End": 35,
    "Home": 36, "ArrowLeft": 37, "ArrowUp": 38, "ArrowRight": 39, "ArrowDown": 40,
}
_direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Problem(Exception):
    """Why an action could not be done. Only these fixed words leave the PC."""


# ---------- The window ----------


def programs():
    """Installed browsers that can do this, the person's default one first."""
    import winreg
    from launch import app_paths

    default = ""
    with contextlib.suppress(OSError):
        key = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as choice:
            default = winreg.QueryValueEx(choice, "ProgId")[0].lower()
    names = sorted(
        (("chrome", "chromehtml"), ("msedge", "msedgehtm"), ("brave", "bravehtml")),
        key=lambda item: not default.startswith(item[1]),
    )
    return list(dict.fromkeys(path for name, _ in names for path in app_paths(name)))


def _get(port, path):
    with _direct.open(f"http://127.0.0.1:{port}{path}", timeout=3) as answer:
        return json.loads(answer.read(5_000_000))


def _port():
    """The connection of the open window, or 0. A port taken over by another program does not count."""
    try:
        port, name = (HOME / "DevToolsActivePort").read_text().split()[:2]
        found = _get(int(port), "/json/version").get("webSocketDebuggerUrl", "")
        return int(port) if found.endswith(name) else 0
    except (OSError, ValueError):
        return 0


def _pages(port):
    """Open tabs, the one used last first."""
    return [
        page
        for page in _get(port, "/json/list")
        if page.get("type") == "page" and page.get("webSocketDebuggerUrl")
        and not page.get("url", "").startswith(("devtools:", "chrome-extension:"))
    ]


def _start():
    from launch import own_libraries

    if _port():
        return _port()
    found = programs()
    if not found:
        raise Problem("no_browser")
    HOME.mkdir(parents=True, exist_ok=True)
    for program in found:
        (HOME / "DevToolsActivePort").unlink(missing_ok=True)
        with own_libraries():
            process = subprocess.Popen(
                [program, f"--user-data-dir={HOME}", "--remote-debugging-port=0", "--no-first-run",
                 "--no-default-browser-check", "--disable-sync", "--new-window", "about:blank"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                cwd=str(HOME), close_fds=True,
            )
        until = time.monotonic() + 20
        while time.monotonic() < until:
            port = _port()
            if port and _pages(port):
                return port
            time.sleep(0.2)
        with contextlib.suppress(OSError):
            process.kill()  # Try the next installed browser with a clean start.
    raise Problem("no_start")


def origin(url):
    at = urlsplit(url)
    return f"{at.scheme}://{at.netloc}" if at.scheme in ("http", "https") else "a new tab"


def address(text):
    """The web address in `text`, or an error for anything that is not a plain one."""
    text = str(text or "").strip()
    if not re.match(r"[a-z][a-z0-9+.-]*:(?!\d)", text, re.I):
        text = "https://" + text
    try:
        at = urlsplit(text)
        good = at.scheme.lower() in ("http", "https") and at.hostname and not at.username and at.port != 0
    except ValueError:
        good = False
    if not good or len(text) > 4000 or re.search(r"[\s\x00-\x1f]", text):
        raise Problem("bad_address")
    return text


async def where(msg):
    """The page an action is about: (tab, origin). Checked again right before it runs."""
    if msg.get("action") not in ACTIONS or len(str(msg.get("text") or "")) > 4000:
        raise Problem("bad_request")
    if msg["action"] == "open":
        msg["url"] = address(msg.get("url") or msg.get("text"))
        return None
    if msg["action"] == "press" and msg.get("text") not in KEYS:
        raise Problem("bad_key")
    port = await asyncio.to_thread(_port)
    pages = port and await asyncio.to_thread(_pages, port)
    if not pages:
        raise Problem("no_page")
    return pages[0]["id"], origin(pages[0]["url"])


def describe(msg):
    """What the person reads before they decide."""
    action, name, text = (str(msg.get(k) or "") for k in ("action", "name", "text"))
    if action == "open":
        return "Open " + msg["url"]
    what = {
        "inspect": "Look at the page",
        "read": "Read the page",
        "wait": f'Wait for "{name}"',
        "back": "Go back",
        "invoke": f'Click "{name}"',
        "fill": f'Type {json.dumps(text, ensure_ascii=False)} into "{name}"',
        "press": "Press " + text,
    }[action]
    return what + "\non " + msg["_page"][1]


async def show():
    """Bring the window up, for the person themselves."""
    port = await asyncio.to_thread(_start)
    async with _Tab((await asyncio.to_thread(_pages, port))[0]) as tab:
        await tab.call("Page.bringToFront")


async def clear():
    """Close the window and delete its profile: sign-ins, cookies and history."""
    port = await asyncio.to_thread(_port)
    if port:
        found = await asyncio.to_thread(_get, port, "/json/version")
        with contextlib.suppress(Exception):
            async with _Tab(found) as browser:
                await browser.call("Browser.close")
    for _ in range(40):
        await asyncio.to_thread(shutil.rmtree, HOME, True)
        if not HOME.exists():
            return True
        await asyncio.sleep(0.25)
    return False


# ---------- Speaking to a page ----------


class _Tab:
    def __init__(self, page):
        self.url, self.last = page["webSocketDebuggerUrl"], 0

    async def __aenter__(self):
        import websockets

        extra = {"proxy": None} if int(websockets.__version__.split(".")[0]) >= 15 else {}
        self.ws = await websockets.connect(
            self.url, max_size=20_000_000, open_timeout=5, ping_interval=None, close_timeout=1, **extra
        )
        return self

    async def __aexit__(self, *_):
        await self.ws.close()

    async def call(self, method, **params):
        self.last = key = self.last + 1
        await self.ws.send(json.dumps({"id": key, "method": method, "params": params}))
        async with asyncio.timeout(12):
            while True:
                got = json.loads(await self.ws.recv())
                if got.get("method") == "Page.javascriptDialogOpening":
                    # A question of the page stops everything behind it. "No" is the careful answer.
                    kind = got["params"].get("type")
                    await self.ws.send(json.dumps({
                        "id": 0, "method": "Page.handleJavaScriptDialog",
                        "params": {"accept": kind in ("alert", "beforeunload")},
                    }))
                if got.get("id") == key:
                    if "error" in got:
                        raise Problem("page_changed")
                    return got.get("result", {})

    async def run(self, step, *args):
        """Run part of PAGE beside the page's own scripts, which cannot see or change it."""
        frame = (await self.call("Page.getFrameTree"))["frameTree"]["frame"]["id"]
        world = await self.call("Page.createIsolatedWorld", frameId=frame, worldName="starwork")
        got = await self.call(
            "Runtime.evaluate",
            expression=f"({PAGE})({json.dumps(step)}, ...{json.dumps(args)})",
            contextId=world["executionContextId"], returnByValue=True, userGesture=True,
        )
        if "exceptionDetails" in got:
            raise Problem("page_changed")
        return got["result"].get("value")

    async def settled(self, seconds=12):
        """Wait until the page has loaded. A slow one is used as far as it got."""
        begun, before = time.monotonic(), None
        while time.monotonic() - begun < seconds:
            with contextlib.suppress(Problem, TimeoutError):
                state, length = await self.run("state")
                # Pages that build themselves are ready once their text stops growing.
                enough = state == "complete" or state == "interactive" and time.monotonic() - begun > 4
                if enough and (length == before or time.monotonic() - begun > 6):
                    return
                before = length
            await asyncio.sleep(0.4)


PAGE = r"""(step, name, text) => {
  if (step === "state") return [document.readyState, document.body?.innerText.length || 0];
  const short = s => String(s || "").replace(/\s+/g, " ").trim();
  const all = root => [...root.querySelectorAll("*")].flatMap(e => e.shadowRoot ? [e, ...all(e.shadowRoot)] : [e]);
  const wanted = "button,a[href],input,textarea,select,summary,[contenteditable=''],[contenteditable=true]," +
    "[role=button],[role=link],[role=tab],[role=menuitem],[role=option],[role=checkbox],[role=radio],[role=switch],[role=textbox],[role=combobox],[role=searchbox]";
  // Passwords, codes and cards belong to the person: these fields do not exist here.
  const secret = e => ["password", "hidden", "file"].includes(e.type) || /password|one-time-code|cc-/.test(e.autocomplete || "");
  const label = e => short((e.getAttribute("aria-label") || "").replace(/^(true|false)$/, "") || (e.getAttribute("aria-labelledby") || "").split(/\s+/)
    .map(id => id && document.getElementById(id)?.textContent).filter(Boolean).join(" ") || e.labels?.[0]?.innerText ||
    e.placeholder || (e.matches("input[type=submit],input[type=button]") ? e.value : "") ||
    (e.matches("input,textarea,select") ? "" : e.innerText) || e.title || e.querySelector?.("img[alt]")?.alt || e.name).slice(0, 160);
  const seen = e => { const r = e.getBoundingClientRect(); return r.width > 1 && r.height > 1 && getComputedStyle(e).visibility !== "hidden"; };
  const count = new Map();
  // Several controls with one name become "Name", "Name (2)", "Name (3)".
  const controls = all(document).filter(e => e.matches(wanted) && !e.disabled && !secret(e) && seen(e) && label(e)).map(e => {
    const base = label(e), n = (count.get(base) || 0) + 1;
    count.set(base, n);
    return [e, n > 1 ? `${base} (${n})` : base];
  });
  if (step === "look") {
    const near = e => { const r = e.getBoundingClientRect(); return r.bottom > 0 && r.top < innerHeight ? 0 : r.top >= innerHeight ? 1 : 2; };
    const kind = e => e.getAttribute("role") || (e.tagName === "A" ? "link" : e.tagName === "INPUT" ? e.type : e.tagName.toLowerCase());
    const body = document.querySelector("main,[role=main],article") || document.body;
    return {
      url: location.href.slice(0, 2000), title: short(document.title).slice(0, 300),
      controls: controls.map(([e, n], i) => [near(e), i, e, n]).sort((a, b) => a[0] - b[0] || a[1] - b[1]).slice(0, 120)
        .map(([, , e, n]) => e.tagName === "A" && /^https?:/.test(e.href) ? [kind(e), n, e.href.slice(0, 300)] : [kind(e), n]),
      more_controls: Math.max(0, controls.length - 120),
      text: (short(body?.innerText) || short(document.body?.innerText)).slice(0, name || 2500),
    };
  }
  const plain = short(name).toLowerCase();
  let hits = controls.filter(([, n]) => n === short(name));
  if (!hits.length) hits = controls.filter(([, n]) => n.toLowerCase() === plain);
  if (step === "has") return !!hits.length || (plain && short(document.body?.innerText).toLowerCase().includes(plain));
  if (!hits.length) return "not_found";
  if (hits.length > 1) return "not_unique";
  const e = hits[0][0];
  e.scrollIntoView({ block: "center" });
  if (step === "click") { e.focus?.(); e.click(); return "ok"; }
  if (step === "typed") return short(e.value ?? e.innerText).includes(short(text)) ? "ok" : "not_filled";
  if (e.matches("select")) {
    const option = [...e.options].find(o => short(o.text) === short(text));
    if (!option) return "not_found";
    e.value = option.value;
    for (const type of ["input", "change"]) e.dispatchEvent(new Event(type, { bubbles: true }));
    return "chosen";
  }
  if (e.readOnly || !(e.matches("textarea,input") || e.isContentEditable)) return "not_a_field";
  if (["checkbox", "radio", "button", "submit", "range", "color"].includes(e.type)) return "not_a_field";
  e.focus();
  if (e.select) e.select(); else { const r = document.createRange(); r.selectNodeContents(e); getSelection().removeAllRanges(); getSelection().addRange(r); }
  return "ready";
}"""


async def _look(port, length=0, before=()):
    """What a page shows: the one an action was in, or the tab it opened."""
    pages = await asyncio.to_thread(_pages, port)
    fresh = [page for page in pages if before and page["id"] not in [p["id"] for p in before]]
    same = [page for page in pages if before and page["id"] == before[0]["id"]]
    async with _Tab((fresh or same or pages)[0]) as tab:
        await tab.call("Page.enable")
        if before:
            await tab.call("Page.bringToFront")  # So the next action finds it first.
        await tab.settled()
        return await tab.run("look", length)


async def _act(msg, stop):
    action, name, text = msg["action"], str(msg.get("name") or ""), str(msg.get("text") or "")
    port = await asyncio.to_thread(_start if action == "open" else _port)
    pages = port and await asyncio.to_thread(_pages, port)
    if not pages:
        raise Problem("no_page")
    if action != "open" and (pages[0]["id"], origin(pages[0]["url"])) != tuple(msg["_page"]):
        raise Problem("page_changed")  # It was approved for another page.
    if stop():
        return {"status": "aborted"}
    if action in ("inspect", "read"):
        return {"status": "ok", "result": await _look(port, 20000 if action == "read" else 0)}

    async with _Tab(pages[0]) as tab:
        await tab.call("Page.enable")
        await tab.call("Emulation.setFocusEmulationEnabled", enabled=True)
        if action == "open":
            await tab.call("Page.bringToFront")
            went = {}
            for attempt in range(4):
                try:
                    went = await tab.call("Page.navigate", url=msg["url"])
                except TimeoutError:
                    break  # Slow, not failed: it is looked at below.
                # A browser that has only just started drops its first page.
                if went.get("errorText") != "net::ERR_ABORTED" or went.get("isDownload"):
                    break
                await asyncio.sleep(0.7 * (attempt + 1))
            else:
                raise Problem("not_loaded")
            if went.get("isDownload"):
                raise Problem("download")
            if went.get("errorText"):
                raise Problem("not_loaded")
        elif action == "back":
            past = await tab.call("Page.getNavigationHistory")
            if past["currentIndex"] < 1:
                raise Problem("no_history")
            await tab.call("Page.navigateToHistoryEntry", entryId=past["entries"][past["currentIndex"] - 1]["id"])
        elif action == "wait":
            until = time.monotonic() + 15
            while not await tab.run("has", name):
                if stop():
                    return {"status": "aborted"}
                if time.monotonic() > until:
                    raise Problem("not_found")
                await asyncio.sleep(0.4)
        elif action == "invoke":
            if (done := await tab.run("click", name)) != "ok":
                raise Problem(done)
        elif action == "fill":
            done = await tab.run("field", name, text)
            if done == "ready":
                if text:
                    await tab.call("Input.insertText", text=text)
                else:
                    await _key(tab, "Delete", 46)
                done = await tab.run("typed", name, text)
            if done not in ("ok", "chosen"):
                raise Problem(done)
        elif action == "press":
            await _key(tab, text, KEYS[text])
    # The page may load something new, or have opened a tab of its own.
    await asyncio.sleep(0.8)
    return {"status": "ok", "result": await _look(port, before=pages)}


async def _key(tab, key, code):
    typed = {"Enter": "\r", "Space": " "}.get(key)
    params = dict(key=" " if key == "Space" else key, code=key, windowsVirtualKeyCode=code)
    await tab.call("Input.dispatchKeyEvent", type="keyDown" if typed else "rawKeyDown",
                   **params, **({"text": typed} if typed else {}))
    await tab.call("Input.dispatchKeyEvent", type="keyUp", **params)


async def request(msg, stop):
    import websockets

    try:
        return await _act(msg, stop)
    except Problem as why:
        return {"status": "error", "reason": str(why)}
    except TimeoutError:
        return {"status": "error", "reason": "slow"}
    except (OSError, websockets.WebSocketException, IndexError):
        return {"status": "error", "reason": "page_changed"}
