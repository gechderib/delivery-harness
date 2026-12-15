"""Runs the desk's decisions against the world.

Safety rules this file exists to keep:
  * The Plan is saved BEFORE any step runs. A retry, a redelivery or a crash resumes the SAME plan, never a new
    decision computed from an order that has already changed (a refund lowers `remaining`).
  * Every step carries a deterministic idempotency key, so replaying a step cannot move money twice.
  * One decision per ticket, ever: a ticket re-sent under a new request_id gets the stored answer.
  * Money above the approval limit waits for an approval.decided event; a duplicate event does nothing.
"""
import asyncio
import logging
from collections import defaultdict
from typing import Protocol

from ..world import WorldClient, WorldError, idem_key
from .engine import Facts, Plan, Step, decide
from .policy import POLICY_V1, Policy, money

log = logging.getLogger("harness.desk")


class DecisionStore(Protocol):
    async def get(self, ticket_id: str) -> dict | None: ...
    async def put(self, ticket_id: str, record: dict) -> None: ...
    async def ticket_for_approval(self, approval_id: str) -> str | None: ...
    async def link_approval(self, approval_id: str, ticket_id: str) -> None: ...


class MemoryStore:
    def __init__(self):
        self.tickets: dict[str, dict] = {}
        self.approvals: dict[str, str] = {}

    async def get(self, ticket_id):
        return self.tickets.get(ticket_id)

    async def put(self, ticket_id, record):
        self.tickets[ticket_id] = record

    async def ticket_for_approval(self, approval_id):
        return self.approvals.get(approval_id)

    async def link_approval(self, approval_id, ticket_id):
        self.approvals[approval_id] = ticket_id


def _order_ids(found) -> list[str]:
    """payments_find_orders: the real shape is not documented; accept the likely ones."""
    if isinstance(found, list):
        return [str(x if not isinstance(x, dict) else x.get("order_id")) for x in found]
    for k in ("order_ids", "orders", "ids"):
        if k in found:
            return _order_ids(found[k])
    return []


