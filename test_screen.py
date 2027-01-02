"""Frame capture must not outlive either side's permission."""
import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import desktop


class Screen(unittest.IsolatedAsyncioTestCase):
    async def test_recheck_after_slow_capture(self):
        for field, value in (("sharing", False), ("paused", True), ("watch_until", 0),
                             ("share_until", 0), ("view_generation", 2), ("share_until", float("inf"))):
            with self.subTest(field=field):
                c = SimpleNamespace(mode="ask", machine_name="", project=None, activity="",
                                    sharing=True, paused=False, share_until=10**12,
                                    watch_until=10**12, view_generation=1)
                ws = AsyncMock()

                def capture():
                    setattr(c, field, value)
                    return "old"

                with patch.object(desktop, "frame") as grab, patch.object(
                    asyncio, "sleep", side_effect=asyncio.CancelledError
                ):
                    grab.side_effect = lambda: capture() if grab.call_count == 1 else "new"
                    with self.assertRaises(asyncio.CancelledError):
                        await desktop.status(c, ws)
                self.assertFalse(any(json.loads(call.args[0]).get("image") == "old"
                                     for call in ws.send.await_args_list))
