"""Things the real Sim Hours world may do that the brief and the contract guide describe differently, or not at
all. Each test is one such difference and what the harness does about it."""
import json
import pathlib
from datetime import date

import pytest

from harness.halden.executor import approval_decision, normalize_order
from harness.halden.policy import POLICY_V1
from harness.halden.discovery import QUESTIONS, _extract
from harness.halden.pipeline import parse_change
from harness.world.client import WorldError
from tests.integration.helpers import CHANGE, DEC14, deliver, go_live, order_args

pytestmark = pytest.mark.integration
TENT = [("refund", "O2", "L1", 41200)]


async def _waiting_tent(env):
    pid = await go_live(env)
    assert (await deliver(env, pid, "T2"))["status"] == "deferred"
    (aid,) = env.fake.live["approvals"]
    return pid, aid


# ---- approvals ---------------------------------------------------------------------------------------------------
async def test_an_approval_decision_sent_as_a_delivery_is_acted_on_once(env):
    """The brief sends approval.decided through `deliver`; the guide sends it as a webhook. Both must work."""
    pid, aid = await _waiting_tent(env)
    env.fake.decide(aid, "approved")
    ev = env.fake.webhooks[0]["data"]
    args = {"product_id": pid, "kind": "approval.decided", "virtual_now": DEC14, "payload": {**ev, "event_id": "e1"}}
    first = await env.door.deliver({**args, "request_id": "ap-1"})
    again = await env.door.deliver({**args, "request_id": "ap-2"})          # the same event a second time
    assert first["status"] == "handled" and "executed" in first["summary"] and "duplicate" in again["summary"]
    assert env.fake.live["money"] == TENT


async def test_a_lost_approval_event_is_found_by_asking_the_team_chat(env):
    pid, aid = await _waiting_tent(env)
    assert await env.rt.check_approvals() == {"T2": "pending"} and env.fake.live["money"] == []
    env.fake.decide(aid, "approved")                                         # ...and the event never reaches us
    assert await env.rt.check_approvals() == {"T2": "executed"}
    assert env.fake.live["money"] == TENT and env.fake.live["tickets"]["T2"]["status"] == "solved"
    assert (await env.rt.webhook(env.fake.webhooks[0]))["status"] == "duplicate"   # the late event changes nothing
    assert env.fake.live["money"] == TENT


async def test_an_approval_event_during_a_help_desk_outage_is_finished_later(env):
    pid, aid = await _waiting_tent(env)
    env.fake.decide(aid, "approved")
    env.fake.helpdesk_failures = 50
    assert (await env.rt.webhook(env.fake.webhooks[0]))["status"] == "retrying"
    env.fake.helpdesk_failures = 0
    assert await env.rt.check_approvals() == {"T2": "executed"}
    assert env.fake.live["money"] == TENT and len(env.fake.live["tickets"]["T2"]["replies"]) == 1


async def test_an_event_that_is_not_a_decision_pays_nothing(env):
    pid, aid = await _waiting_tent(env)
    r = await env.rt.webhook({"type": "approval.decided", "data": {"approval_id": aid, "decision": "maybe"}})
    assert r["status"] == "ignored" and env.fake.live["money"] == []


def test_approval_status_is_read_from_the_shapes_it_may_come_in():
    assert approval_decision({"status": "approved"}) == "approved"
    assert approval_decision({"approval": {"decision": "rejected"}}) == "rejected"
    assert approval_decision({"status": "pending"}) is None


# ---- tickets -----------------------------------------------------------------------------------------------------
async def test_a_merged_ticket_gets_no_second_decision(env):
    pid = await go_live(env)
    env.fake.live["tickets"]["T1"]["merged_into"] = "T99"
    r = await deliver(env, pid, "T1")
    assert r["status"] == "handled" and "merged" in r["summary"]
    assert env.fake.live["money"] == [] and env.fake.live["tickets"]["T1"]["replies"] == []


async def test_both_versions_of_a_product_share_one_lock_per_ticket(env):
    pid = await go_live(env)
    old = env.rt.live[pid]
    await env.door.submit_order(order_args(env, "change", "-chg", pid, CHANGE))
    await env.rt.idle()
    new = env.rt.live[pid]
    assert new is not old and new.desk._locks is old.desk._locks


