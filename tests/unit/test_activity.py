"""A product's handled work is reported to its own backend: queued, held until the backend exists, never in the way."""
import json

import httpx

from harness.config import Settings
from harness.factory.deploy import save_console
from harness.live.activity import ActivityLog


def row(n):
    return dict(request_id=f"r{n}", kind="ticket.created", subject=f"ticket:T{n}", status="handled",
                summary="refund", version="1.0.0", virtual_now="", seconds=0.1)


async def test_rows_are_held_until_the_backend_exists_then_sent_with_the_token(tmp_path):
    s, got = Settings(_env_file=None, workdir=str(tmp_path)), []

    def handler(req: httpx.Request) -> httpx.Response:
        got.append((str(req.url), req.headers["authorization"], json.loads(req.content)))
        return httpx.Response(200, json={"stored": 1})
    log = ActivityLog(s, httpx.MockTransport(handler))
    log.add("p1", **row(1))
    log.add("p1", **row(2))
    await log.drain()
    assert got == [] and len(log._held["p1"]) == 2                   # no backend yet: nothing lost, nothing raised
    save_console(s, "p1", "https://p1-api.example", "tok")
    log.ready("p1")
    await log.drain()
    log.add("p1", **row(3))
    await log.drain()
    assert got[0][:2] == ("https://p1-api.example/api/activity", "Bearer tok")
    assert [r["request_id"] for _, _, rows in got for r in rows] == ["r1", "r2", "r3"] and log.written == 3


async def test_a_dead_backend_costs_rows_and_nothing_else(tmp_path):
    s = Settings(_env_file=None, workdir=str(tmp_path))
    save_console(s, "p1", "https://p1-api.example", "tok")
    log = ActivityLog(s, httpx.MockTransport(lambda req: httpx.Response(503)))
    log.add("p1", **row(1))                                           # returns at once
    await log.drain()
    assert log.written == 0
