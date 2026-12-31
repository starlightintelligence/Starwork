"""Desktop actions do what they say, or say that they did not."""

import asyncio
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import automation
import executor


def words(*lines):
    """OCR output: each line is a list of words, 10 pixels a letter."""
    data = {k: [] for k in ("text", "left", "top", "width", "height", "block_num", "par_num", "line_num")}
    for number, line in enumerate(lines):
        left = 0
        for word in line:
            for key, value in dict(text=word, left=left, top=number * 20, width=len(word) * 10, height=10,
                                   block_num=1, par_num=1, line_num=number).items():
                data[key].append(value)
            left += len(word) * 10 + 10
    return data


class Actions(unittest.TestCase):
    def test_command_output_keeps_every_letter(self):
        got = asyncio.run(executor.execute_exec("Write-Output 'Ümidi ığşçö 世界'; cmd /c echo naïve"))
        self.assertEqual(got["stdout"].split("\r\n")[:1], ["Ümidi ığşçö 世界"])
        self.assertEqual(got["exit_code"], 0)
        got = asyncio.run(executor.execute_exec("Start-Sleep 9", timeout=0.5))
        self.assertTrue(got["timed_out"])

    def test_text_is_found_as_written_and_never_by_a_stray_letter(self):
        data = words(["This", "is", "a", "note"], ["Open", "Save", "As…"], ["Settings"])
        self.assertEqual(automation._find_words(data, "save as")[:4], (50, 20, 80, 10))
        self.assertEqual(automation._find_words(data, "sett")[1], 40)
        self.assertIsNone(automation._find_words(data, "delete a file"))
        self.assertIsNone(automation._find_words(data, " "))

    def test_scroll_direction_and_distance(self):
        with mock.patch.object(automation.pyautogui, "scroll") as scroll:
            self.assertEqual(asyncio.run(automation.execute_scroll(5))["status"], "ok")
            scroll.assert_called_once_with(-600)

    def test_an_unknown_key_is_an_error(self):
        with mock.patch.object(automation.pyautogui, "hotkey") as hotkey, mock.patch.object(automation.pyautogui, "keyDown") as down:
            self.assertEqual(asyncio.run(automation.execute_hotkey(["Control", "Page_Down"]))["status"], "ok")
            hotkey.assert_called_once_with("ctrl", "pagedown")
            self.assertEqual(asyncio.run(automation.execute_key("blub"))["status"], "error")
            down.assert_not_called()

    def test_files_keep_their_line_ends_and_a_missing_one_is_named(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.txt"
            asyncio.run(executor.execute_write(str(path), "ü\r\nb\n"))
            self.assertEqual(path.read_bytes(), "ü\r\nb\n".encode())
            self.assertEqual(asyncio.run(executor.execute_read(str(path) + "x"))["reason"], "missing")
            self.assertEqual(asyncio.run(executor.execute_list(str(path) + "x"))["reason"], "missing")

    def test_a_notification_that_failed_is_not_sent(self):
        with mock.patch.object(executor.subprocess, "run", return_value=mock.Mock(returncode=1)):
            self.assertEqual(asyncio.run(executor.execute_notify("a", "b"))["status"], "error")

    @unittest.skipUnless(sys.platform == "win32", "Windows")
    def test_a_window_that_is_gone_is_not_in_front(self):
        import windows

        self.assertIsNone(windows.owner(0))
        self.assertFalse(windows.bring_up(0x7FFFFFF0))


if __name__ == "__main__":
    unittest.main()
