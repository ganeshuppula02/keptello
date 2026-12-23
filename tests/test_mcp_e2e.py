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
        env={**os.environ, "MEMLAYER_DB": str(tmp_path / "m.db"), "MEMLAYER_APP": "test-client", "MEMLAYER_EMBEDDER": "none", "MEMLAYER_TOOLS": "all"},
    )

    async def run():
        async with Client(params) as c:
            names = {t.name for t in (await c.list_tools()).tools}
            assert {"remember", "recall", "forget", "explain", "correct", "memory_inbox", "review", "memory_profile", "memory_cleanup", "memory_sync"} <= names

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
            refused = await c.call_tool("forget", {"query": "pnpm", "confirm": True})
            assert refused.is_error and "Preview first" in refused.content[0].text
            ids = [e["episode_id"] for e in prev["episodes"]] + [f["fact_id"] for f in prev["facts"]]
            done = _data(await c.call_tool("forget", {"ids": ids, "confirm": True}))
            assert done["deleted_facts"] == 1

            audit = _data(await c.call_tool("memory_audit", {}))
            assert audit["stats"]["episodes"] == 0

    anyio.run(run)


def test_two_devices_sync_through_servers(tmp_path):
    from memlayer import sync

    share = tmp_path / "share"
    sync.SyncFolder(share, "pw for test", create=True)

    def params(name):
        return StdioServerParameters(
            command=sys.executable,
            args=["-m", "memlayer.server"],
            env={**os.environ, "MEMLAYER_DB": str(tmp_path / f"{name}.db"), "MEMLAYER_APP": name,
                 "MEMLAYER_EMBEDDER": "none", "MEMLAYER_TOOLS": "all", "MEMLAYER_SYNC_DIR": str(share),
                 "MEMLAYER_SYNC_PASSPHRASE": "pw for test", "MEMLAYER_SYNC_SECONDS": "0"},
        )

    async def run():
        async with Client(params("laptop")) as a:
            await a.call_tool("remember", {
                "content": "I always deploy with fly.io",
                "facts": [{"subject": "user", "predicate": "deploys with", "value": "fly.io"}],
            })
            pushed = _data(await a.call_tool("memory_sync", {}))
            assert pushed["pushed"]["written"]
        async with Client(params("desktop")) as b:
            got = _data(await b.call_tool("recall", {"query": "how does the user deploy"}))
            assert got["facts"][0]["text"] == "user deploys with fly.io"
            assert got["facts"][0]["source"]["app"] == "laptop"
            st = _data(await b.call_tool("memory_sync", {}))
            assert len(st["status"]["devices"]) == 2

    anyio.run(run)
