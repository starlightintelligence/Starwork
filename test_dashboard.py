"""The desktop window without a server: pairing input, states, activity and workflows."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import client
import config
import dashboard
import permissions


class Dashboard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = dashboard.application()

    def setUp(self):
        self.w = dashboard.Window(dict(config.DEFAULT_CONFIG), True)
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(permissions.set_app_allowlist, [])

    def connected(self, mode="ask"):
        c = client.BridgeClient(dict(self.w.cfg))
        c.connected, c.mode = True, mode
        self.w.client = c
        self.w.show_state()
        return c

    def test_pairing_accepts_a_pasted_code_and_explains_a_wrong_one(self):
        w = self.w
        with mock.patch.object(dashboard, "BridgeClient") as made, mock.patch.object(
            dashboard.asyncio, "run_coroutine_threadsafe"
        ):
            made.return_value.connected = False
            w.code.setText("hello")
            w.connect_pc()
            made.assert_not_called()
            self.assertIn("16 letters", w.connect_error.text())
            w.code.setText("  254F8909-6e8add22 ")
            w.connect_pc()
            self.assertEqual(made.call_args[0][0]["pairing_code"], "254f89096e8add22")
            self.assertEqual(w.connect_error.text(), "")

    def test_refused_code_and_lost_network_read_differently(self):
        self.w.handle("trouble", (True, True))
        self.assertIn("expired", self.w.connect_error.text())
        self.w.handle("trouble", (False, False))
        self.assertIn("Trying again", self.w.connect_error.text())

    def test_each_request_ends_with_its_real_outcome(self):
        w = self.w
        for key, kind in (("a", "exec"), ("b", "os_click"), ("c", "read"), ("d", "list")):
            w.handle("started", (key, kind, ""))
        rows = dict(w.rows)
        w.handle("result", ({"id": "a", "type": "exec"}, "failed"))
        w.handle("finished", ("a", ""))
        w.handle("finished", ("b", ""))
        w.handle("finished", ("c", "aborted"))
        self.assertEqual(
            [rows[k].state.text() for k in "abcd"],
            ["Failed", "Not run", "Stopped", "Working…"],
        )

    def test_activity_keeps_the_newest_200(self):
        for number in range(230):
            self.w.add_row(str(number))
        self.assertLessEqual(self.w.activity.count(), 203)
        self.assertEqual(self.w.activity.itemAt(0).widget().layout().itemAt(1).widget().text(), "229")

    def test_state_follows_the_connection(self):
        w = self.w
        self.assertEqual(w.home.currentIndex(), 0)
        c = self.connected()
        self.assertEqual(w.home.currentIndex(), 1)
        c.paused = True
        w.show_state()
        self.assertEqual((w.live_title.text(), w.pause_button.text()), ("Paused", "Resume"))
        c._pending_approval_futures["x"] = None
        w.handle("started", ("x", "write", "a.txt"))
        w.handle("approval", ("x", "write"))
        w.show_state()
        self.assertFalse(w.notice.isHidden())
        self.assertEqual(w.rows["x"].state.text(), "Waiting for you")
        c._pending_approval_futures.clear()
        w.show_state()
        self.assertEqual(w.rows["x"].state.text(), "Working…")
        c.connected = False
        w.show_state()
        self.assertEqual(w.home.currentIndex(), 0)

    def test_settings_reach_a_running_connection(self):
        c = self.connected()
        c.sharing = True
        self.w.automation.setChecked(False)
        self.assertFalse(c.config["automation_enabled"] or c.sharing)
        self.w.apps.setPlainText("Notes\n\n Excel ")
        self.w.save_apps()
        self.assertEqual(permissions.get_app_allowlist(), ["Notes", "Excel"])
        c.project.index["p"], c.project.index_size = 1, 9
        self.w.set_index(False)
        self.assertEqual((c.project.index, c.project.index_size), ({}, 0))

    def test_workflows_only_hold_supported_steps(self):
        good = [{"type": "os_focus_window", "title": "Notes"}]
        self.assertEqual(dashboard.checked_steps(json.dumps(good)), good)
        for bad in ("[]", "{}", "[1]", "nope", '[{"type":"exec"}]', '[{"type":"project","action":"deliver"}]'):
            with self.assertRaises(ValueError):
                dashboard.checked_steps(bad)
        self.w.recording = True
        self.w.record_result({"id": "1", "task": "t", "type": "os_click", "x": 1, "y": 2}, "ok")
        self.w.record_result({"id": "2", "type": "os_type", "text": "secret"}, "ok")
        self.assertEqual(self.w.steps, [{"type": "os_click", "x": 1, "y": 2}])

    def test_the_list_never_shows_typed_text(self):
        self.assertEqual(client.brief({"type": "os_type", "text": "secret"}), "")
        self.assertEqual(client.brief({"type": "exec", "command": "npm\n test"}), "npm test")

    def test_a_second_start_reaches_the_open_window(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(
            config, "CONFIG_DIR", Path(folder)
        ):
            one = dashboard.OneWindow()
            one.name = f"Starwork-test-{os.getpid()}"
            self.assertFalse(one.hand_over("show"))
            one.listen()
            got = []
            one.asked.connect(got.append)
            script = (
                "import sys, pathlib, config; config.CONFIG_DIR = pathlib.Path(sys.argv[1])\n"
                "import dashboard; app = dashboard.application(); one = dashboard.OneWindow()\n"
                "one.name = sys.argv[2]; sys.exit(0 if one.hand_over(sys.argv[3]) else 1)"
            )
            for text, expected in (
                ("show", ""),
                ("254f89096e8add22", "254f89096e8add22"),
                ("--mode auto", ""),
            ):
                other = subprocess.Popen(
                    [sys.executable, "-c", script, folder, one.name, text],
                    cwd=Path(__file__).parent,
                )
                until = time.monotonic() + 15
                while time.monotonic() < until and other.poll() is None:
                    self.app.processEvents()
                    time.sleep(0.005)
                self.app.processEvents()
                self.assertEqual((other.poll(), got.pop()), (0, expected))
            one.lock.unlock()


if __name__ == "__main__":
    unittest.main()
