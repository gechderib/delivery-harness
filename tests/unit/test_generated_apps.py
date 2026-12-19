"""The layer generated apps run on, tested with a hand-written app so no model is involved.
What is pinned here holds for any generated code: actions happen once, money above the limit needs an approval,
banned code never loads, and the gate catches a planted bug."""
import pytest

from harness.factory import gate
from harness.live import sdk
from harness.live.apphost import AppRejected, AppVersion, load_app, vet

APP = '''
def subject(kind, payload):
    return f"ticket:{payload['ticket_id']}"


async def handle(ctx, kind, payload):
    p = ctx.params
    order = (await ctx.read("pay_get_order", order_id=payload["order_id"]))["order"]
    if ctx.days_since(order["delivered_on"]) > p["window_days"]:
        await ctx.act("status", "desk_set_status", ticket_id=payload["ticket_id"], status="solved")
        return ctx.done("declined: outside the window (R1)")
    amount = order["paid"] - p["label_fee"]
    if amount > p["approval_limit"]:
        decision = await ctx.approval("approval", "chat_request_approval", amount=amount, reason="R1, R10")
        if decision == "pending":
            return ctx.defer("waiting for approval (R10)")
        if decision == "rejected":
            await ctx.act("status", "desk_set_status", ticket_id=payload["ticket_id"], status="with_person")
            return ctx.done("rejected; for a person (R10)")
    await ctx.act("refund", "pay_refund", order_id=order["id"], amount=amount)
    await ctx.act("status", "desk_set_status", ticket_id=payload["ticket_id"], status="solved")
    return ctx.done(f"refunded {usd(amount)} (R1, R5)")
'''
PARAMS = {"window_days": 30, "label_fee": 800, "approval_limit": 25000}
GUARDS = {"money_tools": {"pay_refund": "amount"}, "limit_param": "approval_limit"}
MUTATING = {"pay_refund", "desk_set_status", "chat_request_approval"}


def version(source=APP):
    return AppVersion("1.0.0", load_app(source), PARAMS, GUARDS, MUTATING)


def scene(paid, delivered="2026-01-01", now="2026-01-10T10:00:00Z", then=(), expect=None):
    return {"id": "C1", "rule": "R1", "money": True, "then": list(then),
            "world": {"pay_get_order": [{"args": {"order_id": "O1"},
                                         "response": {"order": {"id": "O1", "paid": paid, "delivered_on": delivered}}}]},
            "delivery": {"kind": "ticket.created", "payload": {"ticket_id": "T1", "order_id": "O1"}, "virtual_now": now},
            "expect": expect or {}}


async def test_a_plain_refund_passes_its_check_and_is_not_repeated():
    r = await gate.run_check(version(), scene(18000, expect={
        "status": "handled", "calls": [{"tool": "pay_refund", "args": {"amount": 17200}}],
        "no_calls": ["chat_request_approval"]}))
    assert r["passed"], r


async def test_day_30_is_inside_and_day_31_is_outside():
    inside = scene(5000, "2026-01-01", "2026-01-31T09:00:00Z", expect={"calls": [{"tool": "pay_refund", "args": {"amount": 4200}}]})
    outside = scene(5000, "2026-01-01", "2026-02-01T09:00:00Z", expect={"no_calls": ["pay_refund"]})
    assert (await gate.run_check(version(), inside))["passed"]
    assert (await gate.run_check(version(), outside))["passed"]


async def test_above_the_limit_waits_and_pays_once_after_the_decision_even_when_it_arrives_twice():
    decided = {"kind": "approval.decided", "payload": {"approval_id": "<approval_id>", "decision": "approved"}}
    r = await gate.run_check(version(), scene(42000, then=[decided, decided], expect={
        "status": "handled", "calls": [{"tool": "chat_request_approval", "args": {"amount": 41200}},
                                       {"tool": "pay_refund", "args": {"amount": 41200}}]}))
    assert r["passed"], r
    waiting = await gate.run_check(version(), scene(42000, expect={"status": "deferred", "no_calls": ["pay_refund"]}))
    assert waiting["passed"], waiting


async def test_a_rejected_approval_moves_no_money():
    no = {"kind": "approval.decided", "payload": {"approval_id": "<approval_id>", "decision": "rejected"}}
    r = await gate.run_check(version(), scene(42000, then=[no], expect={
        "status": "handled", "no_calls": ["pay_refund"], "calls": [{"tool": "desk_set_status", "args": {"status": "with_person"}}]}))
    assert r["passed"], r


async def test_the_guard_stops_money_above_the_limit_when_the_code_forgets_the_approval():
    careless = APP.replace('if amount > p["approval_limit"]:', "if False:")
    r = await gate.run_check(version(careless), scene(42000, expect={"status": "deferred"}))
    assert not r["passed"] and "money guard" in r["miss"]


