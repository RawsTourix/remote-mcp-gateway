"""Manual smoke test for a relay paired with only the project's echo fixture."""
import asyncio
import getpass
import logging
import re
import secrets
import sys
import warnings

import httpx
from mcp import ClientSession, types
from mcp.client.streamable_http import streamable_http_client


async def probe(url: str, token: str, *, tls=None) -> None:
    async def reject_redirect(response):
        if response.is_redirect:
            raise ValueError("unexpected redirect")

    challenge = secrets.token_hex(16)
    async with asyncio.timeout(50), httpx.AsyncClient(
        headers={"Authorization": "Bearer " + token},
        follow_redirects=False, event_hooks={"response": [reject_redirect]},
        trust_env=False, verify=tls or True,
        timeout=40,
    ) as client:
        async with streamable_http_client(url, http_client=client) as (read, write, session_id):
            async with ClientSession(read, write) as session:
                await session.initialize()
                if not session_id():
                    raise ValueError("missing session")
                catalog = await session.list_tools()
                if [tool.name for tool in catalog.tools] != ["demo__echo"] or catalog.nextCursor:
                    raise ValueError("unexpected catalog")
                request = types.CallToolRequest(params=types.CallToolRequestParams(
                    name="demo__echo", arguments={"text": challenge}
                ))
                result = await session.send_request(types.ClientRequest(request), types.CallToolResult)
                if (result.isError or result.structuredContent != {"text": challenge}
                        or not any(isinstance(c, types.TextContent) and c.text == challenge
                                   for c in result.content)
                        or not any(isinstance(c, types.ImageContent) and c.mimeType == "image/png"
                                   for c in result.content)):
                    raise ValueError("unexpected result")


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    warnings.simplefilter("error", getpass.GetPassWarning)
    if len(sys.argv) != 2 or not re.fullmatch(
        r"https://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?/v1/[a-z0-9-]{1,48}/mcp", sys.argv[1]
    ):
        sys.exit("Usage: python examples/smoke.py https://HOST/v1/DEVICE/mcp")
    try:
        token = getpass.getpass(f"Client token for {sys.argv[1]}: ")
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            raise ValueError("invalid token")
        asyncio.run(probe(sys.argv[1], token))
    except Exception:
        sys.exit("FAIL. Check endpoint, pairing, session availability and demo-only policy.")
    print("PASS. Session, echo-only catalog, text, structured data and PNG block verified.")
