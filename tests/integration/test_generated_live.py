"""A generated version served through the real front door, runtime and database, against the fake world.
The app is hand-written here (no model), so what is pinned is the harness's part: one decision per piece of work,
whatever arrives twice, across a version switch and across a restart."""
import json

from harness.db.models import AppSubject, Order
from harness.live.apphost import version_from_files
from tests.integration.helpers import DEC14

APP = '''
async def handle(ctx, kind, payload):
    order = (await ctx.read("payments_get_order", order_id=payload["order_id"]))["order"]
    amount = order["lines"]["L1"]["paid"] - ctx.params["label_fee"]
    if amount > ctx.params["approval_limit"]:
        decision = await ctx.approval("approval", "teamchat_request_approval", channel="refund-approvals",
                                      subject=payload["ticket_id"], amount=amount, reason="R10")
        if decision == "pending":
            return ctx.defer(f"refund {usd(amount)}; waiting for approval")
        if decision == "rejected":
            await ctx.act("status", "helpdesk_set_status", ticket_id=payload["ticket_id"], status="with_person")
            return ctx.done("approval rejected; for a person")
    await ctx.act("refund:L1", "payments_refund", order_id=payload["order_id"], line_id="L1", amount=amount, reason=TAG)
    await ctx.act("status", "helpdesk_set_status", ticket_id=payload["ticket_id"], status="solved")
    return ctx.done(f"refunded {usd(amount)} by {TAG}")
'''
TOOLS = [{"name": n, "mutating": m} for n, m in [
    ("payments_get_order", False), ("payments_refund", True), ("helpdesk_set_status", True),
    ("teamchat_request_approval", True)]]


def make_version(tmp_path, version, limit=25000):
    d = tmp_path / "releases" / version
    d.mkdir(parents=True)
    mold = {"params": {"label_fee": {"value": 800}, "approval_limit": {"value": limit}}, "tools": TOOLS,
            "guards": {"money_tools": {"payments_refund": "amount"}, "limit_param": "approval_limit"}}
    (d / "app.py").write_text(f'TAG = "v{version}"\n' + APP)
    (d / "mold.json").write_text(json.dumps(mold))
    return version_from_files(version, str(d / "app.py"), mold, str(d / "mold.json"), f"commit-{version}")


async def go_live(env, tmp_path):
    env.fake.phase = "acceptance"
    order = {"order_id": f"o{env.uid}", "run_id": "run-1", "product_id": "pantry-1"}
    async with env.sessions() as db:
        db.add(Order(order_id=order["order_id"], run_id="run-1", kind="new_product", product_id="pantry-1",
                     client_name="Pantry", request_text="x", world=env.world, state="live", stage="live"))
        await db.commit()
    await env.rt.install_app(order, make_version(tmp_path, "1.0.0"), env.world, order["order_id"])
    return order


async def send(env, rid, tid, oid, kind="ticket.created", payload=None):
    return await env.door.deliver({"product_id": "pantry-1", "request_id": rid, "kind": kind, "virtual_now": DEC14,
                                   "payload": payload or {"ticket_id": tid, "order_id": oid}})


def refunds(env):
    return [m for m in env.fake.money() if "refund" in str(m)]


async def test_one_refund_whatever_is_repeated(env, tmp_path):
    await go_live(env, tmp_path)
    first = await send(env, "r1", "T1", "O1")
    assert first["status"] == "handled" and first["served_by_version"] == "1.0.0" and "$172.00" in first["summary"]
    assert await send(env, "r1", "T1", "O1") == first                 # the same request id
    again = await send(env, "again-T1", "T1", "O1")                  # the same ticket under a new request id
    assert again["status"] == "handled" and again["summary"] == first["summary"]
    assert len(refunds(env)) == 1


async def test_approval_pays_once_even_when_the_decision_arrives_twice(env, tmp_path):
    await go_live(env, tmp_path)
    r = await send(env, "r2", "T2", "O2")
    assert r["status"] == "deferred" and refunds(env) == []          # nothing moves before the approval
    aid = next(iter(env.fake.live["approvals"]))
    env.fake.decide(aid)
    event = env.fake.webhooks[-1]["data"]
    one = await send(env, "ev-1", None, None, "approval.decided", event)
    two = await send(env, "ev-2", None, None, "approval.decided", event)
    assert one["status"] == "handled" and "approved" in one["summary"]
    assert "already decided" in two["summary"]
    assert len(refunds(env)) == 1
    assert env.fake.live["tickets"]["T2"]["status"] == "solved"


async def test_a_rejected_approval_moves_no_money(env, tmp_path):
    await go_live(env, tmp_path)
    await send(env, "r2", "T2", "O2")
    aid = next(iter(env.fake.live["approvals"]))
    env.fake.decide(aid, "rejected")
    await send(env, "ev-1", None, None, "approval.decided", env.fake.webhooks[-1]["data"])
    assert refunds(env) == [] and env.fake.live["tickets"]["T2"]["status"] == "with_person"


async def test_a_ticket_waiting_through_a_switch_is_finished_by_the_version_that_started_it(env, tmp_path):
    order = await go_live(env, tmp_path)
    await send(env, "r2", "T2", "O2")                                 # waits for approval under 1.0.0
    await env.rt.switch_app("pantry-1", make_version(tmp_path, "1.1.0", limit=15000), order["order_id"])
    new = await send(env, "r1", "T1", "O1")                           # $172 now needs approval: the new rule is live
    assert new["served_by_version"] == "1.1.0" and new["status"] == "deferred"
    t2_approval = next(a for a, v in env.fake.live["approvals"].items() if v["subject"] == "T2")
    env.fake.decide(t2_approval)
    done = await send(env, "ev-1", None, None, "approval.decided", env.fake.webhooks[-1]["data"])
    assert "v1.0.0" in done["summary"]                                # decided under 1.0.0, finished by 1.0.0
    assert len(refunds(env)) == 1


async def test_a_restart_brings_back_the_versions_and_their_records(env, tmp_path):
    await go_live(env, tmp_path)
    first = await send(env, "r1", "T1", "O1")
    await send(env, "r2", "T2", "O2")
    rt2, door2 = env.make_runtime()                                   # a new process: nothing in memory
    await rt2.load()
    assert rt2.live["pantry-1"].version == "1.0.0" and rt2.live["pantry-1"].app is not None
    env.door = door2
    again = await send(env, "again-T1", "T1", "O1")
    assert again["summary"] == first["summary"] and len(refunds(env)) == 1
    aid = next(iter(env.fake.live["approvals"]))
    env.fake.decide(aid)
    await send(env, "ev-1", None, None, "approval.decided", env.fake.webhooks[-1]["data"])
    assert len(refunds(env)) == 2 and env.fake.live["tickets"]["T2"]["status"] == "solved"


async def test_a_crash_in_generated_code_moves_no_money_and_is_recorded(env, tmp_path):
    await go_live(env, tmp_path)
    r = await send(env, "r6", "T6", "NO-SUCH-ORDER")                  # the app does not catch a missing order
    assert r["status"] == "deferred" and refunds(env) == []
    assert env.rt.host.issues and env.rt.host.issues[0]["subject"]
    async with env.sessions() as db:
        row = await db.get(AppSubject, ("pantry-1", env.rt.host.issues[0]["subject"]))
    assert row.state == "failed"
