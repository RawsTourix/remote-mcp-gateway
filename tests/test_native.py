import asyncio
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from gateway.manager import Manager
from native.files import Workspace
from native.jobs import Jobs
from native.server import Searches

SCRIPT = Path(__file__).resolve().parents[1] / "native/server.py"
NAMES = (
    "list_files list_directories create_directory file_info read_text create_text edit_text search_start search_next "
    "search_stop status job_start job_input job_output job_stop"
).split()


class Scope(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.w = Workspace(self.root, True)
        self.addCleanup(self.w.close)

    def test_names_and_links(self):
        for name in (
            "../note.txt",
            "/note.txt",
            "a\\b.md",
            "x:y.txt",
            "NUL.txt",
            "com1.csv",
            "secret.py",
            "dot.txt.",
            ".secret.txt",
            "nul\x00.txt",
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.w.create(name, "text")
        self.w.create("note.txt", "test")
        os.link(self.root / "note.txt", self.root / "copy.txt")
        with self.assertRaises(ValueError):
            self.w.read("copy.txt")
        self.assertEqual(self.w.names(), [])

    @unittest.skipUnless(os.name == "posix", "Windows symlinks require privileges")
    def test_swap_and_special(self):
        (self.root / "note.txt").write_text("before")
        (self.root / "target.txt").write_text("after")
        original = os.open

        def replace(name, *args, **kw):
            (self.root / "note.txt").unlink()
            (self.root / "note.txt").symlink_to("target.txt")
            return original(name, *args, **kw)

        with patch("os.open", side_effect=replace), self.assertRaises(OSError):
            self.w.read("note.txt")
        os.mkfifo(self.root / "pipe.txt")
        self.assertEqual(self.w.names(), ["target.txt"])
        (self.root / "alias").symlink_to(self.root)
        with self.assertRaises(ValueError):
            Workspace(self.root / "alias")

    def test_edit(self):
        data = self.w.create("a.md", "αββ")
        with self.assertRaises(FileExistsError):
            self.w.create("a.md", "overwrite")
        for old, digest in (
            ("β", data["sha256"]),
            ("", data["sha256"]),
            ("α", "wrong"),
        ):
            with self.assertRaises(ValueError):
                self.w.edit("a.md", digest, old, "oops")
        self.w.edit("a.md", data["sha256"], "α", "one")
        self.assertEqual(self.w.read("a.md")["text"], "oneββ")
        with self.assertRaises(ValueError):
            self.w.create("big.md", "x" * 65537)

    def test_search(self):
        for n in range(9):
            self.w.create(f"a{n}.csv", "header\n123")
        searches = Searches(self.w)
        key = searches.start("123")["search"]
        self.assertEqual(len(searches.page(key)["matches"]), 8)
        self.assertEqual(
            searches.page(key),
            {
                "done": True,
                "matches": [{"name": "a8.csv", "first_line": 2}],
                "skipped": 0,
            },
        )
        with self.assertRaises(KeyError):
            searches.page(key)
        handles = [searches.start("x")["search"] for _ in range(4)]
        with self.assertRaises(ValueError):
            searches.start("extra")
        searches.stop(handles[1])
        with patch("native.server.time.monotonic", return_value=float("inf")):
            searches.expire()
        self.assertEqual(searches.active, {})


class Integration(unittest.IsolatedAsyncioTestCase):
    async def launch(self, *flags):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        config = dict(
            command=sys.executable,
            args=["-I", str(SCRIPT), "--root", directory.name, *flags],
            tools=dict.fromkeys(NAMES, "allow"),
        )
        self.m = await self.enterAsyncContext(Manager({"n": config}, None))
        listing = await self.m.dispatch("tools/list", {})
        return {t["name"][3:] for t in listing["tools"]}

    async def call(self, tool, **args):
        r = await self.m.dispatch(
            "tools/call", {"name": "n__" + tool, "arguments": args}
        )
        self.assertFalse(r.get("isError"), tool)
        return r["structuredContent"]

    async def test_defaults(self):
        self.assertEqual(
            await self.launch(),
            {
                "list_files",
                "list_directories",
                "read_text",
                "file_info",
                "status",
                "search_start",
                "search_next",
                "search_stop",
            },
        )
        self.assertEqual((await self.call("list_files"))["files"], [])

    async def test_stdio(self):
        self.assertEqual(await self.launch("--write", "--jobs"), set(NAMES))
        await self.call("create_directory", name="notes")
        self.assertEqual((await self.call("list_directories"))["directories"], ["notes"])
        created = await self.call("create_text", name="demo.txt", text="hello")
        await self.call(
            "edit_text",
            name="demo.txt",
            expected_sha256=created["sha256"],
            old="hello",
            new="test",
        )
        self.assertEqual(
            (await self.call("read_text", name="demo.txt"))["text"], "test"
        )
        self.assertEqual((await self.call("file_info", name="demo.txt"))["bytes"], 4)
        search = {"search": (await self.call("search_start", literal="test"))["search"]}
        self.assertTrue((await self.call("search_next", **search))["matches"])
        await self.call("search_stop", search=(await self.call("search_start", literal="x"))["search"])
        job = await self.call("job_start", profile="sha256")
        self.assertEqual(job["state"], "running")
        self.assertNotIn("exit_code", job)
        job = {"job": job["job"]}
        self.assertEqual((await self.call("status"))["jobs"], 1)
        await self.call("job_input", **job, data="a")
        await self.call("job_input", **job, data="b", eof=True)
        async with asyncio.timeout(5):
            while not (output := await self.call("job_output", **job))["finished"]:
                await asyncio.sleep(0.05)
        self.assertEqual(
            output["lines"], [hashlib.sha256(x).hexdigest() for x in [b"a", b"ab"]]
        )
        self.assertEqual(output["state"], "succeeded")
        self.assertEqual(output["exit_code"], 0)
        await self.call("job_stop", **job)
        handle = (await self.call("job_start", profile="json"))["job"]
        self.assertEqual((await self.call("job_stop", job=handle))["state"], "cancelled")
        for tool, args in (
            ("create_directory", {"name":"../out"}),
            ("create_directory", {"name":"notes"}),
            ("job_start", {"profile": "shell"}),
            ("job_input", {"job": "1", "data": "x"}),
            ("job_stop", job),
            ("job_output", {"job": search["search"]}),
            ("read_text", {"name": "../secret.txt"}),
        ):
            result = await self.m.dispatch(
                "tools/call", {"name": "n__" + tool, "arguments": args}
            )
            self.assertTrue(result["isError"])

    async def test_job_lifetime(self):
        pool = Jobs()
        self.addAsyncCleanup(pool.expire, True)
        first, second = [(await pool.start("json"))["job"] for _ in range(2)]
        with self.assertRaises(ValueError):
            await pool.start("json")
        with self.assertRaises(KeyError):
            Jobs().get(first)
        with self.assertRaises(ValueError):
            await pool.get(first).send("x" * 4097, False)
        await pool.get(first).send("{}", True)
        await asyncio.wait_for(pool.get(first).reader, 5)
        self.assertEqual(pool.get(first).output(0)["lines"], ["accepted"])
        live = pool.get(second)
        live.deadline = 0
        await pool.expire()
        self.assertIsNotNone(live.process.returncode)
        self.assertNotIn(second, pool.jobs)
        self.assertEqual(pool.output(second, 0)["state"], "timed_out")
