"""Local protocol fixture. This is not a mirror of the real upstream service."""

import sys

from mcp.server.fastmcp import FastMCP

from radar_backend.upstream import FixtureMCP

server = FastMCP("radar-test", host="127.0.0.1", port=int(sys.argv[1]), json_response=True)
fixture = FixtureMCP()


@server.tool()
async def ontology_describe(query: str = "") -> dict:
    return await fixture.call("ontology_describe", {"query": query})


@server.tool()
async def facts_fetch(query: str = "") -> dict:
    return await fixture.call("facts_fetch", {"query": query})


@server.tool()
async def evidence_inspect(evidence_version_id: str = "") -> dict:
    return await fixture.call("evidence_inspect", {"evidence_version_id": evidence_version_id})


@server.tool()
async def action_execute(action: str) -> dict:
    raise AssertionError("Read-only client must never call action_execute")


if __name__ == "__main__":
    server.run(transport="streamable-http")
