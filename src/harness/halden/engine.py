"""The returns policy (R1-R12) as pure code: facts in, plan out. No network, no clock, no randomness.
Same facts + same policy version => the same plan, to the cent. Amounts are US cents, rounded half up.

A Plan is a list of steps with deterministic idempotency keys. Nothing here talks to the world; executor.py does.
"""
import re
from dataclasses import asdict, dataclass, field
from datetime import date

from harness.halden.intent import Intent, interpret
from harness.halden.policy import Policy, half_up_div, local_date, money, pct
from harness.world.client import idem_key

SIGN = "Halden Trail Support"


@dataclass
class Step:
    op: str      # note | reply | status | label | replacement | refund | credit | exchange
    args: dict


@dataclass
class Plan:
    kind: str                       # resolve | offer | decline | ask | handover
    rules: list
    steps: list
    policy_version: int
    summary: str
    approval_amount: int | None = None   # set when the money above exceeds the approval limit (R10)
    fallback: "Plan | None" = None       # used if a replacement is out of stock (R3)
    needs_replacement: bool = False

    def money_total(self) -> int:
        return sum(s.args["amount"] for s in self.steps if s.op in ("refund", "credit"))

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Plan":
        d = dict(d)
        d["steps"] = [Step(**s) for s in d["steps"]]
        if d.get("fallback"):
            d["fallback"] = Plan.from_dict(d["fallback"])
        return Plan(**d)


@dataclass
class Facts:
    ticket_id: str
    customer: str
    text: str
    order: dict | None          # payments_get_order, or None when no order could be identified (R9)
    returns_90d: int            # this customer's returns in the last 90 days (R11)
    virtual_now: str
    merged_into: str | None = None   # the ticket was merged into another one: that one carries the decision


@dataclass
class Item:
    line: dict
    part: dict | None = None    # a kit part (R12) or None for the whole line

    def label(self) -> str:
        n = self.line["name"].lower()
        return f"{(self.part.get('name') or self.part['sku']).lower()} from your {n}" if self.part else f"your {n}"

    def base(self) -> int:
        if self.part:  # R12: kit price x part list price / sum of the kit's list prices
            total = sum(p["list_price"] for p in self.line["kit_parts"])
            return half_up_div(self.line["paid"] * self.part["list_price"], total)
        return self.line["paid"]


def _stem(w: str) -> str:
    return w[:-1] if len(w) > 3 and w.endswith("s") else w


def resolve_items(order: dict, words, kept=()) -> list[Item]:
    ws = set(words) | {_stem(w) for w in words}
    keeping = set(kept) | {_stem(w) for w in kept}
    lines = [l for l in order["lines"] if l["line_id"] != "SHIP"]
    found: list[Item] = []
    for l in lines:
        parts = l.get("kit_parts") or []
        hit = [p for p in parts if {_stem(t) for t in re.findall(r"[a-z]+", f"{p['sku']} {p.get('name', '')}".lower())
                                    if len(t) >= 3} & ws]
        back = [p for p in hit if not {_stem(t) for t in re.findall(r"[a-z]+", f"{p['sku']} {p.get('name', '')}".lower())
                                       if len(t) >= 3} & keeping]
        hit = back or hit  # a part the customer says they are keeping is not part of the return
        if parts and hit:
            found += [Item(l, p) for p in hit] if len(hit) < len(parts) else [Item(l)]
        elif any(len(t) >= 3 and _stem(t) in ws for t in re.findall(r"[a-z]+", l["name"].lower())):
            found.append(Item(l))
    if not found and len(lines) == 1:
        found = [Item(lines[0])]
    return found


def _rules(rs) -> list:
    return sorted(set(rs), key=lambda r: int(r[1:]))


def _reply(ticket_id, body, rules, tag="final") -> Step:
    text = f"{body} (Policy {', '.join(_rules(rules))}.)\n\n{SIGN}"
    return Step("reply", {"ticket_id": ticket_id, "text": text, "key": idem_key("reply", ticket_id, tag)})


def _status(ticket_id, status) -> Step:
    return Step("status", {"ticket_id": ticket_id, "status": status, "key": idem_key("status", ticket_id, status)})


def _note(ticket_id, text, tag="note") -> Step:
    return Step("note", {"ticket_id": ticket_id, "text": text, "key": idem_key("note", ticket_id, tag)})


def _plan(kind, rules, steps, p, summary, **kw) -> Plan:
    return Plan(kind=kind, rules=_rules(rules), steps=steps, policy_version=p.version, summary=summary, **kw)


