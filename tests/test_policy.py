import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock

from gateway.manager import Manager
from gateway.policy import authorize, validate_rule


class Policy(unittest.IsolatedAsyncioTestCase):
    def test_argument_contracts(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d).resolve()
            (folder / "file.txt").write_text("data")
            target = str(folder / "file.txt")
            rule = dict(
                action="ask",
                arguments={
                    "paths": {"pathsUnder": str(folder)},
                    "depth": {"integer": [0, 1]},
                    "url": {"values": [False]},
                    "query": {"maxBytes": 4},
                },
            )
            validate_rule(rule)
            args = dict(paths=[target], depth=0, url=False, query="αβ")
            self.assertEqual(authorize(rule, args), "ask")
            for change in [
                dict(paths=[]),
                dict(paths=[target, str(folder.parent)]),
                dict(paths=[target + ":data"]),
                dict(paths=[str(folder / "..")]),
                dict(depth=True),
                dict(depth=2),
                dict(url=0),
                dict(url=True),
                dict(query="αβγ"),
                dict(query="\0"),
                dict(tool={"name": "unlisted"}),
            ]:
                with self.assertRaises(ValueError):
                    authorize(rule, args | change)
            os.link(target, folder / "other.txt")
            with self.assertRaises(ValueError):
                authorize(rule, args)
            if os.name == "posix":
                (folder / "link").symlink_to(folder)
                with self.assertRaises(ValueError):
                    authorize(rule, args | dict(paths=[str(folder / "link")]))

    async def test_denied_before_approval_or_spawn(self):
        approve = AsyncMock(return_value=True)
        cfg = {
            "x": {
                "command": sys.executable,
                "tools": {
                    "read": {"action": "ask", "arguments": {"query": {"maxBytes": 3}}}
                },
            }
        }
        async with Manager(cfg, approve) as manager:
            for obj in ({"query": "long"}, {"query": "x", "nested": {}}, {}):
                with self.assertRaises(ValueError):
                    await manager.dispatch(
                        "tools/call", {"name": "x__read", "arguments": obj}
                    )
            with self.assertRaises(ValueError):
                manager.check_call(
                    dict(name="x__read", arguments={"query": "ok"}), background=True
                )
            approve.assert_not_awaited()
            self.assertIsNone(manager.servers["x"].owner)

    async def test_executable_digest(self):
        cfg = {
            "x": {
                "command": sys.executable,
                "sha256": "0" * 64,
                "tools": {"echo": "allow"},
            }
        }
        async with Manager(cfg, None) as manager:
            with self.assertRaises(RuntimeError):
                await manager.dispatch("tools/call", {"name": "x__echo"})
