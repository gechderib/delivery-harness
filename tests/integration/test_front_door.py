import json
import time

import pytest
from fastapi.testclient import TestClient

from harness.config import get_settings
from harness.main import create_app
from harness.security import sign

pytestmark = pytest.mark.integration
SECRET = "test-secret"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("SIMHOURS_REGISTRATION_SECRET", SECRET)
    get_settings.cache_clear()
    with TestClient(create_app()) as c:
        yield c
    get_settings.cache_clear()


def rpc(client, method, params=None, id_=1, path="/mcp", secret=SECRET, t=None):
    body = json.dumps({"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}}).encode()
    t = int(time.time()) if t is None else t
    return client.post(path, content=body, headers={
        "Authorization": f"Bearer {secret}", "X-SimHours-Signature": sign(secret, body, t),
        "Content-Type": "application/json"})


def call(client, tool, args, **kw):
    r = rpc(client, "tools/call", {"name": tool, "arguments": args}, **kw)
    assert r.status_code == 200
    return r.json()["result"]


ORDER = lambda oid: {"order_id": oid, "run_id": "run-1", "kind": "new_product", "client_name": "Halden Trail",
                     "request_text": "refund desk", "virtual_now": "2026-12-13T18:00:00-05:00",
                     "world": {"mcp_url": "https://w/mcp", "factory_token": "F", "app_token": "A"}}


def test_root_and_health_are_open(client):
    assert client.get("/").status_code == 200


def test_unsigned_call_is_401(client):
    assert client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 401


def test_stale_signature_is_401(client):
    assert rpc(client, "ping", t=int(time.time()) - 3600).status_code == 401


def test_wrong_secret_is_401(client):
    assert rpc(client, "ping", secret="other").status_code == 401


def test_tools_list_has_the_four_contract_tools(client):
    names = {t["name"] for t in rpc(client, "tools/list").json()["result"]["tools"]}
    assert names == {"describe", "submit_order", "order_status", "deliver"}


def test_front_door_also_answers_at_root(client):
    assert rpc(client, "ping", path="/").status_code == 200


def test_describe(client):
    out = call(client, "describe", {})["structuredContent"]
    assert out["contract_version"] == "1" and out["harnesses"] and out["models"]


def test_submit_order_is_idempotent(client):
    oid = f"ord-{time.time_ns()}"
    a = call(client, "submit_order", ORDER(oid))["structuredContent"]
    b = call(client, "submit_order", ORDER(oid))["structuredContent"]
    assert a["accepted"] and a == b
    st = call(client, "order_status", {"order_id": oid})["structuredContent"]
    assert st["state"] == "queued"


def test_world_tokens_never_come_back(client):
    oid = f"ord-{time.time_ns()}"
    out = json.dumps(call(client, "submit_order", ORDER(oid))) + json.dumps(call(client, "order_status", {"order_id": oid}))
    assert "factory_token" not in out and '"F"' not in out


def test_change_order_needs_product_id(client):
    o = {**ORDER(f"ord-{time.time_ns()}"), "kind": "change"}
    assert call(client, "submit_order", o)["isError"] is True


def test_unknown_order_is_tool_error(client):
    assert call(client, "order_status", {"order_id": "nope"})["isError"] is True


def test_repeated_delivery_returns_first_result(client):
    args = {"product_id": "p", "request_id": f"r-{time.time_ns()}", "kind": "ticket.created",
            "payload": {"ticket_id": "T1"}}
    a = call(client, "deliver", args)["structuredContent"]
    b = call(client, "deliver", {**args, "payload": {"ticket_id": "DIFFERENT"}})["structuredContent"]
    assert a == b and a["request_id"] == args["request_id"]


def test_extra_world_fields_are_kept(client):
    import asyncio
    from sqlalchemy import select
    from harness.models import Order
    oid = f"ord-{time.time_ns()}"
    o = ORDER(oid)
    o["world"]["webhook_url"] = "https://w/hook"
    o["world"]["outbound_secret"] = "whsec_x"
    call(client, "submit_order", o)

    async def fetch():
        async with client.app.state.door.sessions() as db:
            return (await db.get(Order, oid)).world
    w = asyncio.run(fetch())
    assert w["webhook_url"] == "https://w/hook" and w["outbound_secret"] == "whsec_x"
