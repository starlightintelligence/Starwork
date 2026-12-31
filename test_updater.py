"""Updates: only the file that the site names is ever run, and never while someone works."""

import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import client
import config
import dashboard
import updater

FILE = b"MZ installer" * 1000
GOOD = {"version": "99.0.0", "sha256": hashlib.sha256(FILE).hexdigest(), "size": len(FILE)}


class Updates(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for change in (
            mock.patch.object(updater, "FOLDER", Path(folder.name) / "updates"),
            mock.patch.object(updater.sys, "frozen", True, create=True),
        ):
            change.start()
            self.addCleanup(change.stop)

    def answer(self, body):
        return mock.patch.object(updater.urllib.request, "urlopen", side_effect=lambda *a, **k: io.BytesIO(body))

    def test_only_a_newer_well_formed_release_counts(self):
        with self.answer(json.dumps(GOOD).encode()):
            self.assertEqual(updater.check(), GOOD)
        for version in (updater.APP_VERSION, "1.9.9"):
            with self.answer(json.dumps({**GOOD, "version": version}).encode()):
                self.assertIsNone(updater.check())
        for bad in ({"version": "99.0.0/../x"}, {"sha256": "x"}, {"size": 0}, {"size": "9"}, {"size": 10**12}):
            with self.answer(json.dumps({**GOOD, **bad}).encode()), self.assertRaises(ValueError):
                updater.check()

    def test_a_different_file_is_never_kept_or_run(self):
        with mock.patch.object(updater.subprocess, "Popen") as run:
            for body in (FILE[:-1] + b"!", FILE + b"more", FILE[:50]):
                with self.answer(body), self.assertRaises(ValueError):
                    updater.download(GOOD)
                self.assertFalse(updater.path(GOOD).exists())
                self.assertFalse(updater.install(GOOD))
            with self.answer(FILE):
                updater.download(GOOD)
            self.assertTrue(updater.install(GOOD, restart=False, background=True))
            self.assertEqual(run.call_args[0][0][1:], ["/S", "/norestart", "/background"])
            run.reset_mock()
            updater.path(GOOD).write_bytes(FILE[:-1] + b"!")  # Changed after the download.
            self.assertFalse(updater.install(GOOD))
            run.assert_not_called()


class Timing(unittest.TestCase):
    def setUp(self):
        dashboard.application()
        self.w = w = dashboard.Window(dict(config.DEFAULT_CONFIG, device="x"), True)
        self.addCleanup(w.deleteLater)
        w.tray = mock.Mock()
        w.handle("update", GOOD)
        w.last_work = time.monotonic() - 9999
        c = w.client = client.BridgeClient(dict(w.cfg))
        c.connected = True

    def test_it_waits_while_anything_is_going_on(self):
        w, c = self.w, self.w.client
        self.assertTrue(w.may_update())
        for target, name, value in (
            (w, "last_work", time.monotonic()), (w, "steps", [{}]), (w, "recording", True), (c, "paused", True),
            (c, "sharing", True), (c, "tasks", {"a": 1}), (c, "_pending_approval_futures", {"a": 1}), (w, "tray", None),
        ):
            with mock.patch.object(target, name, value):
                self.assertFalse(w.may_update(), name)
        for key, value in (("device", ""), ("auto_update", False), ("update_tried", GOOD["version"])):
            with mock.patch.dict(w.cfg, {key: value}):
                self.assertFalse(w.may_update(), key)
        w.show()
        self.assertFalse(w.may_update())
        w.hide()
        self.assertTrue(w.may_update())

    def test_quitting_installs_without_coming_back_and_only_once(self):
        w = self.w
        w.client = None
        with mock.patch.object(updater, "install", return_value=True) as run, mock.patch.object(dashboard.QApplication, "quit"):
            w.quit()
            run.assert_called_once_with(GOOD, False, True)
            w.updating = False
            w.quit()
            run.assert_called_once()
        self.assertNotIn("start_hidden", w.cfg)

    def test_a_failed_start_says_so_and_keeps_the_app(self):
        w = self.w
        with mock.patch.object(updater, "install", return_value=False), mock.patch.object(w, "quit") as leave:
            w.update_now()
            leave.assert_not_called()
        self.assertIn("couldn't start", w.version_text.text())
        self.assertNotIn("start_hidden", w.cfg)


if __name__ == "__main__":
    unittest.main()
