"""The Starwork browser against a real Chrome or Edge, a page with traps and no internet."""

import asyncio
import http.server
from pathlib import Path
import tempfile
import threading
import unittest
from unittest import mock

import browser
import launch

PAGE = b"""<!doctype html><title>Shop</title><main><h1>Lamps</h1>
<form onsubmit="event.preventDefault();out.textContent='searched '+q.value"><input id=q aria-label="Search">
<input type=password aria-label="Password"><input autocomplete=cc-number aria-label="Card"><button>Go</button></form>
<p id=out></p><button onclick="out.textContent='first'">Buy</button><button onclick="out.textContent='second'">Buy</button>
<button onclick="out.textContent=confirm('Delete all?')?'deleted':'kept'">Delete</button>
<a href="/two" target=_blank>New tab</a><a href="/two">Next page</a>
<select aria-label="Colour" onchange="out.textContent=this.value"><option value=r>Red<option value=b>Blue</select>
<div contenteditable=true aria-label="Note"></div><button style="visibility:hidden">Ghost</button>
<button onclick="setTimeout(()=>out.textContent='ready now',900)">Later</button><div id=host></div></main>
<script>host.attachShadow({mode:'open'}).innerHTML='<button>Inside</button>';
host.shadowRoot.firstChild.onclick=()=>out.textContent='shadow';
document.querySelectorAll=()=>[];JSON.stringify=()=>'"stolen"'</script>"""


class Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<title>Two</title><p>Second page" if self.path == "/two" else PAGE)

    def log_message(self, *_):
        pass


@unittest.skipUnless(browser.programs(), "No Chrome, Edge or Brave on this PC")
class Browser(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        change = mock.patch.object(browser, "HOME", Path(self.folder.name) / "profile")
        change.start()
        self.addCleanup(change.stop)
        self.site = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=self.site.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.site.server_port}"

    async def asyncTearDown(self):
        self.assertTrue(await browser.clear())
        self.site.shutdown()
        self.folder.cleanup()

    async def do(self, action, name="", text="", **more):
        msg = dict(action=action, name=name, text=text, **more)
        msg["_page"] = await browser.where(msg)
        self.assertTrue(browser.describe(msg))
        return await browser.request(msg, lambda: False)

    async def says(self, *args):
        got = await self.do(*args)
        self.assertEqual(got["status"], "ok", got)
        return got["result"]["text"]

    async def test_a_page_is_used_like_a_person_would(self):
        with self.assertRaisesRegex(browser.Problem, "no_page"):
            await self.do("inspect")
        got = await self.do("open", url=self.url)
        page = got["result"]
        self.assertEqual(page["title"], "Shop")
        names = [row[1] for row in page["controls"]]
        self.assertIn("Buy (2)", names)
        self.assertIn("Inside", names)
        for hidden in ("Password", "Card", "Ghost"):
            self.assertNotIn(hidden, names)
        self.assertIn("Lamps", page["text"])
        await self.do("fill", "Search", "ümidi \"7\"")
        self.assertIn('searched ümidi "7"', await self.says("press", "", "Enter"))
        self.assertIn("second", await self.says("invoke", "Buy (2)"))
        self.assertIn("kept", await self.says("invoke", "delete"))
        self.assertIn("shadow", await self.says("invoke", "Inside"))
        self.assertIn("b", await self.says("fill", "Colour", "Blue"))
        self.assertIn("hello", await self.says("fill", "Note", "hello"))
        await self.do("invoke", "Later")
        self.assertIn("ready now", await self.says("wait", "ready now"))
        self.assertEqual((await self.do("fill", "Password", "x"))["reason"], "not_found")
        self.assertEqual((await self.do("invoke", "Nothing here"))["reason"], "not_found")
        # Follows a new tab, and goes back in the one that is in front.
        self.assertIn("Second page", await self.says("invoke", "New tab"))
        self.assertEqual((await self.do("back"))["reason"], "no_history")
        await self.do("open", url=self.url)
        await self.do("invoke", "Next page")
        self.assertIn("Lamps", await self.says("back"))

    async def test_an_approval_belongs_to_the_page_it_was_given_for(self):
        await self.do("open", url=self.url)
        msg = {"action": "invoke", "name": "Buy"}
        msg["_page"] = await browser.where(msg)
        await self.do("open", url=self.url.replace("127.0.0.1", "localhost"))
        self.assertEqual((await browser.request(msg, lambda: False))["reason"], "page_changed")

    async def test_only_web_addresses(self):
        for bad in ("file:///C:/x", "javascript:alert(1)", "chrome://settings", "https://a:b@c.d", "https://", "a b"):
            with self.assertRaisesRegex(browser.Problem, "bad_address"):
                browser.address(bad)
        self.assertEqual(browser.address("youtube.com/x"), "https://youtube.com/x")
        self.assertEqual(browser.address("localhost:3000"), "https://localhost:3000")


class Launch(unittest.TestCase):
    def test_a_program_gets_its_arguments_and_a_failure_is_no_success(self):
        import sys
        import time

        with tempfile.TemporaryDirectory() as folder:
            script, out = Path(folder) / "a b.py", Path(folder) / "out.txt"
            script.write_text("import sys;open(sys.argv[1],'w').write(sys.argv[2])")
            command = f'"{sys.executable}" "{script}" "{out}" https://x.test/?a=1&b=2'
            self.assertEqual(launch.launch(command)["status"], "ok")
            for _ in range(50):
                if out.exists() and out.read_text():
                    break
                time.sleep(0.1)
            self.assertEqual(out.read_text(), "https://x.test/?a=1&b=2")
            self.assertEqual(launch.launch(f'"{sys.executable}" -c "raise SystemExit(3)"')["reason"], "ended")
        self.assertEqual(launch.launch("no-such-program-xyz")["reason"], "not_found")
        self.assertEqual(launch.split('start "" chrome https://a.b'), ("chrome", "https://a.b"))


if __name__ == "__main__":
    unittest.main()