async def test_each_delivery_is_written_to_the_deliveries_record_once(env):
    pid = await go_live(env)
    await deliver(env, pid, "T1", rid="one")
    await deliver(env, pid, "T1", rid="one")
    rows = [json.loads(l) for l in pathlib.Path(f"deliveries/{pid}.jsonl").read_text().splitlines()]
    assert len(rows) == 1 and rows[0]["request_id"] == "one" and rows[0]["served_by_version"] == "1.0.0"
    assert rows[0]["ticket_id"] == "T1" and rows[0]["status"] == "handled"


# ---- shapes ------------------------------------------------------------------------------------------------------
def test_an_order_in_a_slightly_different_shape_is_still_read():
    o = normalize_order({"order": {"id": "O1", "customer": "c1", "delivered_on": "2026-12-01T00:00:00-05:00",
                                   "lines": [{"id": "L1", "name": "Cook kit", "paid": 12000, "refunded": 2000,
                                              "parts": [{"name": "Pot", "list_price": 8000},
                                                        {"name": "Pan", "list_price": 6000}]}]}})
    ln = o["lines"][0]
    assert o["order_id"] == "O1" and o["delivered_on"] == "2026-12-01" and o["gift"] is False
    assert ln["line_id"] == "L1" and ln["remaining"] == 10000 and ln["kit_parts"][1] == {
        "sku": "Pan", "name": "Pan", "list_price": 6000}


async def test_an_order_we_cannot_read_moves_no_money(env):
    pid = await go_live(env)
    env.fake.live["orders"]["O1"]["lines"] = []
    r = await deliver(env, pid, "T1")
    assert r["status"] == "deferred" and env.fake.live["money"] == []


def test_errors_are_retried_unless_the_world_refused():
    assert WorldError("x", code="upstream_503").retryable and WorldError("x", code="brownout").retryable
    assert WorldError("x", code="rate_limited").retryable and WorldError("HTTP 502", status=502).retryable
    for code in ("exceeds_remaining", "out_of_stock", "ticket_merged", "not_found", "phase_closed",
                 "tool_not_allowed", "channel_unknown", "invalid_status", "question_limit"):
        assert not WorldError("x", code=code).retryable, code
    assert WorldError("payments_replacement: out_of_stock LAMP").is_a("out_of_stock")   # no code, only text
    assert not WorldError("x", code="upstream_503").is_a("out_of_stock")


# ---- discovery and the order -------------------------------------------------------------------------------------
def test_a_number_is_taken_from_an_answer_only_when_it_is_clear():
    fee = next(q for q in QUESTIONS if q.key == "label_fee")
    assert _extract(fee, "The original shipping, say $6.95, comes back on our errors; else an $8 label fee.", 800) \
        == (800, "same")
    assert _extract(fee, "It is $9 now.", 800) == (900, "differs")
    assert _extract(fee, "Either $6.95 or $12, depending.", 800) == (None, "ambiguous")
    assert _extract(fee, "Ask finance.", 800) == (None, "no number")


async def test_people_are_asked_one_question_per_rule_and_their_own_suggestions(env):
    await go_live(env)
    rows = [json.loads(l) for l in next(pathlib.Path("conversations").glob("*.jsonl")).read_text().splitlines()]
    keys = {r["key"] for r in rows}
    assert {"defects", "final_sale", "gifts", "kits", "identification", "cap", "errors"} <= keys
    assert any(k.startswith("s_") for k in keys) and len(rows) <= 55 and all(r["question"] for r in rows)


async def test_a_person_who_cannot_be_asked_does_not_stop_the_build(env, monkeypatch):
    from tests.fakes.fake_world import _Refusal
    real = env.fake.t_ask

    def no_sam(svc, a):
        if a["persona_id"] == "sam":
            raise _Refusal("persona_unknown", "sam")
        return real(svc, a)
    monkeypatch.setattr(env.fake, "t_ask", no_sam)
    pid = await go_live(env)
    rows = next(pathlib.Path("conversations").glob("*.jsonl")).read_text()
    assert pid in env.rt.live and env.fake.release is not None and '"sam"' not in rows and '"ivy"' in rows


