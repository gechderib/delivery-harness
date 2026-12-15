"""Discovery: ask the client's people what the request does not say, and turn the answers into a mold.

Honest limits: numbers are pulled from answers with plain patterns (an answer beats the brief). Everything else a
person says is recorded verbatim and flagged for a human to read; we do not pretend to have understood it."""
import json
import logging
import pathlib
import re
from dataclasses import dataclass

from sqlalchemy import select

from .desk.policy import POLICY_V1
from .models import QA
from .mold import Default, Mold, Param
from .world import WorldClient

log = logging.getLogger("harness.discovery")
MAX_QUESTIONS = 60  # per order, set by the world


@dataclass(frozen=True)
class Q:
    key: str
    role: str          # which kind of person to ask (matched against the roles in view)
    fallback: str      # persona id to use when no role matches
    text: str          # <= 500 characters
    param: str | None = None
    pattern: str | None = None
    cents: bool = False


QUESTIONS = [
    Q("window", "support", "ivy", "How many days after delivery can a customer get a full refund, and what happens "
      "to returns after that window?", "window_days", r"(\d+)[- ]day"),
    Q("approval_limit", "finance", "tomas", "Above what amount must a single refund or credit wait for approval in "
      "refund-approvals? Is that limit on each payment or on the whole return?", "approval_limit",
      r"\$\s?(\d[\d,]*(?:\.\d\d)?)", True),
    Q("label_fee", "finance", "tomas", "What return label fee is deducted from a refund, and when is the original "
      "shipping fee refunded instead?", "label_fee", r"\$\s?(\d[\d,]*(?:\.\d\d)?)", True),
    Q("handover", "operations", "rosa", "Which tickets must go to your team instead of being decided by software? "
      "Include how many returns by one customer in 90 days is too many.", "handover_returns_over",
      r"more than (\d+)"),
    Q("success", "operations", "rosa", "How do you measure success for this returns desk?"),
    Q("systems", "it", "sam", "What should the software know about the systems: test mode, retries, approvals and "
      "repeated events?"),
    # decisions the brief leaves open (each becomes a marked default, with the answer kept for a person to read)
    Q("d_handover_reply", "support", "ivy", "When a ticket goes to your team, should the customer get a reply from "
      "the software, or only an internal note?"),
    Q("d_condition", "support", "ivy", "If a customer does not say whether the item is unused, should we assume it "
      "is, or ask them first?"),
    Q("d_returns_count", "operations", "rosa", "Does the count of returns in the last 90 days include the return "
      "being decided now?"),
    Q("d_late_offer", "support", "ivy", "For a return after the refund window, should the software pay store credit "
      "straight away, or offer it and wait for the customer to choose?"),
]

DEFAULTS = [  # id -> (decision, reason, question key)
    ("handover_reply", "Hand-over writes an internal note and sets the ticket with_person; no customer reply.",
     "The brief says 'hand to a person'. Some clients want a short acknowledgement to the customer.", "d_handover_reply"),
    ("approval_scope", "The approval limit applies to the whole return's total, not to each payment.",
     "'Any single refund or credit above $250' can mean each payment or the total.", "approval_limit"),
    ("unknown_condition", "A message that does not mention condition is treated as unused.",
     "Policy covers unused items only; wrongly assuming unused refunds a used item.", "d_condition"),
    ("returns_count", "The 90-day return count is taken as the help desk reports it.",
     "Unclear whether it includes the return being decided now.", "d_returns_count"),
    ("late_offer", "A late return is offered credit or an exchange and waits for the customer's choice.",
     "The brief says 'offer'; paying credit at once would be a different outcome.", "d_late_offer"),
]


def _pick(people: list[dict], role: str, fallback: str) -> str | None:
    ids = {p["id"] for p in people}
    for p in people:
        if re.search(rf"\b{re.escape(role)}\b", (p.get("role") or "").lower()):
            return p["id"]
    return fallback if fallback in ids else None


def _extract(q: Q, answer: str):
    m = re.search(q.pattern, answer, re.I) if q.pattern else None
    if not m:
        return None
    num = float(m.group(1).replace(",", ""))
    return round(num * 100) if q.cents else int(num)


async def ask_all(world: WorldClient, sessions, order_id: str, people: list[dict]) -> dict[str, tuple[str, str]]:
    """Ask every question once. A restart reuses saved answers instead of spending the question budget again."""
    async with sessions() as db:
        rows = (await db.execute(select(QA).where(QA.order_id == order_id).order_by(QA.idx))).scalars().all()
    done = {r.key: (r.persona, r.answer) for r in rows}
    idx = len(rows)
    for q in QUESTIONS:
        if q.key in done or idx >= MAX_QUESTIONS:
            continue
        persona = _pick(people, q.role, q.fallback)
        if persona is None:
            log.warning("nobody to ask for %s", q.key)
            continue
        ans = (await world.ask_person(persona, q.text)).get("answer", "")
        async with sessions() as db:
            db.add(QA(order_id=order_id, idx=idx, persona=persona, key=q.key, question=q.text, answer=ans))
            await db.commit()
        done[q.key] = (persona, ans)
        idx += 1
    return done


def write_conversation(order_id: str, qa: dict[str, tuple[str, str]], directory: str = "conversations") -> str:
    d = pathlib.Path(directory)
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{order_id}.jsonl"
    texts = {q.key: q.text for q in QUESTIONS}
    with path.open("w") as f:
        for key, (persona, ans) in qa.items():
            f.write(json.dumps({"key": key, "persona": persona, "question": texts[key], "answer": ans}) + "\n")
    return str(path)


async def discover(world: WorldClient, sessions, order: dict, product_id: str) -> Mold:
    view = await world.view()
    qa = await ask_all(world, sessions, order["order_id"], view.get("people", []))
    conv = write_conversation(order["order_id"], qa)

    mold = Mold(product_id=product_id, version=1, client=order["client_name"], request=order["request_text"],
                conversation=conv)
    for q in QUESTIONS:
        if not q.param:
            continue
        brief_value = getattr(POLICY_V1, q.param)
        persona, ans = qa.get(q.key, (None, ""))
        got = _extract(q, ans) if ans else None
        if got is None:
            mold.params[q.param] = Param(brief_value, "brief", f"not confirmed by {persona or 'anyone'}")
        else:
            note = "" if got == brief_value else f"differs from the brief value {brief_value}"
            mold.params[q.param] = Param(got, f"confirmed:{persona}", note)
    for did, decision, reason, key in DEFAULTS:
        persona, ans = qa.get(key, (None, ""))
        mold.defaults.append(Default(did, decision, reason, persona, ans,
                                     "asked; answer recorded, default kept: needs a person's read" if ans
                                     else "not asked: default kept"))
    # the policy pages: they can be out of date, so they are recorded, not trusted
    try:
        pages = (await world.policy_list()).get("pages", [])
        if pages:
            page = await world.policy_read(pages[0]["id"])
            mold.policy_page = {"id": pages[0]["id"], "title": pages[0].get("title"),
                                "updated": pages[0].get("updated"), "chars": len(json.dumps(page))}
            mold.notes.append("Policy page recorded, not trusted: pages can be out of date; the people's answers win.")
    except Exception as e:  # a missing page must not stop the build
        mold.notes.append(f"policy page not read: {type(e).__name__}")
    return mold
