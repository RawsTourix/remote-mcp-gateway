"""Synthetic local MCP server. Run without arguments for stdio, or pass a port."""
import asyncio
import os
import sys

from mcp import types
from mcp.server.fastmcp import FastMCP

app = FastMCP("Fixture", port=int(sys.argv[1]) if len(sys.argv) > 1 else 8000,
              json_response=True, log_level="ERROR")


@app.tool()
def echo(text: str) -> types.CallToolResult:
    return types.CallToolResult(
        content=[
            types.TextContent(type="text", text=text),
            types.ImageContent(type="image", mimeType="image/png", data=(
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
                "/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
            )),
        ],
        structuredContent={"text": text},
    )


cancelled = False


@app.tool()
def was_cancelled() -> str:
    return str(cancelled)


@app.tool()
async def wait(seconds: float) -> str:
    global cancelled
    try:
        await asyncio.sleep(seconds)
    except asyncio.CancelledError:
        cancelled = True
        raise
    return "done"


@app.tool()
def hidden() -> str:
    return "hidden"


@app.tool()
def disconnect() -> None:
    os._exit(0)


@app.tool()
def inherited() -> str:
    return "leak" if "GATEWAY_TEST_SECRET" in os.environ else "clean"


@app.resource("demo://fixture/readme")
def readme() -> str:
    return "readme"


if __name__ == "__main__":
    app.run(transport="streamable-http" if len(sys.argv) > 1 else "stdio")