async def test_the_guard_refuses_a_zero_or_fractional_amount():
    ctx = sdk.Ctx(world=None, record=sdk.new_record("k", {}, "2026-01-01T00:00:00Z", "1"), subject="s",
                  params=PARAMS, guards=GUARDS)
    for bad in (0, -5, 12.5, "100", True):
        with pytest.raises(sdk.GuardError):
            ctx._guard("pay_refund", {"amount": bad})


async def test_running_the_handler_again_replays_the_journal():
    world = gate.FixtureWorld(scene(18000)["world"], MUTATING)
    rec = sdk.new_record("ticket.created", {"ticket_id": "T1", "order_id": "O1"}, "2026-01-10T10:00:00Z", "1.0.0")
    av = version()
    for _ in range(3):
        ctx = sdk.Ctx(world=world, record=rec, subject="ticket:T1", params=PARAMS, guards=GUARDS, mutating=MUTATING)
        out = await av.module.handle(ctx, rec["kind"], rec["payload"])
    assert out["status"] == "handled"
    assert [c["tool"] for c in world.calls] == ["pay_refund", "desk_set_status"]   # once each, after three runs


async def test_a_world_refusal_is_remembered_so_a_rerun_takes_the_same_branch():
    stubs = {"pay_refund": [{"args": {}, "error": "exceeds_remaining"}]}
    world = gate.FixtureWorld(stubs, MUTATING)
    rec = sdk.new_record("k", {}, "2026-01-01T00:00:00Z", "1")
    for _ in range(2):
        ctx = sdk.Ctx(world=world, record=rec, subject="s", params={}, mutating=MUTATING)
        with pytest.raises(sdk.Refused) as e:
            await ctx.act("refund", "pay_refund", amount=100)
        assert e.value.code == "exceeds_remaining"
    assert len(world.calls) == 1


def test_generated_code_cannot_reach_files_network_or_reflection():
    for bad in ("import os\nasync def handle(ctx, kind, payload): return ctx.done('x')",
                "import httpx\nasync def handle(ctx, kind, payload): return ctx.done('x')",
                "async def handle(ctx, kind, payload):\n    open('/etc/passwd')",
                "async def handle(ctx, kind, payload):\n    return ctx.__class__",
                "async def handle(ctx, kind, payload):\n    eval('1')",
                "def handle(ctx, kind, payload): return 1"):
        assert vet(bad), bad
        with pytest.raises(AppRejected):
            load_app(bad)
    assert vet(APP) == []


def test_the_same_work_has_the_same_subject_under_a_new_request_id():
    a = sdk.default_subject("ticket.created", {"ticket_id": "TK-101", "order_id": "HO-101"})
    b = sdk.default_subject("ticket.created", {"order_id": "HO-101", "ticket_id": "TK-101"})
    assert a == b == "ticket.created:TK-101"
    assert sdk.default_subject("schedule.nightly", {"date": "2026-01-05"}) == sdk.default_subject("schedule.nightly", {"date": "2026-01-05"})
    assert sdk.default_subject("schedule.nightly", {"date": "2026-01-05"}) != sdk.default_subject("schedule.nightly", {"date": "2026-01-06"})


def test_decisions_and_wait_ids_are_read_from_shapes_we_have_seen():
    assert sdk.find_wait_id({"approval_id": "ap_1", "ok": True, "status": "pending"}) == "ap_1"
    assert sdk.decision_of({"approval_id": "ap_1", "decision": "approved"}) == "approved"
    assert sdk.decision_of({"approval": {"status": "rejected"}}) == "rejected"
    assert sdk.decision_of({"approval_id": "ap_1", "status": "pending"}) is None


async def test_planted_bugs_are_caught_by_checks_that_cover_the_edges(tmp_path):
    src = tmp_path / "app.py"
    src.write_text(APP)
    av = version()
    av.source_path = str(src)
    checks = [scene(18000, expect={"calls": [{"tool": "pay_refund", "args": {"amount": 17200}}]}),
              scene(5000, "2026-01-01", "2026-01-31T09:00:00Z", expect={"calls": [{"tool": "pay_refund", "args": {"amount": 4200}}]}),
              scene(5000, "2026-01-01", "2026-02-01T09:00:00Z", expect={"no_calls": ["pay_refund"]}),
              scene(25800, expect={"status": "handled", "no_calls": ["chat_request_approval"]}),
              scene(25801, expect={"status": "deferred", "no_calls": ["pay_refund"]})]
    for n, c in enumerate(checks):
        c["id"] = f"C{n + 1}"
    assert (await gate.run_checks(av, checks))["passed"]
    report = await gate.mutation_report(av, checks)
    assert report["planted"] >= 4 and report["caught"] >= report["planted"] - 1, report