class Desk:
    def __init__(self, world: WorldClient, store: DecisionStore | None = None, policy: Policy = POLICY_V1,
                 approval_channel: str = "refund-approvals"):
        self.world, self.store, self.policy, self.channel = world, store or MemoryStore(), policy, approval_channel
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)  # one worker per ticket at a time

    def set_policy(self, policy: Policy) -> None:
        """A change order: tickets decided from now on follow the new version; decided ones keep their decision."""
        self.policy = policy

    # ---- a ticket arrives ------------------------------------------------------------------------------------
    async def handle_ticket(self, payload: dict, virtual_now: str) -> dict:
        tid = payload["ticket_id"]
        async with self._locks[tid]:
            return await self._handle_ticket(tid, payload, virtual_now)

    async def _handle_ticket(self, tid: str, payload: dict, virtual_now: str) -> dict:
        rec = await self.store.get(tid)
        if rec is None:
            facts = await self._facts(payload, virtual_now)
            plan = decide(facts, self.policy)
            rec = {"state": "planned", "plan": plan.to_dict(), "result": None, "approval_id": None}
            await self.store.put(tid, rec)
        if rec["state"] == "planned":  # new, or resuming after a crash/retry: same plan either way
            await self._run(tid, rec)
        return rec["result"]

    async def _facts(self, payload: dict, virtual_now: str) -> Facts:
        t = await self.world.helpdesk_get_ticket(payload["ticket_id"])
        info = t.get("ticket") or {}
        text = t.get("text") or info.get("text") or ""  # routine tickets keep the message in the top-level text
        customer = info.get("customer") or ""
        order_id = payload.get("order_id") or info.get("order_id") or ""
        if not order_id and customer:
            ids = _order_ids(await self.world.payments_find_orders(customer))
            order_id = ids[0] if len(ids) == 1 else ""
        order = None
        if order_id:
            try:
                order = await self.world.payments_get_order(order_id)
            except WorldError as e:
                if e.code != "not_found":
                    raise
        returns = 0
        if customer:
            r = await self.world.helpdesk_customer_returns(customer, self.policy.handover_days)
            returns = r.get("count", len(r.get("returns", [])))
        return Facts(payload["ticket_id"], customer, text, order, returns, virtual_now)

    # ---- running a plan --------------------------------------------------------------------------------------
    async def _run(self, tid: str, rec: dict) -> None:
        plan = Plan.from_dict(rec["plan"])
        if plan.approval_amount:
            await self._request_approval(tid, rec, plan)
            return
        try:
            await self._execute(plan.steps)
        except WorldError as e:
            if plan.fallback is not None and e.code == "out_of_stock":  # R3: replacement impossible -> refund
                rec["plan"] = plan.fallback.to_dict()
                await self.store.put(tid, rec)
                await self._run(tid, rec)
                return
            raise
        rec["state"] = "done"
        rec["result"] = {"status": "handled", "summary": plan.summary[:2000]}
        await self.store.put(tid, rec)

    async def _request_approval(self, tid: str, rec: dict, plan: Plan) -> None:
        ap = await self.world.teamchat_request_approval(
            self.channel, tid, plan.approval_amount, f"{', '.join(plan.rules)} {plan.summary}",
            idem_key("approval", tid))
        await self.world.helpdesk_note(tid, f"Approval requested in #{self.channel} for {money(plan.approval_amount)} "
                                            f"({', '.join(plan.rules)}). Waiting for the decision.",
                                       idem_key("note", tid, "approval-requested"))
        rec.update(state="awaiting_approval", approval_id=ap["approval_id"],
                   result={"status": "deferred", "summary": f"{plan.summary}; waiting for approval "
                                                           f"{ap['approval_id']}"[:2000]})
        await self.store.link_approval(ap["approval_id"], tid)
        await self.store.put(tid, rec)

    async def _execute(self, steps: list[Step]) -> None:
        w = self.world
        for s in steps:
            a, k = s.args, s.args.get("key")
            match s.op:
                case "note":
                    await w.helpdesk_note(a["ticket_id"], a["text"], k)
                case "reply":
                    try:
                        await w.helpdesk_reply(a["ticket_id"], a["text"], k)
                    except WorldError as err:
                        if err.code != "ticket_merged":  # a merged ticket takes no reply: nothing to do
                            raise
                case "status":
                    await w.helpdesk_set_status(a["ticket_id"], a["status"], k)
                case "label":
                    await w.payments_label(a["order_id"], a["line_id"], a["free"], k)
                case "refund":
                    await w.payments_refund(a["order_id"], a["line_id"], a["amount"], a["reason"], k)
                case "credit":
                    await w.payments_credit(a["order_id"], a["line_id"], a["amount"], a["customer"], a["reason"], k)
                case "replacement":
                    await w.payments_replacement(a["order_id"], a["line_id"], k)
                case "exchange":
                    await w.payments_exchange(a["order_id"], a["line_id"], a["sku"], k)
                case _:
                    raise ValueError(f"unknown step {s.op}")

    # ---- an approval is decided ------------------------------------------------------------------------------
    async def handle_approval(self, data: dict) -> dict:
        """approval.decided. Can arrive twice; the second changes nothing."""
        tid = await self.store.ticket_for_approval(data["approval_id"])
        if tid is None:
            return {"status": "unknown_approval"}
        async with self._locks[tid]:
            return await self._handle_approval(tid, data)

    async def _handle_approval(self, tid: str, data: dict) -> dict:
        rec = await self.store.get(tid)
        if rec["state"] == "done":
            return {"status": "duplicate"}
        plan = Plan.from_dict(rec["plan"])
        if data.get("decision") == "approved":
            await self._execute(plan.steps)
            rec["result"] = {"status": "handled", "summary": plan.summary[:2000] + " (approved)"}
            outcome = "executed"
        else:
            await self.world.helpdesk_note(tid, f"Approval {data['approval_id']} was rejected. Handed to a person.",
                                           idem_key("note", tid, "approval-rejected"))
            await self.world.helpdesk_set_status(tid, "with_person", idem_key("status", tid, "with_person"))
            rec["result"] = {"status": "handled", "summary": "approval rejected; handed to a person"}
            outcome = "rejected"
        rec["state"] = "done"
        await self.store.put(tid, rec)
        return {"status": outcome}
