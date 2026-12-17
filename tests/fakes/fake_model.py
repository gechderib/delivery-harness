"""A scripted model for pipeline tests: it answers each stage from the stage's own system prompt, so the whole
stage loop can run without a network or a real model. `app` can be swapped to script a wrong build."""
import json
import re

import httpx

GOOD_APP = '''
def subject(kind, payload):
    return f"ticket:{payload.get('ticket_id')}"


async def handle(ctx, kind, payload):
    p = ctx.params
    if kind != "ticket.created":
        return ctx.done(f"ignored: unknown kind {kind}")
    order = (await ctx.read("payments_get_order", order_id=payload["order_id"]))["order"]
    line = order["lines"]["L1"]
    if ctx.days_since(order["delivered_on"]) > p["window_days"]:
        await ctx.act("status", "helpdesk_set_status", ticket_id=payload["ticket_id"], status="solved")
        return ctx.done("declined: outside the window (R1)")
    amount = line["paid"] - p["label_fee"]
    if amount > p["approval_limit"]:
        decision = await ctx.approval("approval", "teamchat_request_approval", channel="refund-approvals",
                                      subject=payload["ticket_id"], amount=amount, reason="R10")
        if decision == "pending":
            return ctx.defer("waiting for approval (R10)")
        if decision == "rejected":
            await ctx.act("status", "helpdesk_set_status", ticket_id=payload["ticket_id"], status="with_person")
            return ctx.done("approval rejected (R10)")
    await ctx.act("refund:L1", "payments_refund", order_id=payload["order_id"], line_id="L1", amount=amount, reason="R1")
    await ctx.act("status", "helpdesk_set_status", ticket_id=payload["ticket_id"], status="solved")
    return ctx.done(f"refunded {usd(amount)} (R1, R5)")
'''
NO_FEE_APP = GOOD_APP.replace('line["paid"] - p["label_fee"]', 'line["paid"]')


def mold(limit=25000, changed=False):
    return {"summary": "A returns desk.", "timezone": None,
            "kinds": [{"kind": "ticket.created", "payload": {"ticket_id": "the ticket", "order_id": "the order"}, "work": "decide the return"}],
            "rules": [{"id": "R1", "text": "Returns within 30 days of delivery get a full refund; day 30 is inside.", "source": "confirmed:ivy:own_ivy"},
                      {"id": "R5", "text": "An $8 label fee is deducted once per return.", "source": "request"},
                      {"id": "R10", "text": f"A refund above ${limit // 100} waits for approval; exactly ${limit // 100} does not.",
                       "source": "change" if changed else "confirmed:tomas:own_tomas"}],
            "params": {"window_days": {"value": 30, "unit": "days", "source": "confirmed:ivy:own_ivy"},
                       "label_fee": {"value": 800, "unit": "cents", "source": "request"},
                       "approval_limit": {"value": limit, "unit": "cents", "source": "confirmed:tomas:own_tomas"}},
            "defaults": [{"id": "unclear", "decision": "An unclear message goes to a person.", "reason": "Nobody said.", "asked": None, "answer": ""}],
            "guards": {"money_tools": {"payments_refund": "amount"}, "limit_param": "approval_limit"},
            "approval": {"tool": "teamchat_request_approval", "channel": "refund-approvals", "decided_kind": "approval.decided"},
            "reply_style": None, "success": None, "examples": [],
            **({"changes": [{"what": "approval_limit", "was": "25000", "now": str(limit)}]} if changed else {})}


def checks(limit):
    def scene(rule, paid, expect, delivered="2026-01-01", now="2026-01-10T10:00:00Z"):
        return {"rule": rule, "title": f"{rule} with {paid}", "money": True, "working": "paid - 800",
                "world": {"payments_get_order": [{"args": {"order_id": "OX"}, "response": {"order": {
                    "id": "OX", "delivered_on": delivered, "lines": {"L1": {"line_id": "L1", "paid": paid}}}}}]},
                "delivery": {"kind": "ticket.created", "payload": {"ticket_id": "TX", "order_id": "OX"}, "virtual_now": now},
                "then": [], "expect": expect}
    return {"checks": [
        scene("R1", 10000, {"status": "handled", "calls": [{"tool": "payments_refund", "args": {"amount": 9200}}]}),
        scene("R1", 10000, {"status": "handled", "no_calls": ["payments_refund"]}, now="2026-02-01T10:00:00Z"),
        scene("R5", 5000, {"status": "handled", "calls": [{"tool": "payments_refund", "args": {"amount": 4200}}]}),
        scene("R10", limit + 800, {"status": "handled", "no_calls": ["teamchat_request_approval"],
                                   "calls": [{"tool": "payments_refund", "args": {"amount": limit}}]}),
        scene("R10", limit + 801, {"status": "deferred", "no_calls": ["payments_refund"],
                                   "calls": [{"tool": "teamchat_request_approval", "args": {"amount": limit + 1}}]})]}


class FakeModel:
    def __init__(self, app=GOOD_APP, repaired=GOOD_APP, change_limit=15000):
        self.app, self.repaired, self.change_limit = app, repaired, change_limit
        self.stages: list[str] = []      # which stage each call was, in order
        self.builder_prompts: list[str] = []

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def _handle(self, req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        system, user = body["messages"][0]["content"], body["messages"][-1]["content"]
        if "discovery stage" in system:
            stage, text = "discover", json.dumps({"questions": []})
        elif "exploring a client" in system:
            stage, text = "explore", json.dumps({"calls": [] if "MUTATING tools" in user else [
                {"tool": "payments_get_order", "args": {"order_id": "O1"}}]})
        elif "CHANGE ORDER" in system:
            stage, text = "change", json.dumps(mold(self.change_limit, changed=True))
        elif "analysis stage" in system:
            stage, text = "analyse", json.dumps(mold())
        elif "EXAMINER" in system:
            limit = int(re.search(r'"approval_limit": (\d+)', user).group(1))
            stage, text = "examine", json.dumps(checks(limit))
        elif "referee" in system:
            stage, text = "referee", json.dumps({"working": "", "wrong": "app", "why": "the fee was not deducted"})
        elif "BUILDER" in system:
            self.builder_prompts.append(system + "\n" + "\n".join(m["content"] for m in body["messages"][1:]))
            repair = "IT FAILED THE GATE" in user
            stage = "repair" if repair else "implement"
            text = "```python\n" + (self.repaired if repair else self.app) + "```"
        else:  # the app reading a customer's message at run time
            stage, text = "extract", json.dumps({})
        self.stages.append(stage)
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}],
                                         "usage": {"prompt_tokens": len(system + user) // 4, "completion_tokens": len(text) // 4}})
