"""End to end: launch the real server over stdio, as Claude Code or Cursor would, and call its tools."""

import json
import os
import sys

import anyio
from mcp import Client
from mcp.client.stdio import StdioServerParameters


def _data(result):
    if result.structured_content is not None:
        sc = result.structured_content
        return sc.get("result", sc) if isinstance(sc, dict) else sc
    return json.loads(result.content[0].text)


def test_stdio_round_trip(tmp_path):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "memlayer.server"],
        env={**os.environ, "MEMLAYER_DB": str(tmp_path / "m.db"), "MEMLAYER_APP": "test-client", "MEMLAYER_EMBEDDER": "none"},
    )

    async def run():
        async with Client(params) as c:
            names = {t.name for t in (await c.list_tools()).tools}
            assert {"remember", "recall", "forget", "explain", "correct", "memory_inbox", "review", "memory_profile", "memory_cleanup"} <= names

            r = _data(await c.call_tool("remember", {
                "content": "For project acme we use pnpm, not npm",
                "scope": "acme",
                "facts": [{"subject": "project acme", "predicate": "package manager", "value": "pnpm"}],
            }))
            assert r["facts"][0]["status"] == "active"

            got = _data(await c.call_tool("recall", {"query": "acme package manager"}))
            assert got["facts"][0]["text"] == "project acme package manager pnpm"
            assert got["facts"][0]["source"]["app"] == "test-client"

            # The first recall triggered the automatic daily cleanup, which built the summary.
            prof = _data(await c.call_tool("memory_profile", {"scope": "acme"}))
            assert "package manager: pnpm" in prof["text"]
            rep = _data(await c.call_tool("memory_cleanup", {"dry_run": True}))
            assert rep["dry_run"] and rep["last_run"]

            prev = _data(await c.call_tool("forget", {"query": "pnpm"}))
            assert prev["dry_run"]
            done = _data(await c.call_tool("forget", {"query": "pnpm", "confirm": True}))
            assert done["deleted_facts"] == 1

            audit = _data(await c.call_tool("memory_audit", {}))
            assert audit["stats"]["episodes"] == 0

    anyio.run(run)
