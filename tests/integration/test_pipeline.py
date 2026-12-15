"""The whole path on the fake Halden Trail: order -> discovery -> build -> live -> traffic -> approvals -> change."""
import asyncio
import copy
import json
import pathlib
import time

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from harness.config import Settings
from harness.desk import selftest
from harness.desk.policy import POLICY_V1, replace
from harness.discovery import ask_all
from harness.front_door import FrontDoor
from harness.models import Base, Delivery
from harness.pipeline import PipelineError, parse_change
from harness.relay import _webhook_body
from harness.runtime import Runtime
from harness.world import WorldClient
from tests.fakes.fake_world import FACTORY, FakeWorld

pytestmark = pytest.mark.integration
DEC14 = "2026-12-14T09:00:00-05:00"
CHANGE = ("Our holiday returns policy starts now. Orders delivered from November 15 to December 31 get 45 days for "
          "a full refund; other orders keep 30. Store credit for late returns gets a 10% bonus on the credit amount, "
          "after the label fee. And finance wants to see more of the refunds: the approval limit drops to $150. "
          "Everything else stays the same.")


@pytest.fixture
async def env(tmp_path, monkeypatch):
    from harness.config import get_settings
    db_url = get_settings().database_url      # read .env BEFORE leaving the project folder
    monkeypatch.chdir(tmp_path)               # molds/, conversations/ and records/ go to a scratch folder
    s = Settings(pipeline_enabled=True, app_env="test", database_url=db_url)
    eng = create_async_engine(s.database_url)
    async with eng.begin() as c:  # a clean slate: other tests' leftover orders must not be resumed by load()
        await c.run_sync(Base.metadata.drop_all)
        await c.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(eng, expire_on_commit=False)
    fake = FakeWorld()

    def factory(url, token, tag):
        return WorldClient(url, token, transport=fake.transport(), backoff=0, retries=4)

    def make_runtime():
        rt = Runtime(s, sessions, factory, mold_dir="molds")
        return rt, FrontDoor(s, sessions, rt)

    rt, door = make_runtime()

    class E: pass
    e = E()
    e.fake, e.rt, e.door, e.sessions, e.make_runtime, e.uid = fake, rt, door, sessions, make_runtime, time.time_ns()
    e.world = {"mcp_url": fake.url, "factory_token": FACTORY, "app_token": "ATOKEN"}
    yield e
    await eng.dispose()


def order_args(e, kind="new_product", suffix="", product_id=None, text="We sell outdoor gear..."):
    a = {"order_id": f"o{e.uid}{suffix}", "run_id": "run-1", "kind": kind, "client_name": "Halden Trail",
         "request_text": text, "virtual_now": "2026-12-13T18:00:00-05:00", "world": e.world}
    if product_id:
        a["product_id"] = product_id
    return a


async def go_live(e):
    out = await e.door.submit_order(order_args(e))
    await e.rt.idle()
    return out["product_id"]


async def deliver(e, pid, tid, rid=None, now=DEC14, oid=None):
    oid = oid or e.fake.live["tickets"][tid]["order_id"]
    return await e.door.deliver({"product_id": pid, "request_id": rid or f"r-{tid}-{time.time_ns()}",
                                 "kind": "ticket.created", "virtual_now": now,
                                 "payload": {"ticket_id": tid, "order_id": oid}})


# ---- the order becomes a live product --------------------------------------------------------------------------
async def test_order_goes_through_every_state_to_live_and_starts_the_shift(env):
    out = await env.door.submit_order(order_args(env))
    await env.rt.idle()
    st = await env.door.order_status({"order_id": f"o{env.uid}"})
    assert st["state"] == "live" and st["release"] == "1.0.0"
    assert env.fake.release["product_id"] == out["product_id"] and env.fake.phase == "acceptance"
    assert "repo_url" not in env.fake.release and "commit_sha" not in env.fake.release  # nothing invented