async def test_a_failing_practice_check_does_not_stop_the_build(env, monkeypatch):
    from tests.fakes.fake_world import _Refusal

    def boom(svc, a):
        raise _Refusal("invalid_instance", "no practice instance")
    monkeypatch.setattr(env.fake, "t_reset", boom)
    pid = await go_live(env)
    assert pid in env.rt.live and env.fake.phase == "acceptance"


def test_the_change_order_is_read_in_other_wordings():
    p, found = parse_change(POLICY_V1, "Holiday policy: orders delivered Nov 15 - Dec 31 get 45 days for a refund. "
                                       "Late-return credit gets 10% extra. The approval threshold is now $150.", 2026)
    assert (p.holiday_window_days, p.holiday_from, p.holiday_to) == (45, date(2026, 11, 15), date(2026, 12, 31))
    assert p.credit_bonus_pct == 10 and p.approval_limit == 15000 and len(found) == 3


# ---- the same order id in a second run (seen on the real contract check: check-order-1 twice) ---------------------
async def test_the_same_order_id_in_a_new_run_is_a_new_order_with_its_own_product(env):
    first = await go_live(env)
    assert (await deliver(env, first, "T1"))["summary"] == "refund $172.00"
    asked = env.fake.questions

    env.fake.__init__()                                        # a fresh world, as a new run gives
    again = {**order_args(env), "run_id": "run-2"}
    out = await env.door.submit_order(again)
    await env.rt.idle()
    second = out["product_id"]
    assert second != first and second in env.rt.live and env.fake.release["product_id"] == second
    assert env.fake.questions > 0 and asked > 0                # this run's people were asked again
    r = await deliver(env, second, "T1")                       # same ticket id, new run: decided afresh, paid once
    assert r["status"] == "handled" and env.fake.live["money"] == [("refund", "O1", "L1", 17200)]
    assert (await env.door.submit_order(again))["product_id"] == second    # a repeat inside the run is still one order
    await env.rt.idle()
    assert env.fake.live["money"] == [("refund", "O1", "L1", 17200)]


async def test_a_restart_after_a_second_run_starts_cleanly_and_serves_only_that_run(env):
    """Seen for real: the first run's product lost its order when the order id was reused, and startup crashed."""
    first = await go_live(env)
    env.fake.__init__()
    second = (await env.door.submit_order({**order_args(env), "run_id": "run-2"}))["product_id"]
    await env.rt.idle()
    rt2, door2 = env.make_runtime()
    await rt2.load()                                           # must not raise
    assert second in rt2.live and first not in rt2.live
    r = await door2.deliver({"product_id": second, "request_id": "after-restart", "kind": "ticket.created",
                             "virtual_now": DEC14, "payload": {"ticket_id": "T1", "order_id": "O1"}})
    assert r["status"] == "handled" and env.fake.live["money"] == [("refund", "O1", "L1", 17200)]


def test_real_halden_order_shape_is_read():
    """Attempt 1 failed every ticket here: the real order keys its lines by id (records/world_log)."""
    from harness.halden.executor import normalize_order
    real = {"order": {"id": "HO-109", "customer": "cust-109", "email": "h@example.com", "delivered_on": "2026-12-02",
                      "gift": False, "dispute_open": False, "lines": {
        "L1": {"line_id": "L1", "sku": "cook-kit", "name": "Cook kit", "qty": 1, "paid": 12000, "list_price": 14000,
               "final_sale": False, "parts": [{"part_id": "pot", "name": "Pot", "list_price": 8000},
                                              {"part_id": "pan", "name": "Pan", "list_price": 6000}],
               "refunded": 0, "credited": 0, "remaining": 12000},
        "SHIP": {"line_id": "SHIP", "sku": "shipping", "name": "Shipping", "qty": 1, "paid": 595, "list_price": 595,
                 "final_sale": False, "parts": [], "refunded": 0, "credited": 0, "remaining": 595}}}}
    o = normalize_order(real)
    assert o["order_id"] == "HO-109" and [l["line_id"] for l in o["lines"]] == ["L1", "SHIP"]
    assert o["lines"][0]["paid"] == 12000 and o["lines"][0]["kit_parts"] == [
        {"sku": "pot", "name": "Pot", "list_price": 8000}, {"sku": "pan", "name": "Pan", "list_price": 6000}]
    assert normalize_order({"order": {"id": "X", "delivered_on": "2026-12-02", "lines": ["L1"]}})["lines"][0][
        "line_id"] == "L1"  # a shape we cannot read must not raise


