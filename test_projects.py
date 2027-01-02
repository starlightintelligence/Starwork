import asyncio
import base64
import json
import tempfile
import unittest
from pathlib import Path
from project import Project
from client import BridgeClient
import permissions


class Projects(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.p = Project(self.root)
        self.file = self.root / "note.txt"
        self.file.write_bytes("önce".encode())

    def test_paths_conflict_undo(self):
        with self.assertRaises(ValueError):
            self.p.path("../private")
        change = self.p.prepare(
            dict(action="patch", path="note.txt", before="önce", content="after")
        )
        self.p.commit(change)
        self.assertEqual(self.file.read_bytes(), b"after")
        undo = self.p.prepare({"action": "undo"})
        self.file.write_bytes(b"new edit")
        with self.assertRaises(ValueError):
            self.p.commit(undo, True)
        self.assertEqual(self.file.read_bytes(), b"new edit")

    def test_rename_and_duplicates(self):
        change = self.p.prepare(
            dict(
                action="rename",
                moves=[{"source": "note.txt", "destination": "folder/other.txt"}],
            )
        )
        self.p.commit(change)
        self.assertFalse(self.file.exists())
        self.p.commit(self.p.prepare({"action": "undo"}), True)
        self.assertTrue(self.file.exists())
        (self.root / "same.txt").write_bytes(self.file.read_bytes())
        self.assertEqual(
            len(self.p.scan({"action": "duplicates"}, lambda: False)["items"]), 1
        )

    def test_index_and_delivery(self):
        self.p.index_enabled = True
        self.assertEqual(
            len(
                self.p.scan(dict(action="search", query="önce"), lambda: False)["items"]
            ),
            1,
        )
        self.file.write_bytes(b"different")
        self.assertFalse(
            self.p.scan(dict(action="search", query="önce"), lambda: False)["items"]
        )
        change = self.p.prepare(
            dict(
                action="deliver", path="demo.zip", payload=base64.b64encode(b"example")
            )
        )
        self.p.commit(change)
        self.assertEqual((self.root / "demo.zip").read_bytes(), b"example")

    def test_index_invalidation_preserves_unrelated_entries(self):
        self.p.index_enabled = True
        other = self.root / "other.txt"
        other.write_bytes(b"other")
        self.p.indexed_text(other)
        self.p.indexed_text(self.file)
        self.p.commit(self.p.prepare(dict(action="patch", path="note.txt", before="önce", content="after")))
        self.assertEqual(set(self.p.index), {other})
        self.assertEqual(self.p.index_size, 5)
        self.assertEqual(self.p.indexed_text(self.file), "after")
        self.p.commit(self.p.prepare({"action":"undo"}), True)
        self.assertEqual(set(self.p.index), {other})

    def test_clear_during_extraction_does_not_repopulate_index(self):
        from unittest.mock import patch
        self.p.index_enabled = True

        def read(path):
            self.p.invalidate()
            return "first"

        with patch("project.extract", read):
            self.assertEqual(self.p.indexed_text(self.file), "first")
        self.assertEqual((self.p.index, self.p.index_size), ({}, 0))

    def test_document_round_trip(self):
        for ext in ("docx", "xlsx", "pptx", "pdf"):
            path = "result." + ext
            for before, content in [
                ("", "Starwork"),
                ("append" if ext == "pdf" else "Starwork", "Revised"),
            ]:
                self.p.commit(
                    self.p.prepare(
                        dict(
                            action="document", path=path, before=before, content=content
                        )
                    )
                )
            self.assertIn(
                "Revised", self.p.scan(dict(action="extract", path=path), lambda: False)
            )


class Decisions(unittest.IsolatedAsyncioTestCase):
    async def test_project_permissions(self):
        with tempfile.TemporaryDirectory() as root:
            c = BridgeClient({"default_cwd": root, "server_url": "", "mode": "ask"})
            events = asyncio.Queue()

            class Socket:
                async def send(self, text):
                    events.put_nowait(json.loads(text))

            ws = Socket()

            async def ask(i, action, task="one", approve=True):
                job = asyncio.create_task(
                    c._handle_tool_request(
                        ws,
                        dict(
                            id=str(i),
                            task=task,
                            type="project",
                            action=action,
                            path=".",
                        ),
                    )
                )
                event = await asyncio.wait_for(events.get(), 3)
                if event["status"] == "pending_approval":
                    await c._handle_approval_decision(
                        dict(id=str(i), approved=approve, grant="task")
                    )
                    await asyncio.wait_for(job, 3)
                    return (await events.get())["status"], True
                await job
                return event["status"], False

            self.assertEqual(await ask(1, "inventory"), ("ok", True))
            self.assertEqual(await ask(2, "inventory"), ("ok", False))
            self.assertEqual(await ask(3, "inventory", "two", False), ("denied", True))
            c.mode = "readonly"
            self.assertEqual(await ask(4, "patch"), ("blocked", False))
            c.interrupt("pause")
            self.assertEqual(await ask(5, "inventory"), ("blocked", False))
            c.continue_work()
            self.assertFalse(c.grants)
            self.assertFalse(permissions.get_auto_allow())


if __name__ == "__main__":
    unittest.main()