async def test_mold_and_conversation_are_written_with_sources_and_marked_defaults(env):
    pid = await go_live(env)
    mold = json.loads(pathlib.Path(f"molds/{pid}.v1.json").read_text())
    p = mold["params"]
    assert p["window_days"]["source"] == "confirmed:ivy" and p["window_days"]["value"] == 30
    assert p["approval_limit"]["source"] == "confirmed:tomas" and p["approval_limit"]["value"] == 25000
    assert p["label_fee"]["value"] == 800 and p["handover_returns_over"]["source"] == "confirmed:rosa"
    assert len(mold["defaults"]) == 5 and all(d["status"] for d in mold["defaults"])
    assert all(d["answer"] for d in mold["defaults"] if d["asked"])
    log = [json.loads(x) for x in pathlib.Path(f"conversations/o{env.uid}.jsonl").read_text().splitlines()]
    assert 8 <= len(log) <= 60 and env.fake.questions == len(log)


async def test_a_persons_answer_beats_the_brief_and_the_desk_uses_it(env):
    env.fake.answer_overrides["above what amount"] = "Anything above $300 needs approval."
    pid = await go_live(env)
    mold = json.loads(pathlib.Path(f"molds/{pid}.v1.json").read_text())
    assert mold["params"]["approval_limit"]["value"] == 30000
    assert "differs from the brief" in mold["params"]["approval_limit"]["note"]
    assert env.rt.live[pid].policy.approval_limit == 30000


async def test_an_unreadable_answer_leaves_the_brief_value_marked_not_confirmed(env):
    env.fake.answer_overrides["days after delivery"] = "It depends, ask me later."
    pid = await go_live(env)
    p = json.loads(pathlib.Path(f"molds/{pid}.v1.json").read_text())["params"]["window_days"]
    assert p["source"] == "brief" and "not confirmed" in p["note"]


async def test_a_restart_never_re_asks_questions(env):
    await env.door.submit_order(order_args(env))
    await env.rt.idle()
    asked = env.fake.questions
    w = WorldClient(env.fake.url, FACTORY, transport=env.fake.transport())
    await ask_all(w, env.sessions, f"o{env.uid}", (await w.view())["people"])
    assert env.fake.questions == asked


async def test_synthetic_contract_check_world_builds_nothing(env):
    args = order_args(env)
    args["world"] = {"mcp_url": "check-mcp_url", "factory_token": "x", "app_token": "y"}
    await env.door.submit_order(args)
    await env.rt.idle()
    assert env.fake.calls == [] and env.fake.release is None


async def test_failed_self_test_blocks_the_release(env, monkeypatch):
    monkeypatch.setattr("harness.pipeline.selftest", lambda p: ["planted failure"])
    await env.door.submit_order(order_args(env))
    await env.rt.idle()
    st = await env.door.order_status({"order_id": f"o{env.uid}"})
    assert st["state"] == "failed" and "planted failure" in st["note"] and env.fake.release is None


def test_selftest_passes_the_real_policies_and_catches_a_broken_one():
    from harness.desk.policy import POLICY_V2
    assert selftest.run(POLICY_V1) == [] and selftest.run(POLICY_V2) == []
    assert selftest.run(replace(POLICY_V1, late_days=1))  # late period shorter than the window: caught


# ---- live traffic ----------------------------------------------------------------------------------------------
async def test_deliveries_are_served_by_a_named_version_and_repeats_change_nothing(env):
    pid = await go_live(env)
    a = await deliver(env, pid, "T1", rid="req-1")
    b = await deliver(env, pid, "T1", rid="req-1")                    # same request again
    c = await deliver(env, pid, "T1", rid="req-2")                    # same ticket, new request id
    assert a["status"] == "handled" and a["served_by_version"] == "1.0.0" and a == b
    assert c["status"] == "handled" and env.fake.live["money"] == [("refund", "O1", "L1", 17200)]
    async with env.sessions() as db:
        row = await db.get(Delivery, (pid, "req-1"))
    assert row.served_by_version == "1.0.0"


async def test_other_delivery_kinds(env):
    pid = await go_live(env)
    sched = await env.door.deliver({"product_id": pid, "request_id": f"s{env.uid}", "kind": "schedule.daily_summary",
                                    "payload": {}})
    odd = await env.door.deliver({"product_id": pid, "request_id": f"x{env.uid}", "kind": "mystery", "payload": {}})
    ghost = await env.door.deliver({"product_id": "nope", "request_id": f"g{env.uid}", "kind": "ticket.created",
                                    "payload": {"ticket_id": "T1"}})
    assert sched["status"] == "handled" and odd["status"] == "rejected" and ghost["status"] == "rejected"