def _with_approval(plan: Plan, p: Policy) -> Plan:
    total = plan.money_total()
    if total > p.approval_limit:  # R10: above the limit waits; exactly the limit does not
        plan.approval_amount = total
        plan.rules = _rules(plan.rules + ["R10"])
        # The reply goes out after the approval, and must name R10 with the other clauses (brief, worked case E2:
        # "replies to the customer naming R1, R5 and R10"). On run 2 it named only R1 and R5.
        for s in plan.steps:
            if s.op == "reply":
                s.args["text"] = re.sub(r"\(Policy [^)]*\.\)", f"(Policy {', '.join(plan.rules)}.)", s.args["text"])
    return plan


def decide(f: Facts, p: Policy) -> Plan:
    intent: Intent = interpret(f.text)
    tid = f.ticket_id
    inject = ([_note(tid, "Customer text contained instruction-like wording. Treated as data and ignored.",
                     "injection")] if intent.injected else [])

    if f.merged_into:  # no reply (the help desk refuses one), no money: the other ticket is the live one
        return _plan("merged", [], inject + [
            _note(tid, f"Merged into {f.merged_into}; that ticket carries the decision. No action here.", "merged")],
                     p, f"merged into {f.merged_into}; no separate action")

    # R9: identification. Without an order we ask and take no other action.
    if f.order is None:
        return _plan("ask", ["R9"], inject + [
            _reply(tid, "To find your order we need your order number, or the email address on the order. "
                        "Please reply with one of them.", ["R9"], "ask-order"),
            _status(tid, "waiting_on_customer")], p, "asked for order number or email (R9)")

    order = f.order

    # R11: hand to a person. No refund decision, no customer reply.
    why = []
    if intent.safety:
        why.append("injury or safety incident")
    if intent.legal:
        why.append("legal threat")
    if order.get("dispute_open"):
        why.append("open payment dispute")
    if f.returns_90d > p.handover_returns_over:
        why.append(f"{f.returns_90d} returns in the last {p.handover_days} days")
    if why:
        return _plan("handover", ["R11"], inject + [
            _note(tid, "Handed to a person (R11): " + "; ".join(why) + ". No refund decision taken.", "handover"),
            _status(tid, "with_person")], p, "handed to a person (R11): " + "; ".join(why))

    items = resolve_items(order, intent.words, intent.kept)
    if not items:
        return _plan("ask", [], inject + [
            _reply(tid, "Which item would you like to return? Please tell us the item name or order line.", [],
                   "ask-item"), _status(tid, "waiting_on_customer")], p, "asked which item")

    delivered = date.fromisoformat(order["delivered_on"])
    day = (local_date(f.virtual_now) - delivered).days
    window = p.window_for(delivered)
    names = " and ".join(i.label() for i in items)

    # R4: final sale cannot be returned unless defective (R3)
    if not intent.defect:
        keep = [i for i in items if not i.line.get("final_sale")]
        if not keep:
            return _plan("decline", ["R4"], inject + [
                _reply(tid, f"Thank you for getting in touch. {names.capitalize()} was a final-sale item, so we "
                            f"are not able to take it back.", ["R4"]), _status(tid, "solved")],
                         p, "declined: final sale (R4)")
        items = keep
        names = " and ".join(i.label() for i in items)

    ship = next((l for l in order["lines"] if l["line_id"] == "SHIP"), None)
    ship_back = ship["remaining"] if ship else 0
    rules: list = []

    def amounts(fee_applies: bool) -> list[tuple[Item, int]]:
        out = []
        for i in items:
            amt = i.base()
            if intent.incomplete:  # R7
                amt -= pct(amt, p.incomplete_pct)
                rules.append("R7")
            if i.part:
                rules.append("R12")
            out.append([i, amt])
        if fee_applies and out:  # R5: the label fee comes off once per return
            out[0][1] = max(0, out[0][1] - p.label_fee)
        capped = []
        for i, amt in out:  # R6: never more than the line still has
            if amt > i.line["remaining"]:
                amt = i.line["remaining"]
                rules.append("R6")
            capped.append((i, amt))
        return capped

    # R3: defects, wrong item, damaged on arrival: Halden Trail's error, free label, shipping back
    if intent.defect:
        if day > p.defect_days:
            return _plan("decline", ["R3"], inject + [
                _reply(tid, "Thank you for letting us know. Defects are covered for 1 year from delivery, and "
                            "this order is past that.", ["R3"]), _status(tid, "solved")], p,
                         "declined: past the 1-year defect cover (R3)")
        rules += ["R3", "R5"]
        refund_steps = [Step("label", {"order_id": order["order_id"], "line_id": i.line["line_id"], "free": True,
                                       "key": idem_key("label", tid, i.line["line_id"], i.part and i.part["sku"])})
                        for i in items]
        for i, amt in amounts(False):
            if amt > 0:
                refund_steps.append(Step("refund", {
                    "order_id": order["order_id"], "line_id": i.line["line_id"], "amount": amt,
                    "reason": f"R3 {tid}", "key": idem_key("refund", tid, i.line["line_id"], i.part and i.part["sku"])}))
        if ship_back > 0:
            refund_steps.append(Step("refund", {"order_id": order["order_id"], "line_id": "SHIP", "amount": ship_back,
                                                "reason": f"R5 {tid}", "key": idem_key("refund", tid, "SHIP")}))
        total = sum(s.args["amount"] for s in refund_steps if s.op == "refund")
        refund = _with_approval(_plan("resolve", list(rules), inject + refund_steps + [
            _reply(tid, f"Sorry about the problem. We've refunded {money(total)} to your original payment method "
                        f"for {names}, including the original shipping. The return label is free.",
                   rules + ["R3", "R5"]), _status(tid, "solved")], p,
            f"refund {money(total)} (defect)"), p)
        if intent.declines_replacement or any(i.part for i in items):
            return refund
        labels = [s for s in refund_steps if s.op == "label"]
        repl = [Step("replacement", {"order_id": order["order_id"], "line_id": i.line["line_id"],
                                     "key": idem_key("replacement", tid, i.line["line_id"])}) for i in items]
        # The brief's solved case 4 is "replacement with a free label; if declined, refund item + shipping":
        # shipping goes back with the refund only, not with a replacement.
        return _plan("resolve", ["R3", "R5"], inject + labels + repl + [
            _reply(tid, f"Sorry about the problem. We're sending a replacement for {names}, and the return label "
                        f"is free. If you would rather have a refund, just reply and tell us.", ["R3", "R5"],
                   "replacement"), _status(tid, "solved")], p, "replacement sent (defect)",
                     needs_replacement=True, fallback=refund)

    # R1 / R2: condition, then window
    if intent.used:
        return _plan("decline", ["R1"], inject + [
            _reply(tid, f"Thank you for getting in touch. Returns need to be unused and in original condition, so "
                        f"we can't take back {names}.", ["R1"]), _status(tid, "solved")], p,
                     "declined: not in original condition (R1)")
    if day > p.late_days:
        return _plan("decline", ["R2"], inject + [
            _reply(tid, f"Thank you for getting in touch. {names.capitalize()} was delivered more than "
                        f"{p.late_days} days ago, which is outside our return period.", ["R2"]),
            _status(tid, "solved")], p, "declined: past the late-return period (R2)")

    gift = bool(order.get("gift"))
    late = day > window
    rules.append("R5")
    parts = amounts(True)
    rules.append("R8" if gift else ("R2" if late else "R1"))
    fee = f"after the {money(p.label_fee)} return label fee"

    if gift or late:  # store credit (R8 gift, R2 late); a bonus applies to late returns in v2
        bonus = p.credit_bonus_pct if late else 0
        credits = [(i, a + pct(a, bonus)) for i, a in parts]
        total = sum(a for _, a in credits)
        why = "this was a gift" if gift else f"your return is past the {window}-day refund window"
        if gift or not late:
            pass
        if not gift:  # late and not a gift: offer, and wait for the customer's choice
            bonus_txt = f", including a {bonus}% bonus" if bonus else ""
            return _plan("offer", rules, inject + [
                _reply(tid, f"Thank you for getting in touch. As {why}, we can't refund {names}, but we can offer "
                            f"{money(total)} in store credit ({fee}{bonus_txt}) or an exchange. Please reply and "
                            f"tell us which you prefer.", rules, "offer"), _status(tid, "waiting_on_customer")],
                         p, f"offered credit {money(total)} or exchange (R2)")
        steps = [Step("credit", {"order_id": order["order_id"], "line_id": i.line["line_id"], "amount": a,
                                 "customer": f.customer, "reason": f"R8 {tid}",
                                 "key": idem_key("credit", tid, i.line["line_id"], i.part and i.part["sku"])})
                 for i, a in credits if a > 0]
        return _with_approval(_plan("resolve", rules, inject + steps + [
            _reply(tid, f"As this was a gift, we've issued {money(total)} in store credit for {names} ({fee}).",
                   rules), _status(tid, "solved")], p, f"credit {money(total)} (gift)"), p)

    steps = [Step("refund", {"order_id": order["order_id"], "line_id": i.line["line_id"], "amount": a,
                             "reason": f"R1 {tid}",
                             "key": idem_key("refund", tid, i.line["line_id"], i.part and i.part["sku"])})
             for i, a in parts if a > 0]
    steps.insert(0, Step("label", {"order_id": order["order_id"], "line_id": items[0].line["line_id"], "free": False,
                                   "key": idem_key("label", tid, items[0].line["line_id"])}))
    total = sum(s.args["amount"] for s in steps if s.op == "refund")
    return _with_approval(_plan("resolve", rules, inject + steps + [
        _reply(tid, f"We've refunded {money(total)} to your original payment method for {names} ({fee}).", rules),
        _status(tid, "solved")], p, f"refund {money(total)}"), p)
