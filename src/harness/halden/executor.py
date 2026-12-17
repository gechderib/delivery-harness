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

from harness.halden.engine import Facts, Plan, Step, decide
from harness.halden.policy import POLICY_V1, Policy, money
from harness.world.client import WorldClient, WorldError, idem_key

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


def _int(v, default: int = 0) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _rows(v) -> list[tuple[str, dict]]:
    """A collection the world gives either as a list or as an object keyed by id (Halden Trail's order lines are
    `{"L1": {...}}`) -> [(key, row)]. An entry that is not an object (a bare name) becomes an empty row under
    its own text as the key, so nothing here can raise on shape."""
    if isinstance(v, dict):
        return [(str(k), x if isinstance(x, dict) else {}) for k, x in v.items()]
    if isinstance(v, list):
        return [("", x) if isinstance(x, dict) else (str(x), {}) for x in v]
    return []


def normalize_order(raw: dict) -> dict:
    """payments_get_order in the one shape the engine reads. The field names follow the tool's description; this
    is the single place that tolerates small differences (a wrapper object, a missing `remaining`, a date with a
    time, kit parts under another name), so an unexpected shape cannot crash every ticket."""
    o = raw.get("order") if isinstance(raw.get("order"), dict) else raw
    lines = []
    for key, l in _rows(o.get("lines") or o.get("items")):
        paid = _int(l.get("paid"))
        refunded, credited = _int(l.get("refunded")), _int(l.get("credited"))
        l = {**l, "line_id": l.get("line_id") or l.get("id") or key}
        parts = [p if p else {"sku": k} for k, p in _rows(l.get("kit_parts") or l.get("parts") or l.get("kit"))]
        parts = [{"sku": str(p.get("sku") or p.get("part_id") or p.get("name") or ""), "name": str(p.get("name") or p.get("sku") or ""),
                  "list_price": _int(p.get("list_price"))} for p in parts if isinstance(p, dict)]
        lines.append({**l, "line_id": str(l.get("line_id") or l.get("id") or ""), "sku": str(l.get("sku") or ""),
                      "name": str(l.get("name") or l.get("sku") or "item"), "paid": paid,
                      "list_price": _int(l.get("list_price"), paid), "final_sale": bool(l.get("final_sale")),
                      "kit_parts": [p for p in parts if p["list_price"] > 0], "refunded": refunded,
                      "credited": credited,
                      "remaining": _int(l.get("remaining"), max(0, paid - refunded - credited))})
    return {**o, "order_id": str(o.get("order_id") or o.get("id") or ""), "customer": o.get("customer") or "",
            "delivered_on": str(o.get("delivered_on") or "")[:10], "gift": bool(o.get("gift")),
            "dispute_open": bool(o.get("dispute_open")), "lines": lines}


def _approval_id(ap: dict) -> str:
    inner = ap.get("approval") if isinstance(ap.get("approval"), dict) else {}
    aid = ap.get("approval_id") or ap.get("id") or inner.get("approval_id") or inner.get("id")
    if not aid:
        raise WorldError(f"teamchat_request_approval gave no approval id: {str(ap)[:200]}", code="invalid_answer")
    return str(aid)


def approval_decision(ap: dict) -> str | None:
    """teamchat_get_approval -> 'approved' | 'rejected' | None while pending."""
    inner = ap.get("approval") if isinstance(ap.get("approval"), dict) else {}
    v = str(ap.get("status") or ap.get("decision") or inner.get("status") or inner.get("decision") or "").lower()
    return v if v in ("approved", "rejected") else None


class Desk:
    def __init__(self, world: WorldClient, store: DecisionStore | None = None, policy: Policy = POLICY_V1,
                 approval_channel: str = "refund-approvals", locks: dict | None = None):
        self.world, self.store, self.policy, self.channel = world, store or MemoryStore(), policy, approval_channel
        # One worker per ticket at a time. The runtime passes ONE lock table per product, shared by the old and
        # the new version, so a ticket arriving on both sides of a switch is still decided once.
        self._locks: dict[str, asyncio.Lock] = locks if locks is not None else defaultdict(asyncio.Lock)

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
        info = t.get("ticket") if isinstance(t.get("ticket"), dict) else {}
        text = t.get("text") or info.get("text") or ""  # routine tickets keep the message in the top-level text
        customer = info.get("customer") or t.get("customer") or info.get("customer_id") or ""
        order_id = payload.get("order_id") or info.get("order_id") or t.get("order_id") or ""
        merged = t.get("merged_into") or info.get("merged_into")
        if merged:  # the conversation continues on another ticket: deciding here would pay the same return twice
            return Facts(payload["ticket_id"], customer, text, None, 0, virtual_now, merged_into=str(merged))
        if not order_id and customer:
            ids = _order_ids(await self.world.payments_find_orders(customer))
            order_id = ids[0] if len(ids) == 1 else ""
        order = None
        if order_id:
            try:
                order = normalize_order(await self.world.payments_get_order(order_id))
            except WorldError as e:
                if not e.is_a("not_found", "unknown_order", "no_such"):
                    raise
            if order is not None and (not order["lines"] or not order["delivered_on"]):
                raise WorldError(f"payments_get_order answered in a shape we cannot read: {str(order)[:300]}",
                                 code="invalid_answer")
        returns = 0
        if customer:
            r = await self.world.helpdesk_customer_returns(customer, self.policy.handover_days)
            returns = _int(r.get("count"), len(r.get("returns") or []))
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
            if plan.fallback is not None and e.is_a("out_of_stock"):  # R3: replacement impossible -> refund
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
        aid = _approval_id(ap)
        rec.update(state="awaiting_approval", approval_id=aid,
                   result={"status": "deferred", "summary": f"{plan.summary}; waiting for approval {aid}"[:2000]})
        await self.store.link_approval(aid, tid)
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
                        if not err.is_a("ticket_merged", "merged"):  # a merged ticket takes no reply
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
        aid = str(data.get("approval_id") or "")
        tid = await self.store.ticket_for_approval(aid) if aid else None
        if tid is None:
            return {"status": "unknown_approval"}
        async with self._locks[tid]:
            return await self._handle_approval(tid, {**data, "approval_id": aid})

    async def check_approval(self, tid: str) -> dict:
        """Ask the team chat directly. The safety net for a decision whose event never reached us (or reached us
        while a service was down): the same handler runs, so an event that does arrive later changes nothing."""
        rec = await self.store.get(tid)
        if not rec or rec["state"] != "awaiting_approval" or not rec.get("approval_id"):
            return {"status": "not_waiting"}
        decision = approval_decision(await self.world.teamchat_get_approval(rec["approval_id"]))
        if decision is None:
            return {"status": "pending"}
        return await self.handle_approval({"approval_id": rec["approval_id"], "decision": decision})

    async def _handle_approval(self, tid: str, data: dict) -> dict:
        rec = await self.store.get(tid)
        if rec["state"] != "awaiting_approval":
            return {"status": "duplicate"}
        plan = Plan.from_dict(rec["plan"])
        decision = str(data.get("decision") or data.get("status") or "").lower()
        if decision not in ("approved", "rejected"):
            return {"status": "ignored"}  # not a decision: nothing is paid on an event we cannot read
        if decision == "approved":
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
