import asyncio
import os
import base64
import hashlib
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from mcp import types

from gateway.manager import Manager
from gateway.tasks import Operations, RELATED
from tests import test_e2e

SERVER = {
    "demo": dict(
        command=sys.executable,
        args=[str(Path(__file__).with_name("upstream_fixture.py"))],
        tools={
            "echo": "allow",
            "hidden": "ask",
            "wait": "allow",
            "disconnect": "allow",
        },
        background=["echo", "wait", "hidden", "disconnect"],
    )
}
OWNER = "1" * 64


class Local(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.approve = AsyncMock(return_value=False)
        self.tasks = await self.enterAsyncContext(Operations(SERVER, self.approve))
        self.manager = Manager(SERVER, self.approve)
        await self.tasks.bind(OWNER)

    async def submit(self, tool, ttl=20000, **args):
        result = await self.tasks.request(
            OWNER,
            self.manager,
            "tools/call",
            {"task": {"ttl": ttl}, "name": "demo__" + tool, "arguments": args},
        )
        return result["result"]["task"]["taskId"]

    async def call(self, key, method="tasks/get"):
        return await self.tasks.request(OWNER, self.manager, method, {"taskId": key})

    async def test_isolation_and_expiry(self):
        key = await self.submit("wait", ttl=120, seconds=10)
        with self.assertRaises(ValueError):
            await self.tasks.request(
                "2" * 64, self.manager, "tasks/get", {"taskId": key}
            )
        with self.assertRaises(ValueError):
            await self.call(42)
        await asyncio.sleep(0.25)
        with self.assertRaises(ValueError):
            await self.call(key)
        key = await self.submit("wait", seconds=20)
        await self.tasks.bind("2" * 64)
        self.assertFalse(self.tasks.records)
        self.assertFalse(self.tasks.running)

    async def test_concurrency_and_terminal_state(self):
        keys = [await self.submit("wait", seconds=20) for _ in range(4)]
        denied = self.tasks.submit(self.manager, dict(task={}, name="demo__wait"))
        self.assertEqual(denied["error"]["code"], -32000)
        self.assertEqual(len(set(keys)), 4)
        for key in keys:
            await self.call(key, "tasks/cancel")
            self.assertEqual((await self.call(key))["result"]["status"], "cancelled")
            with self.assertRaises(ValueError):
                await self.call(key, "tasks/cancel")
            self.assertEqual(
                (await self.call(key, "tasks/result"))["error"]["code"], -32800
            )

    async def test_denial_and_lost_upstream(self):
        key = await self.submit("hidden")
        self.assertEqual(
            (await self.call(key, "tasks/result"))["error"]["code"], -32602
        )
        self.approve.assert_awaited_once()
        key = await self.submit("disconnect")
        reply = await self.call(key, "tasks/result")
        self.assertEqual(reply["error"]["message"], "Outcome unknown")
        self.assertEqual((await self.call(key))["result"]["status"], "failed")

    async def test_storage_budget(self):
        with patch("gateway.tasks.MAX_TOTAL", 8):
            key = await self.submit("echo", text="sentinel")
            self.assertEqual(
                (await self.call(key, "tasks/result"))["error"]["code"], -32002
            )
            self.assertFalse(self.tasks.records[key].data)


class Network(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_e2e.System.asyncSetUp
    shutdown = test_e2e.System.shutdown
    start = test_e2e.System.start
    finish = test_e2e.System.finish
    rpc = test_e2e.System.rpc
    handshake = test_e2e.System.handshake

    async def connect(self):
        self.servers["demo"].update(
            background=["count", "large"],
            tools={"count": "allow", "large": "allow", "echo": "allow"},
        )
        await self.start()
        await self.handshake()

    @unittest.skipUnless(os.getenv("WORKERD"), "requires isolated OAuth Durable Object")
    async def test_builtin_background(self):
        from .issuer_client import authorize
        await authorize(self)
        await self.test_progress_and_rejoin()
        async with self.http.delete(self.url, headers=self.headers) as res:
            self.assertEqual(res.status, 204)
        self.headers.pop("Mcp-Session-Id")
        await authorize(self)
        await self.handshake()
        self.assertEqual((await self.rpc("tasks/list", 1))["result"]["tasks"], [])

    async def test_progress_and_rejoin(self):
        await self.connect()
        tools = (await self.rpc("tools/list", 1))["result"]["tools"]
        supported = [
            t["name"]
            for t in tools
            if t.get("execution", {}).get("taskSupport") == "optional"
        ]
        self.assertEqual(set(supported), {"demo__count", "demo__large"})
        self.assertIn(
            "error", await self.rpc("tools/call", 2, name="demo__echo", task={})
        )
        reply = await self.rpc(
            "tools/call", 3, name="demo__count", arguments={"seconds": 2}, task={}
        )
        key = types.CreateTaskResult.model_validate(reply["result"]).task.taskId
        async with asyncio.timeout(12):
            for request in range(4, 200):
                info = types.GetTaskResult.model_validate(
                    (await self.rpc("tasks/get", request, taskId=key))["result"]
                )
                if info.statusMessage == "Progress 1 of 2":
                    break
                await asyncio.sleep(0.1)
            else:
                self.fail("no progress")
        # Simulate loss of the agent link. Reinitialize without repeating the call.
        self.up.clear()
        async with self.http.ws_connect(
            self.origin + "/v1/demo/agent",
            headers={"Authorization": "Bearer " + self.agent},
        ):
            await asyncio.wait_for(self.up.wait(), 8)
        self.headers.pop("Mcp-Session-Id")
        await self.handshake()
        listing = (await self.rpc("tasks/list", 1))["result"]["tasks"]
        self.assertEqual([r["taskId"] for r in listing], [key])
        result = (await self.rpc("tasks/result", 2, taskId=key))["result"]
        self.assertEqual(result["_meta"][RELATED]["taskId"], key)
        self.assertEqual(result["content"][0]["text"], "counted")
        self.assertEqual(
            (await self.rpc("tasks/cancel", 3, taskId=key))["error"]["code"], -32602
        )

    async def test_chunked_and_cancellation(self):
        await self.connect()
        reply = await self.rpc(
            "tools/call", 1, name="demo__count", arguments={"seconds": 60}, task={}
        )
        key = reply["result"]["task"]["taskId"]
        cancel = await self.rpc("tasks/cancel", 2, taskId=key)
        self.assertEqual(cancel["result"]["status"], "cancelled")
        reply = await self.rpc(
            "tools/call", 3, name="demo__large", arguments={"size": 1250000}, task={}
        )
        key = reply["result"]["task"]["taskId"]
        manifest = (await self.rpc("tasks/result", 4, taskId=key))["error"]["data"]
        data = bytearray()
        for i in range(manifest["chunks"]):
            result = await self.rpc(
                "resources/read", 5 + i, uri=manifest["uriPrefix"] + str(i)
            )
            data.extend(
                base64.b64decode(result["result"]["contents"][0]["blob"], validate=True)
            )
        self.assertEqual(hashlib.sha256(data).hexdigest(), manifest["sha256"])
        self.assertEqual(len(json.loads(data)["content"][0]["text"]), 1250000)
        self.assertIn(
            "error",
            await self.rpc("resources/read", 55, uri=manifest["uriPrefix"] + "99"),
        )

    @unittest.skipUnless(os.getenv("LONG_TEST"), "opt-in wall-clock test")
    async def test_beyond_http_deadline(self):
        await self.connect()
        reply = await self.rpc(
            "tools/call", 1, name="demo__count", arguments={"seconds": 38}, task={}
        )
        key = reply["result"]["task"]["taskId"]
        async with self.http.delete(self.url, headers=self.headers) as res:
            self.assertEqual(res.status, 204)
        self.headers.pop("Mcp-Session-Id")
        await asyncio.sleep(40)
        await self.handshake()
        result = await self.rpc("tasks/result", 1, taskId=key)
        self.assertEqual(result["result"]["content"][0]["text"], "counted")

    async def test_official_task_client(self):
        import httpx
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client

        self.servers["demo"]["background"] = ["echo"]
        await self.start()
        async with httpx.AsyncClient(
            headers=self.headers, trust_env=False, verify=self.tls or True
        ) as http:
            async with streamable_http_client(self.url, http_client=http) as (
                read,
                write,
                _,
            ):
                async with ClientSession(read, write) as client:
                    info = await client.initialize()
                    self.assertIsNotNone(info.capabilities.tasks.requests.tools.call)
                    api = client.experimental
                    created = await api.call_tool_as_task("demo__echo", {"text": "sdk"})
                    result = await api.get_task_result(
                        created.task.taskId, types.CallToolResult
                    )
                    self.assertEqual(result.structuredContent, {"text": "sdk"})
                    self.assertEqual(result.content[1].type, "image")
                    self.assertEqual(
                        (await api.list_tasks()).tasks[0].status, "completed"
                    )