def test_feedback_to_the_builder_never_carries_the_scene():
    report = {"results": [{"id": "C7", "rule": "R5", "passed": False, "miss": "called pay_refund with a wrong value for amount",
                           "detail": 'want {"amount": 17200} got {"amount": 18000}'}]}
    text = gate.feedback(report, {"R5": "An $8 label fee is deducted once per return."})
    assert "R5" in text and "wrong value for amount" in text
    assert "17200" not in text and "18000" not in text and "C7" not in text


def test_a_check_cannot_demand_wording_or_an_outage():
    from harness.factory.stages import clean_checks
    tools = [{"name": "payments_refund"}, {"name": "helpdesk_get_ticket"}]
    raw = [{"rule": "R1", "title": "t", "delivery": {"kind": "ticket.created", "payload": {"ticket_id": "T1"}},
            "world": {"helpdesk_get_ticket": [{"args": {"ticket_id": "T1"}, "error": "503 service unavailable"},
                                              {"args": {"ticket_id": "T1"}, "response": {"id": "T1", "order_id": "O1"}}]},
            "expect": {"status": "handled", "calls": [{"tool": "payments_refund", "args": {
                "order_id": "O1", "amount": 9200, "free": False, "reason": "Return within 30 days", "customer": "a long sentence here"}}]}}]
    c = clean_checks(raw, tools)[0]
    assert c["expect"]["calls"][0]["args"] == {"order_id": "O1", "amount": 9200, "free": False}
    assert c["world"]["helpdesk_get_ticket"] == [{"args": {"ticket_id": "T1"}, "response": {"id": "T1", "order_id": "O1"}}]


def test_the_matcher_compares_meaning_not_spelling():
    from harness.factory.gate import _has_call
    scene = {"payments_get_order": [{"args": {"order_id": "O3"}, "response": {"order": {
        "id": "O3", "customer": "c3", "email": "c3@example.com",
        "lines": {"L1": {"line_id": "L1", "paid": 10000}, "L2": {"line_id": "L2", "paid": 500}}}}}]}
    did = [{"tool": "payments_credit", "args": {"order_id": "O3", "line_id": "L1", "amount": "9200", "customer": "c3"}}]
    want = {"tool": "payments_credit", "args": {"order_id": "O3", "line_id": "L1", "amount": 9200}}
    assert _has_call(did, want, scene)                                             # "9200" is 9200
    assert _has_call(did, {**want, "args": {**want["args"], "customer": "c3@example.com"}}, scene)  # one customer
    assert _has_call(did, {**want, "args": {**want["args"], "free": False}}, scene)                 # left out = false
    assert not _has_call(did, {**want, "args": {**want["args"], "amount": 9300}}, scene)            # a wrong amount
    assert not _has_call(did, {**want, "args": {**want["args"], "line_id": "L2"}}, scene)           # another line
    assert not _has_call(did, {**want, "args": {**want["args"], "customer": "c9@example.com"}}, scene)
    assert not _has_call(did, {**want, "args": {**want["args"], "free": True}}, scene)


def test_an_id_the_scene_never_mentions_is_not_demanded():
    from harness.factory.stages import clean_checks
    raw = [{"rule": "R10", "delivery": {"kind": "ticket.created", "payload": {"ticket_id": "T1"}},
            "world": {"helpdesk_get_ticket": [{"args": {"ticket_id": "T1"}, "response": {"id": "T1", "order_id": "O1"}}]},
            "expect": {"status": "deferred", "calls": [{"tool": "payments_label", "args": {"order_id": "O1", "label_id": "LBL-77"}}]}}]
    c = clean_checks(raw, [{"name": "payments_label"}, {"name": "helpdesk_get_ticket"}])[0]
    assert c["expect"]["calls"][0]["args"] == {"order_id": "O1"}


def test_a_check_cannot_expect_a_status_no_app_can_return():
    from harness.factory.stages import clean_checks
    raw = [{"rule": "R1", "title": "t", "delivery": {"kind": "ticket.created", "payload": {"ticket_id": "T1"}},
            "expect": {"status": "solved", "calls": [{"tool": "payments_refund", "args": {"order_id": "O1"}}]}},
           {"rule": "R2", "title": "only a ticket status", "delivery": {"kind": "ticket.created", "payload": {}},
            "expect": {"status": "pending"}}]
    got = clean_checks(raw, [{"name": "payments_refund"}])
    assert len(got) == 1 and got[0]["expect"]["status"] is None
