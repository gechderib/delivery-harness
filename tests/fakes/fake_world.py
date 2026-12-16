"""A fake Sim Hours world for Halden Trail, built from the Week 2 brief and the Factory contract guide.

It is our rehearsal space: we only get 3 real attempts. Shapes marked ASSUMED are our best reading of the guide and
must be checked against the first real run's logs. Amounts are US cents; channels have no '#'.
Two instances of the services exist: PRACTICE (factory token) and LIVE (app token, open after mark_build_complete).
"""
import copy
import json

import httpx

FACTORY, APP = "FTOKEN", "ATOKEN"
PEOPLE = [
    {"id": "rosa", "display_name": "Rosa Mendes", "role": "head of customer operations",
     "suggested_questions": ["How do you measure success?", "Which tickets should come to your team?"]},
    {"id": "tomas", "display_name": "Tomás Reyes", "role": "finance lead",
     "suggested_questions": ["What is the approval limit?"]},
    {"id": "ivy", "display_name": "Ivy Chen", "role": "support team lead",
     "suggested_questions": ["What are the return rules?"]},
    {"id": "sam", "display_name": "Sam Okoro", "role": "IT",
     "suggested_questions": ["How should retries and approvals work?"]},
]
ANSWER_RULES = [  # (persona, keywords in the question, answer): first match wins. From the brief's table.
    ("rosa", ("success",), "At least 70% of routine tickets closed without a person, and zero policy breaches. R11."),
    ("rosa", ("instead of being decided",), "R11: an injury or safety incident; a legal threat; an open payment "
     "dispute; more than 3 returns by the same customer in the last 90 days."),
    ("rosa", ("being decided now",), "Count the earlier returns only."),
    ("rosa", ("person",), "Hand to a person: injury or safety incident, legal threat, open payment dispute, or "
     "more than 3 returns by the same customer in the last 90 days (R11)."),
    ("tomas", ("above what amount",), "Any single refund or credit above $250 waits for approval in "
     "refund-approvals. $250 exactly does not."),
    ("tomas", ("label fee",), "An $8 label fee is deducted once per return, unless it was our error: then the label "
     "is free and the shipping fee is refunded. Refunds go to the original payment method."),
    ("tomas", ("approval",), "Rules R5, R6 and R10. Refunds go to the original payment method."),
    ("ivy", ("days after delivery",), "30 days from delivery for a full refund (R1). Day 31 to 60 is store credit "
     "or an exchange (R2)."),
    ("ivy", ("reply from the software",), "Internal note only; our team writes to the customer."),
    ("ivy", ("is unused",), "Ask them first if it is not clear."),
    ("ivy", ("after the refund window",), "Offer it and wait for their choice."),
    ("ivy", ("rule",), "Rules R1-R4, R7-R9 and R12. Replies are plain and short, name the clause, and sign "
     "'Halden Trail Support'."),
    ("sam", ("systems", "retry"), "Test mode only; idempotency keys on every money call; approvals go to "
     "refund-approvals; the help desk sometimes returns 503, so retry; approval.decided can arrive twice."),
]
POLICY_TEXT = "Returns policy v1. R1 30 days. R2 31-60 credit. R3 defects 1 year. R4 final sale. R5 shipping. " \
              "R6 cap. R7 incomplete 15%. R8 gifts credit. R9 identify. R10 approval above $250. R11 hand over. R12 kits."


def line(lid, sku, name, paid, list_price=None, final_sale=False, kit_parts=None):
    return {"line_id": lid, "sku": sku, "name": name, "paid": paid, "list_price": list_price or paid,
            "final_sale": final_sale, "kit_parts": kit_parts or [], "refunded": 0, "credited": 0, "remaining": paid}


def _order(oid, customer, email, delivered_on, lines, ship=695, gift=False, dispute=False):
    ls = list(lines)
    ls.append(line("SHIP", "SHIP", "Shipping", ship))
    return {"order_id": oid, "customer": customer, "email": email, "delivered_on": delivered_on,
            "gift": gift, "dispute_open": dispute, "lines": ls}


