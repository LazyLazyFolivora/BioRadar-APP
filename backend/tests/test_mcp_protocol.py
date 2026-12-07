import asyncio
import socket
import subprocess
import sys
from pathlib import Path

import httpx

from radar_backend.upstream import connect_mcp


async def test_real_streamable_http_sdk_discovers_calls_and_excludes_writes(h):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    process = subprocess.Popen(
        [sys.executable, str(Path(__file__).with_name("mcp_server.py")), str(port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        async with httpx.AsyncClient(trust_env=False) as client:
            for _ in range(60):
                try:
                    await client.get(f"http://127.0.0.1:{port}/mcp", timeout=0.2)
                    break
                except httpx.HTTPError:
                    await asyncio.sleep(0.1)
            else:
                raise AssertionError("MCP fixture did not start")
        settings = h.settings.model_copy(
            update={"mcp_mode": "http", "mcp_url": f"http://127.0.0.1:{port}/mcp"}
        )
        async with connect_mcp(settings) as mcp:
            tools = await mcp.list_tools()
            names = {t["function"]["name"] for t in tools}
            assert "facts_fetch" in names and "action_execute" not in names
            result = await mcp.call("facts_fetch", {"query": "演示项目"})
            assert result["cards"][0]["card_id"] == "demo-company-001"
    finally:
        process.terminate()
        process.wait(timeout=10)