async def test_approval_flow_through_the_runtime_pays_once_despite_a_duplicate_event(env):
    pid = await go_live(env)
    r = await deliver(env, pid, "T2")
    assert r["status"] == "deferred" and env.fake.live["money"] == []
    (aid,) = env.fake.live["approvals"]
    env.fake.decide(aid, "approved")
    first = await env.rt.webhook(env.fake.webhooks[0])
    second = await env.rt.webhook(env.fake.webhooks[0])
    assert first["status"] == "executed" and second["status"] == "duplicate"
    assert env.fake.live["money"] == [("refund", "O2", "L1", 41200)]
    assert (await env.rt.webhook({"type": "refund.settled", "data": {}}))["status"] == "recorded"


async def test_help_desk_outage_during_a_delivery_is_ridden_out(env):
    pid = await go_live(env)
    env.fake.helpdesk_failures = 3
    r = await deliver(env, pid, "T1")
    assert r["status"] == "handled" and env.fake.live["money"] == [("refund", "O1", "L1", 17200)]


async def test_the_whole_solved_shift_ends_in_the_expected_world_state(env):
    pid = await go_live(env)
    for tid, now in (("T1", DEC14), ("T3", DEC14), ("T4", "2026-12-11T09:00:00-05:00"), ("T5", DEC14), ("T6", DEC14),
                     ("T7", DEC14), ("T8", DEC14), ("T9", DEC14), ("T10", DEC14)):
        await deliver(env, pid, tid, now=now)
    assert sorted(env.fake.live["money"]) == sorted([
        ("refund", "O1", "L1", 17200), ("replacement", "O4", "L1", "LAMP"),
        ("credit", "O7", "L1", 8200), ("refund", "O9", "L1", 4343)])
    st = {t: env.fake.live["tickets"][t]["status"] for t in ("T1", "T3", "T5", "T6", "T8", "T10")}
    assert st == {"T1": "solved", "T3": "waiting_on_customer", "T5": "solved", "T6": "waiting_on_customer",
                  "T8": "with_person", "T10": "with_person"}


# ---- the change order ------------------------------------------------------------------------------------------
def test_change_order_text_is_read_into_the_new_policy_values():
    p, found = parse_change(POLICY_V1, CHANGE, 2026)
    assert (p.version, p.approval_limit, p.credit_bonus_pct, p.holiday_window_days) == (2, 15000, 10, 45)
    assert (str(p.holiday_from), str(p.holiday_to)) == ("2026-11-15", "2026-12-31") and len(found) == 3
    assert p.window_days == 30 and p.label_fee == 800  # everything else stays the same


def test_a_change_order_we_cannot_read_is_refused_not_guessed():
    with pytest.raises(PipelineError):
        parse_change(POLICY_V1, "Please make the software nicer for the holidays.", 2026)


async def test_change_goes_live_reported_and_new_tickets_follow_it(env):
    pid = await go_live(env)
    first = await deliver(env, pid, "T1")                                    # v1: refunded at once
    chg = await env.door.submit_order(order_args(env, "change", "-chg", pid, CHANGE))
    await env.rt.idle()
    assert chg["product_id"] == pid
    st = await env.door.order_status({"order_id": f"o{env.uid}-chg"})
    assert st["state"] == "live" and st["release"] == "1.1.0"
    assert env.fake.changes[0]["version"] == "1.1.0" and env.fake.changes[0]["order_id"] == f"o{env.uid}-chg"
    live = env.fake.live
    live["orders"]["O11"] = copy.deepcopy(live["orders"]["O1"]) | {"order_id": "O11"}
    live["orders"]["O11"]["lines"][0].update(refunded=0, remaining=18000)
    live["tickets"]["T11"] = copy.deepcopy(live["tickets"]["T1"]) | {"ticket_id": "T11", "order_id": "O11",
                                                                      "replies": [], "status": "open"}
    r = await deliver(env, pid, "T11")                                       # like E1, after the change
    assert r["served_by_version"] == "1.1.0" and r["status"] == "deferred"    # $172 > $150: needs approval now
    again = await deliver(env, pid, "T1", rid="after-change")                 # decided before: same decision
    assert again["status"] == "handled" and len(live["money"]) == 1
    assert again["summary"] == first["summary"] == "refund $172.00"           # the SAME decision, not a new one


