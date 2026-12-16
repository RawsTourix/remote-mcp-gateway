"""Synthetic proportions only. No production journal or workstation data."""
import asyncio
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from gateway import events
from gateway.manager import Manager

SECRET = "canary-" + "x"*36
PRIVATE = "private-argument"


class Terminal(StringIO):
    def isatty(self):
        return True


class Logging(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.out = self.enterContext(redirect_stdout(Terminal()))
        self.err = self.enterContext(redirect_stderr(Terminal()))

    async def test_workload(self):
        names = (["start_process"]*124 + ["read_process_output"]*58 + ["write_file"]*14
                 + ["read_file"]*10 + ["list_directory"]*5)
        manager = Manager({"lab":dict(command=sys.executable, tools=dict.fromkeys(names,"allow"))}, None)
        sink = events.Events(self.home, [SECRET], debug=True)
        async def call(index, name):
            async def result():
                await asyncio.sleep(.01 if index == 0 else 0)
                return dict(content=[dict(text=PRIVATE + SECRET + " traceback")],
                            structuredContent={"state":"succeeded"}, isError=index == 2)
            return await events.dispatch(manager, "tools/call",
                                         dict(name="lab__"+name, arguments={"secret":SECRET}), result)
        with sink.active():
            await asyncio.gather(*(call(i,n) for i,n in enumerate(names)))
            with self.assertRaises(ValueError):
                await call(1, SECRET)
            for n in range(59):
                sink.emit("offline", code=1006)
                sink.emit("backoff", attempt=n+1, delay_ms=1500)
            for _ in range(91):
                sink.emit("status_failed", private=PRIVATE)
            sink.emit("recovered", outage_ms=9000)
        raw = (self.home / "events.jsonl").read_text()
        for text in [raw, self.out.getvalue(), json.dumps(events.summary(self.home))]:
            self.assertNotIn(SECRET, text)
            self.assertNotIn(PRIVATE, text)
        rows = [json.loads(line) for line in raw.splitlines()]
        starts = [r["call"] for r in rows if r["event"]=="started"]
        ends = [r for r in rows if r["event"] in ("returned","tool_error","denied")]
        self.assertEqual(len(set(starts)), 212)
        self.assertCountEqual(starts, [r["call"] for r in ends])
        self.assertNotEqual(starts[0], ends[0]["call"])
        self.assertEqual(sum(r["event"]=="tool_error" for r in rows), 1)
        self.assertTrue(all(r.get("state","unknown")=="unknown" for r in ends))
        self.assertLess(sum(r["event"]=="status_failed" for r in rows), 15)
        self.assertTrue(all("duration_ms" in r and "tool" in r for r in ends))

    def test_private_inspection(self):
        with patch("sys.stdin", StringIO()), self.assertRaises(PermissionError):
            events.Events(self.home, [], full=True)
        with patch("sys.stdin", Terminal("INSPECT\n")):
            sink = events.Events(self.home, [SECRET], full=True)
        with sink.active():
            sink.inspect("1", "arguments", [PRIVATE, SECRET, "\x1b\n", "a "*5000])
        text = self.err.getvalue()
        self.assertIn("[truncated]", text)
        self.assertIn(PRIVATE, text)
        self.assertNotIn(SECRET, text)
        self.assertNotIn("\x1b", text)
        self.assertNotIn(PRIVATE, (self.home/"events.jsonl").read_text())

    def test_rotation_and_failure(self):
        sink = events.Events(self.home, [SECRET])
        sink.file.maxBytes = 512
        with sink.active():
            sink.inspect("1", "result", PRIVATE)
            for i in range(90):
                sink.emit("allowed", count=i, tool=SECRET)
            with patch.object(sink.file, "shouldRollover", side_effect=OSError(PRIVATE)):
                sink.emit("offline")
        self.assertEqual(len(list(self.home.glob("events.jsonl*"))), 5)
        self.assertNotIn(SECRET, self.out.getvalue())
        self.assertNotIn(PRIVATE, self.err.getvalue())
        self.assertIn("unavailable", self.err.getvalue())
        for path in self.home.glob("events.jsonl*"):
            self.assertLessEqual(path.stat().st_size, 512)
            self.assertNotIn(SECRET, path.read_text())