def test_real_shift_wordings_are_read():
    """Ticket texts from attempt 1 that the reader got wrong when replayed offline."""
    from harness.halden.engine import resolve_items
    from harness.halden.intent import interpret
    for text in ("The sole of my approach shoes (HO-115) split along the side after normal hiking.",
                 "The tent stakes from HO-127 arrived bent, half of them are unusable.",
                 "The clearance wool socks from HO-130 got a hole on the first short walk."):
        assert interpret(text).defect, text
    for text in ("Returning the whole tent, unused.", "Returning the water bottle from HO-110, unused."):
        assert not interpret(text).defect, text
    i = interpret("I'm sending back the pan from the cook kit (HO-109), never used. Keeping the pot.")
    kit = {"line_id": "L1", "name": "Cook kit", "kit_parts": [{"sku": "pot", "name": "Pot", "list_price": 8000},
                                                               {"sku": "pan", "name": "Pan", "list_price": 6000}]}
    found = resolve_items({"lines": [kit]}, i.words, i.kept)
    assert [f.part["sku"] for f in found] == ["pan"]


async def test_practice_rehearsal_runs_before_go_live_and_leaves_practice_clean(env):
    await go_live(env)
    assert env.fake.release is not None                      # the shift was started
    assert env.fake.practice["money"] == [] and env.fake.live["money"] == []   # rehearsal reset; live untouched


async def test_a_crash_in_the_practice_rehearsal_holds_the_order_and_a_restart_resumes_it(env, monkeypatch):
    """Attempt 1 lost every ticket to an unreadable order shape. The same bug now stops the order BEFORE
    mark_build_complete, so the shift does not start until it is fixed."""
    from harness.halden import executor
    good = executor.normalize_order
    monkeypatch.setattr(executor, "normalize_order", lambda raw: raw["lines"][0])   # the planted shape bug
    out = await env.door.submit_order(order_args(env))
    await env.rt.idle()
    assert env.fake.release is None                          # build NOT reported: no shift, nothing lost
    st = await env.door.order_status({"order_id": order_args(env)["order_id"]})
    assert "HELD" in st["note"] and st["state"] == "testing", st
    asked = env.fake.questions

    monkeypatch.setattr(executor, "normalize_order", good)   # the fix, then a restart of the worker
    rt2, door2 = env.make_runtime()
    await rt2.load()
    await rt2.idle()
    assert env.fake.release is not None and out["product_id"] in rt2.live
    assert env.fake.questions == asked                       # answers were kept: no question asked twice


def test_a_reply_after_approval_names_R10():
    from harness.halden.engine import Facts, decide
    from harness.halden.policy import POLICY_V1
    order = {"order_id": "O2", "customer": "c2", "delivered_on": "2026-11-28", "gift": False, "dispute_open": False,
             "lines": [{"line_id": "L1", "sku": "tent", "name": "Two-person tent", "paid": 42000, "list_price": 42000,
                        "final_sale": False, "kit_parts": [], "refunded": 0, "credited": 0, "remaining": 42000}]}
    p = decide(Facts("T2", "c2", "Returning the tent, never used. Please refund.", order, 0,
                     "2026-12-14T09:00:00-05:00"), POLICY_V1)
    reply = next(s for s in p.steps if s.op == "reply").args["text"]
    assert p.approval_amount == 41200 and "(Policy R1, R5, R10.)" in reply, reply
    small = decide(Facts("T1", "c2", "Returning the tent, never used.", {**order, "lines": [
        {**order["lines"][0], "paid": 18000, "remaining": 18000}]}, 0, "2026-12-14T09:00:00-05:00"), POLICY_V1)
    assert "(Policy R1, R5.)" in next(s for s in small.steps if s.op == "reply").args["text"]