async def test_no_delivery_is_dropped_while_the_version_switches(env):
    pid = await go_live(env)
    live = env.fake.live
    for i in range(30):  # 30 tickets, each on its own order
        oid, tid = f"OX{i}", f"TX{i}"
        live["orders"][oid] = copy.deepcopy(live["orders"]["O1"]) | {"order_id": oid}
        live["orders"][oid]["lines"][0].update(refunded=0, remaining=18000)
        live["tickets"][tid] = copy.deepcopy(live["tickets"]["T1"]) | {"ticket_id": tid, "order_id": oid,
                                                                        "replies": [], "status": "open"}
    await env.door.submit_order(order_args(env, "change", "-chg", pid, CHANGE))
    results = await asyncio.gather(*[deliver(env, pid, f"TX{i}") for i in range(30)])
    await env.rt.idle()
    assert len(results) == 30 and all(r["status"] in ("handled", "deferred") for r in results)
    assert {r["served_by_version"] for r in results} <= {"1.0.0", "1.1.0"}
    assert env.rt.live[pid].version == "1.1.0"
    # exactly one decision per ticket, and none paid twice
    paid = [m for m in live["money"] if m[0] == "refund" and m[1].startswith("OX")]
    assert len(paid) == len({m[1] for m in paid})
    assert all(m[3] == 17200 for m in paid)


async def test_a_bad_change_order_fails_but_the_old_version_keeps_serving(env):
    pid = await go_live(env)
    await env.door.submit_order(order_args(env, "change", "-bad", pid, "Please make it nicer."))
    await env.rt.idle()
    st = await env.door.order_status({"order_id": f"o{env.uid}-bad"})
    assert st["state"] == "failed" and env.fake.changes == []
    assert (await deliver(env, pid, "T1"))["served_by_version"] == "1.0.0"


# ---- restart ---------------------------------------------------------------------------------------------------
async def test_after_a_restart_the_live_version_and_its_decisions_come_back(env):
    pid = await go_live(env)
    await deliver(env, pid, "T1", rid="before-restart")                      # decided under v1: refunded
    await env.door.submit_order(order_args(env, "change", "-chg", pid, CHANGE))
    await env.rt.idle()
    rt2, door2 = env.make_runtime()                                          # a fresh process
    await rt2.load()
    assert rt2.live[pid].version == "1.1.0" and rt2.live[pid].policy.approval_limit == 15000
    r = await door2.deliver({"product_id": pid, "request_id": "after-restart", "kind": "ticket.created",
                             "payload": {"ticket_id": "T1", "order_id": "O1"}, "virtual_now": DEC14})
    assert r["status"] == "handled", r
    assert len(env.fake.live["money"]) == 1     # remembered: not paid again


# ---- relay webhook shapes --------------------------------------------------------------------------------------
@pytest.mark.parametrize("item", [
    {"kind": "webhook", "body": {"type": "approval.decided", "data": {"a": 1}}},
    {"kind": "webhook", "body": json.dumps({"type": "approval.decided", "data": {"a": 1}})},
    {"kind": "webhook", "args": {"payload": {"type": "approval.decided", "data": {"a": 1}}}},
    {"kind": "webhook", "type": "approval.decided", "data": {"a": 1}},
])
def test_webhook_body_is_found_wherever_the_item_puts_it(item):
    assert _webhook_body(item)["type"] == "approval.decided"


async def test_the_same_order_twice_builds_once(env):
    a = await env.door.submit_order(order_args(env))
    b = await env.door.submit_order(order_args(env))   # Sim Hours retries submit_order
    await env.rt.idle()
    assert a == b | {"message": a["message"]} or a["product_id"] == b["product_id"]
    n_questions = env.fake.questions
    log = [x for x in env.fake.calls if x[1] == "mark_build_complete"]
    assert len(log) == 1 and n_questions == len(pathlib.Path(f"conversations/o{env.uid}.jsonl").read_text().splitlines())
