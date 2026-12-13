import asyncio
import json
import os
import socket
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx

from gateway.manager import Manager, _reject_redirect

FIXTURE = str(Path(__file__).with_name("upstream_fixture.py").resolve())
STDIO = {"command": sys.executable, "args": [FIXTURE]}
URI = "demo://fixture/readme"


class ManagerTests(unittest.IsolatedAsyncioTestCase):
    async def start(self, config, **others):
        self.approve = AsyncMock(return_value=False)
        self.m = await self.enterAsyncContext(Manager({"demo": config, **others}, self.approve))

    async def call(self, name, **args):
        return await self.m.dispatch("tools/call", {"name": name, "arguments": args})

    def test_config(self):
        for cfg in [
            {"command": "shell"}, {"url": "https://example.org:443"},
            {"url": "http://user@127.0.0.1:9000"}, {**STDIO, "tools": {"echo": True}},
            {**STDIO, "env": {}}, {**STDIO, "url": "http://127.0.0.1:3000"},
        ]:
            with self.subTest(cfg=cfg), self.assertRaises(ValueError):
                Manager({"demo": cfg}, None)
        with self.assertRaises(ValueError):
            Manager({"a__b": STDIO}, None)

    def test_windows_examples(self):
        example = Path(__file__).resolve().parents[1] / "examples" / "windows-servers.json"
        configs = json.loads(example.read_text())
        for config in configs.values():
            self.assertEqual(set(config["tools"].values()), {"ask"})
            self.assertEqual(config["resources"], [])
        if os.name == "nt":
            Manager(configs, None)

    async def test_no_redirect(self):
        async def redirect(request):
            return httpx.Response(307, headers={"location": "/other"})

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(redirect),
            event_hooks={"response": [_reject_redirect]},
        ) as client:
            with self.assertRaises(RuntimeError):
                await client.post("http://127.0.0.1:8080/mcp")

    async def test_limits(self):
        await self.start({**STDIO, "tools": {"echo": "ask"}})
        for name in ("echo", "demo__hidden", "other__echo", "demo__ECHO", "demo__echo\x00"):
            with self.assertRaises(ValueError):
                await self.call(name)
        self.approve.assert_not_called()
        with self.assertRaises(ValueError):
            await self.call("demo__echo", text="abc")
        self.approve.assert_awaited_once_with("demo", "echo", {"text": "abc"})
        self.assertIsNone(self.m.servers["demo"].owner)
        self.approve.return_value = True
        self.assertEqual((await self.call("demo__echo", text="abc"))["structuredContent"],
                         {"text": "abc"})

    async def test_namespace_resources_and_concurrency(self):
        config = {**STDIO, "tools": {"echo": "allow"}, "resources": [URI]}
        await self.start(config, other=config)
        listing = await self.m.dispatch("tools/list", {})
        self.assertEqual([t["name"] for t in listing["tools"]], ["demo__echo", "other__echo"])
        results = await asyncio.gather(*(self.call("demo__echo", text=str(i)) for i in range(20)))
        for i, result in enumerate(results):
            self.assertEqual(result["content"][0]["text"], str(i))
            self.assertEqual(result["content"][1]["type"], "image")
        resources = (await self.m.dispatch("resources/list", {}))["resources"]
        self.assertEqual(len(set(i["uri"] for i in resources)), 2)
        uri = resources[0]["uri"]
        reply = (await self.m.dispatch("resources/read", {"uri": uri}))["contents"][0]
        self.assertEqual((reply["text"], reply["uri"]), ("readme", uri))
        for denied in (uri + "/", URI):
            with self.assertRaises(ValueError):
                await self.m.dispatch("resources/read", {"uri": denied})

    async def test_cancel_and_reconnect(self):
        await self.start({**STDIO, "tools": dict.fromkeys(
            ["wait", "was_cancelled", "disconnect", "inherited"], "allow")})
        with patch.dict(os.environ, GATEWAY_TEST_SECRET="sentinel"):
            self.assertEqual((await self.call("demo__inherited"))["content"][0]["text"], "clean")
        task = asyncio.create_task(self.call("demo__wait", seconds=15))
        await asyncio.sleep(0.2)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        async with asyncio.timeout(3):
            while (await self.call("demo__was_cancelled"))["content"][0]["text"] != "True":
                await asyncio.sleep(0.05)
        with self.assertRaises(RuntimeError):
            await self.call("demo__disconnect")
        self.assertEqual((await self.call("demo__was_cancelled"))["content"][0]["text"], "False")

    async def test_streamable_http(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        p = await asyncio.create_subprocess_exec(sys.executable, FIXTURE, str(port))

        async def cleanup():
            if p.returncode is None:
                p.terminate()
            await p.wait()

        self.addAsyncCleanup(cleanup)
        async with asyncio.timeout(15):
            while True:
                try:
                    _, writer = await asyncio.open_connection("127.0.0.1", port)
                    writer.close()
                    await writer.wait_closed()
                    break
                except OSError:
                    await asyncio.sleep(0.05)
        await self.start({"url": f"http://127.0.0.1:{port}/mcp", "tools": {"echo": "allow"}})
        self.assertEqual((await self.call("demo__echo", text="http"))["structuredContent"],
                         {"text": "http"})