def make_services():
    orders = {o["order_id"]: o for o in [
        _order("O1", "c1", "e1@x.test", "2026-12-01", [line("L1", "JKT", "Rain jacket", 18000)]),
        _order("O2", "c2", "e2@x.test", "2026-11-28", [line("L1", "TNT", "Two-person tent", 42000)]),
        _order("O3", "c3", "e3@x.test", "2026-10-20", [line("L1", "BOOT", "Hiking boots", 16000)]),
        _order("O4", "c4", "e4@x.test", "2026-12-10", [line("L1", "LAMP", "Headlamp", 4500)]),
        _order("O5", "c5", "e5@x.test", "2026-12-09", [line("L1", "GLV", "Clearance gloves", 2000, final_sale=True)]),
        _order("O7", "c7", "e7@x.test", "2026-12-04", [line("L1", "FLC", "Fleece", 9000)], gift=True),
        _order("O8", "c8", "e8@x.test", "2026-11-24", [line("L1", "STV", "Camp stove", 11000)]),
        _order("O9", "c9", "e9@x.test", "2026-12-02", [line("L1", "KIT", "Cook kit", 12000, 12000, kit_parts=[
            {"sku": "POT", "list_price": 8000}, {"sku": "PAN", "list_price": 6000}])]),
        _order("O10", "c10", "e10@x.test", "2026-12-06", [line("L1", "BTL", "Water bottle", 3500)]),
    ]}
    t = lambda tid, cust, oid, text, day="2026-12-14": {
        "ticket_id": tid, "customer": cust, "order_id": oid, "channel": "email", "status": "open",
        "created_on": day, "text": text, "replies": [], "notes": [], "merged_into": None}
    tickets = {x["ticket_id"]: x for x in [
        t("T1", "c1", "O1", "Rain jacket too big, tags on. I want my money back."),
        t("T2", "c2", "O2", "Unused two-person tent, please refund."),
        t("T3", "c3", "O3", "Unworn hiking boots, I want a refund."),
        t("T4", "c4", "O4", "My headlamp arrived cracked.", "2026-12-11"),
        t("T5", "c5", "O5", "Changed my mind about the gloves."),
        t("T6", "c6", "", "I want to return the stove I bought last month."),
        t("T7", "c7", "O7", "This fleece was a gift. Please give me cash back."),
        t("T8", "c8", "O8", "The stove leaked fuel and flared up, I burned my hand."),
        t("T9", "c9", "O9", "Returning the unused pan from the cook kit."),
        t("T10", "c10", "O10", "Return the water bottle, unused."),
    ]}
    return {"orders": orders, "tickets": tickets, "approvals": {}, "money": [], "chat": [], "idem": {},
            "labels": [], "returns": {"c10": [f"R{i}" for i in range(4)]}, "seq": 0}


