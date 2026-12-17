import json
import pathlib
import time

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import create_async_engine

from harness.config import get_settings
from harness.db.models import Order
from harness.door.relay import RelayClient, RelayWorker, parse_item, redact
from harness.live.runtime import make_door
from tests.fakes.fake_relay import FakeRelay

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _samples_in_tmp(tmp_path, monkeypatch):
    monkeypatch.setattr("harness.door.relay.SAMPLES_DIR", tmp_path)  # tests must not write real samples


def order_args(oid):
    return {"order_id": oid, "run_id": "r1", "kind": "new_product", "client_name": "Halden Trail",
            "request_text": "refund desk", "virtual_now": "2026-12-13T18:00:00-05:00",
            "world": {"mcp_url": "https://w/mcp", "factory_token": "F", "app_token": "A"}}


async def setup():
    relay = FakeRelay()
    door, sessions, engine = await make_door(get_settings())
    client = RelayClient("https://relay.test/api/mcp/relay", relay.key, transport=relay.transport())
    await client.start()
    return relay, RelayWorker(client, door, sessions, wait_s=0), engine


async def run_all(worker):
    while await worker.poll_once():
        pass
    await worker.drain()


async def test_initializes_and_empty_poll_is_fine():
    relay, worker, engine = await setup()
    assert relay.initialized
    assert await worker.poll_once() is False
    await engine.dispose()


async def test_health_item_is_answered_with_describe():
    relay, worker, engine = await setup()
    relay.push(message_id=f"m-{time.time_ns()}", kind="health")
    await run_all(worker)
    out = relay.replies[0]["output"]
    assert out["contract_version"] == "1" and relay.acked
    await engine.dispose()


async def test_call_submit_order_then_reoffer_does_not_act_twice():
    relay, worker, engine = await setup()
    oid, mid = f"ord-{time.time_ns()}", f"m-{time.time_ns()}"
    item = dict(message_id=mid, kind="call", tool="submit_order", input=order_args(oid))
    relay.push(**item)
    await run_all(worker)
    relay.push(**{**item, "input": {**order_args(oid), "request_text": "CHANGED"}})  # re-offered, same message_id
    await run_all(worker)
    assert len(relay.replies) == 2 and relay.replies[0]["output"] == relay.replies[1]["output"]
    assert relay.replies[0]["output"]["accepted"] is True
    eng = create_async_engine(get_settings().database_url)
    async with eng.connect() as c:
        n = (await c.execute(select(func.count()).select_from(Order).where(Order.order_id == oid))).scalar()
        text = (await c.execute(select(Order.request_text).where(Order.order_id == oid))).scalar()
    await eng.dispose(); await engine.dispose()
    assert n == 1 and text == "refund desk"


async def test_unknown_tool_and_bad_input_are_error_replies_not_crashes():
    relay, worker, engine = await setup()
    n = time.time_ns()
    relay.push(message_id=f"a-{n}", kind="call", tool="nope", input={})
    relay.push(message_id=f"b-{n}", kind="call", tool="submit_order", input={"order_id": "x"})
    relay.push(message_id=f"c-{n}", kind="call", tool="describe", input={})
    await run_all(worker)
    by_id = {r["message_id"]: r for r in relay.replies}  # items run concurrently: order is not guaranteed
    assert by_id[f"a-{n}"]["error"]["code"] == "unknown_tool"
    assert by_id[f"b-{n}"]["error"]["code"] == "invalid_input"
    assert "output" in by_id[f"c-{n}"]  # the loop survived
    await engine.dispose()


async def test_deliver_over_relay_is_idempotent():
    relay, worker, engine = await setup()
    rid = f"r-{time.time_ns()}"
    for i in range(2):
        relay.push(message_id=f"d{i}-{time.time_ns()}", kind="call", tool="deliver",
                   input={"product_id": "p", "request_id": rid, "kind": "ticket.created", "payload": {"n": i}})
    await run_all(worker)
    assert relay.replies[0]["output"] == relay.replies[1]["output"]
    await engine.dispose()


async def test_wrong_relay_key_raises():
    from harness.door.relay import RelayError
    relay = FakeRelay()
    client = RelayClient("https://relay.test/x", "wrong", transport=relay.transport())
    with pytest.raises(RelayError):
        await client.start()


def test_parse_item_variants_and_redaction():
    assert parse_item({"message_id": "1", "kind": "call", "tool": "t", "input": {"a": 1}}) == ("1", "call", "t", {"a": 1})
    assert parse_item({"id": "2", "type": "call", "payload": {"name": "t", "arguments": {"b": 2}}}) == ("2", "call", "t", {"b": 2})
    assert redact({"world": {"factory_token": "x", "mcp_url": "u"}}) == {"world": {"factory_token": "<redacted>", "mcp_url": "u"}}


async def test_real_health_item_from_sim_hours_is_answered():
    item = json.loads(pathlib.Path("tests/fixtures/relay_health_item.json").read_text())
    item["message_id"] = f"real-{time.time_ns()}"
    relay, worker, engine = await setup()
    relay.push(**item)
    await run_all(worker)
    assert relay.replies[0]["output"]["contract_version"] == "1"
    await engine.dispose()


async def test_pollers_run_concurrently_and_all_items_are_answered():
    import asyncio
    relay, worker, engine = await setup()
    n = time.time_ns()
    for i in range(6):
        relay.push(message_id=f"p{i}-{n}", kind="call", tool="deliver",
                   input={"product_id": "p", "request_id": f"rq{i}-{n}", "kind": "k"})
    relay.push(message_id=f"h-{n}", kind="health", tool="describe", args={})
    stop = asyncio.Event()
    task = asyncio.create_task(worker.run_forever(stop, pollers=4))
    for _ in range(100):
        if len(relay.replies) == 7:
            break
        await asyncio.sleep(0.05)
    stop.set()
    await task
    assert len(relay.replies) == 7 and len(relay.acked) == 7
    await engine.dispose()