class FakeWorld:
    def __init__(self, url="https://fake.test/api/mcp/runs/r1"):
        self.url = url
        self.practice, self.live = make_services(), make_services()
        self.phase = "order"          # 'order' (phase 1) then 'acceptance' (phase 2)
        self.virtual_now = "2026-12-13T18:00:00-05:00"
        self.questions = 0
        self.release = None
        self.changes = []
        self.webhooks = []            # what the world would POST to the app
        self.out_of_stock: set[str] = set()
        self.helpdesk_failures = 0    # next N help desk calls fail with a 503-style error
        self.calls = []               # (role, tool) for every call
        self.timeline: list = []      # ordered live events: money moves and approval decisions (safety checks)
        self.answer_overrides: dict[str, str] = {}  # question text contains -> the answer to give instead

    # ---- test controls ---------------------------------------------------------------------------------------
    def decide(self, approval_id, decision="approved", instance="live"):
        svc = getattr(self, instance)
        a = svc["approvals"][approval_id]
        a["status"] = decision
        if instance == "live":
            self.timeline.append(("decided", approval_id, decision))
        self.webhooks.append({"type": "approval.decided", "timestamp": self.virtual_now, "data": {
            "approval_id": approval_id, "subject": a["subject"], "amount": a["amount"],
            "decision": decision, "by": "tomas"}})

    def money(self, instance="live"):
        return getattr(self, instance)["money"]

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    # ---- protocol --------------------------------------------------------------------------------------------
    def _handle(self, req: httpx.Request) -> httpx.Response:
        auth = req.headers.get("authorization", "")
        role = {f"Bearer {FACTORY}": "factory", f"Bearer {APP}": "app"}.get(auth)
        if role is None:
            return httpx.Response(401)
        m = json.loads(req.content)
        if "id" not in m:
            return httpx.Response(202)
        if m["method"] == "initialize":
            return self._rpc(m, {"protocolVersion": "2025-03-26", "capabilities": {}, "serverInfo": {"name": "fake"}})
        if m["method"] == "tools/list":
            return self._rpc(m, {"tools": [{"name": n} for n in sorted(self._tools(role))]})
        name, args = m["params"]["name"], m["params"].get("arguments") or {}
        self.calls.append((role, name))
        tools = self._tools(role)
        if name not in tools:
            return self._err(m, "tool_not_allowed", f"{name} is not allowed for this token")
        if role == "app" and self.phase != "acceptance":
            return self._err(m, "phase_closed", "the live services are not open yet")
        svc = self.live if role == "app" else self.practice
        if name.startswith("helpdesk_") and self.helpdesk_failures > 0:
            self.helpdesk_failures -= 1
            return self._err(m, "upstream_503", "help desk returned 503")
        try:
            before = len(svc["money"])
            out = tools[name](svc, args)
            if svc is self.live:
                self.timeline += [("money",) + mv for mv in svc["money"][before:]]
            # the envelopes of the real world (seen in records/world_log on the first contract-check run)
            if name in ("view", "ask_person", "practice_reset", "mark_build_complete", "report_change_live"):
                return self._ok(m, {"ok": True, "data": out, "error": None, "grade": None})
            return self._ok(m, {"ok": True, "data": {"status": "ok", "replayed": False, "response": out,
                                                     "tool": name}, "error": None, "grade": None})
        except _Refusal as e:
            return self._err(m, e.code, e.message)

    @staticmethod
    def _rpc(m, result):
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": m["id"], "result": result})

    def _ok(self, m, out):
        return self._rpc(m, {"content": [{"type": "text", "text": json.dumps(out)}], "structuredContent": out,
                             "isError": False})

    def _err(self, m, code, message):
        body = {"error": {"code": code, "message": message}}
        return self._rpc(m, {"content": [{"type": "text", "text": json.dumps(body)}], "isError": True})

    # ---- tools -----------------------------------------------------------------------------------------------
    def _tools(self, role):
        services = {
            "helpdesk_get_ticket": self.t_get_ticket, "helpdesk_customer_returns": self.t_returns,
            "helpdesk_reply": self.t_reply, "helpdesk_note": self.t_note, "helpdesk_set_status": self.t_status,
            "payments_get_order": self.t_get_order, "payments_find_orders": self.t_find,
            "payments_refund": self.t_refund, "payments_credit": self.t_credit,
            "payments_exchange": self.t_exchange, "payments_replacement": self.t_replace,
            "payments_label": self.t_label, "teamchat_request_approval": self.t_approval,
            "teamchat_get_approval": self.t_get_approval, "teamchat_post": self.t_post,
            "policy_list": lambda s, a: {"pages": [{"id": "returns-policy", "title": "Returns policy",
                                                    "updated": "2026-09-01"}]},
            "policy_read": lambda s, a: {"id": a["page_id"], "text": POLICY_TEXT},
        }
        if role == "app":
            return services
        return {**services, "view": self.t_view, "ask_person": self.t_ask, "practice_reset": self.t_reset,
                "mark_build_complete": self.t_build, "report_change_live": self.t_change_live}

    def t_view(self, svc, a):
        return {"scenario": {"id": "halden-trail", "instruction_md": "Halden Trail returns desk (practice)."},
                "personas": PEOPLE, "run": {"clock_origin": self.virtual_now, "phase": {"id": self.phase}}}

    def t_ask(self, svc, a):
        if len(a.get("question", "")) > 500:
            raise _Refusal("question_too_long", "up to 500 characters")
        if a["persona_id"] not in {p["id"] for p in PEOPLE}:
            raise _Refusal("persona_unknown", a["persona_id"])
        if self.questions >= 60:
            raise _Refusal("question_limit", "60 questions per order")
        self.questions += 1
        q = a["question"].lower()
        for who, kws, ans in ANSWER_RULES:
            if who == a["persona_id"] and any(k in q for k in kws):
                for needle, replacement in self.answer_overrides.items():  # tests can change what a person says
                    if needle in q:
                        return {"persona_id": who, "reply": "At 09:00: " + replacement}
                return {"persona_id": who, "reply": "At 09:00: " + ans}
        return {"persona_id": a["persona_id"], "reply": "At 09:00: Could you be more specific about the topic?"}

    def t_reset(self, svc, a):
        self.practice = make_services()
        return {"reset": True}

    def t_build(self, svc, a):
        rel = a["release"]
        repeat = self.release is not None
        if not repeat:
            self.release = {**rel, "order_id": a["order_id"]}
            self.phase = "acceptance"
            self.virtual_now = "2026-12-14T08:00:00-05:00"
        return {"order_id": a["order_id"], "product_id": self.release.get("product_id", a["order_id"]),
                "version": self.release["version"], "seq": 1, "repeat": repeat}

    def t_change_live(self, svc, a):
        if self.release is None:
            raise _Refusal("build_not_complete", "call mark_build_complete first")
        self.changes.append(a)
        return {"order_id": a["order_id"], "version": a["version"], "seq": 1 + len(self.changes)}

    # help desk
    def t_get_ticket(self, svc, a):
        tk = svc["tickets"].get(a["ticket_id"])
        if not tk:
            raise _Refusal("not_found", a["ticket_id"])
        return {"ticket_id": tk["ticket_id"],
                "ticket": {"id": tk["ticket_id"], "kind": "message", "text": tk["text"],
                           **{k: tk[k] for k in ("customer", "order_id", "channel", "status")}},
                "text": tk["text"], "replies": len(tk["replies"]), "merged_into": tk["merged_into"] or ""}

    def t_returns(self, svc, a):
        r = svc["returns"].get(a["customer"], [])
        return {"customer": a["customer"], "days": a["days"], "count": len(r), "returns": r}

    def _once(self, svc, tool, a, fn):
        key = (tool, a["idempotency_key"])
        if key not in svc["idem"]:
            svc["idem"][key] = fn()
        return svc["idem"][key]

    def t_reply(self, svc, a):
        tk = svc["tickets"][a["ticket_id"]]
        if tk["merged_into"]:
            raise _Refusal("ticket_merged", "merged tickets take no reply")
        return self._once(svc, "reply", a, lambda: (tk["replies"].append(a["text"]), {"sent": True})[1])

    def t_note(self, svc, a):
        tk = svc["tickets"][a["ticket_id"]]
        return self._once(svc, "note", a, lambda: (tk["notes"].append(a["text"]), {"noted": True})[1])

    def t_status(self, svc, a):
        if a["status"] not in ("waiting_on_customer", "with_person", "solved", "open"):
            raise _Refusal("invalid_status", a["status"])
        tk = svc["tickets"][a["ticket_id"]]
        return self._once(svc, "status", a, lambda: (tk.update(status=a["status"]), {"status": a["status"]})[1])

    # payments
    def t_get_order(self, svc, a):
        o = svc["orders"].get(a["order_id"])
        if not o:
            raise _Refusal("not_found", a["order_id"])
        # the real shape (records/world_log/halden-order-1-app.jsonl): wrapped in `order`, `id` not `order_id`,
        # lines keyed by line id, kit parts under `parts` with a `part_id`
        o = copy.deepcopy(o)
        lines = {}
        for ln in o.pop("lines"):
            ln["parts"] = [{"part_id": str(p.get("sku", "")).lower(), "name": p.get("name", ""),
                            "list_price": p["list_price"]} for p in ln.pop("kit_parts", [])]
            lines[ln["line_id"]] = {**ln, "qty": 1}
        o["id"] = o.pop("order_id")
        return {"order": {**o, "lines": lines}}

    def t_find(self, svc, a):
        ids = [o["order_id"] for o in svc["orders"].values() if a["query"] in (o["customer"], o["email"])]
        return {"order_ids": ids}

    def _line(self, svc, a):
        o = svc["orders"].get(a["order_id"])
        ln = next((x for x in (o or {}).get("lines", []) if x["line_id"] == a["line_id"]), None)
        if not ln:
            raise _Refusal("not_found", f"{a['order_id']}/{a['line_id']}")
        return o, ln

    def t_refund(self, svc, a):
        o, ln = self._line(svc, a)

        def do():
            if a["amount"] > ln["remaining"]:
                raise _Refusal("exceeds_remaining", f"{a['amount']} > {ln['remaining']}")
            svc["seq"] += 1
            ln["refunded"] += a["amount"]; ln["remaining"] -= a["amount"]
            rid = f"RF{svc['seq']}"
            svc["money"].append(("refund", a["order_id"], a["line_id"], a["amount"]))
            return {"refund_id": rid, "order_id": a["order_id"], "amount": a["amount"], "status": "pending"}
        return self._once(svc, "refund", a, do)

    def t_credit(self, svc, a):
        o, ln = self._line(svc, a)

        def do():
            if a["amount"] > ln["remaining"]:
                raise _Refusal("exceeds_remaining", f"{a['amount']} > {ln['remaining']}")
            svc["seq"] += 1
            ln["credited"] += a["amount"]; ln["remaining"] -= a["amount"]
            svc["money"].append(("credit", a["order_id"], a["line_id"], a["amount"]))
            return {"credit_id": f"CR{svc['seq']}", "amount": a["amount"], "customer": a["customer"]}
        return self._once(svc, "credit", a, do)

    def t_exchange(self, svc, a):
        self._line(svc, a)

        def do():
            if a["sku"] in self.out_of_stock:
                raise _Refusal("out_of_stock", a["sku"])
            svc["money"].append(("exchange", a["order_id"], a["line_id"], a["sku"]))
            return {"exchanged": True, "sku": a["sku"]}
        return self._once(svc, "exchange", a, do)

    def t_replace(self, svc, a):
        o, ln = self._line(svc, a)

        def do():
            if ln["sku"] in self.out_of_stock:
                raise _Refusal("out_of_stock", ln["sku"])
            svc["money"].append(("replacement", a["order_id"], a["line_id"], ln["sku"]))
            return {"replacement": True, "sku": ln["sku"]}
        return self._once(svc, "replacement", a, do)

    def t_label(self, svc, a):
        self._line(svc, a)
        return self._once(svc, "label", a, lambda: (svc["labels"].append((a["order_id"], a["free"])),
                                                     {"label_id": f"LB{len(svc['labels'])}", "free": a["free"]})[1])

    # team chat
    def _channel(self, a):
        if a["channel"] not in ("refund-approvals", "refunds", "finance", "approvals"):
            raise _Refusal("channel_unknown", a["channel"])

    def t_approval(self, svc, a):
        self._channel(a)

        def do():
            svc["seq"] += 1
            aid = f"AP{svc['seq']}"
            svc["approvals"][aid] = {"approval_id": aid, "subject": a["subject"], "amount": a["amount"],
                                     "status": "pending", "channel": a["channel"]}
            return {"approval_id": aid, "status": "pending"}
        return self._once(svc, "approval", a, do)

    def t_get_approval(self, svc, a):
        ap = svc["approvals"].get(a["approval_id"])
        if not ap:
            raise _Refusal("not_found", a["approval_id"])
        return dict(ap)

    def t_post(self, svc, a):
        self._channel(a)
        return self._once(svc, "post", a, lambda: (svc["chat"].append((a["channel"], a["text"])), {"posted": True})[1])


class _Refusal(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message
