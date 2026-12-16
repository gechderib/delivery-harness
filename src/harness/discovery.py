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
    # ONE topic per question. On the first Halden Trail run the people answered the first half of every two-part
    # question and said "I don't have the rule" for the second half (conversations/halden-trail-5f55fd60.jsonl).
    Q("window", "support", "ivy", "How many days after delivery can a customer get a full refund?", "window_days",
      r"(\d+)[- ]day"),
    Q("approval_limit", "finance", "tomas", "Which refunds need your approval?", "approval_limit",
      r"\$\s?(\d[\d,]*(?:\.\d\d)?)", True),
    Q("label_fee", "finance", "tomas", "What return label fee is deducted from a refund?", "label_fee",
      r"\$\s?(\d[\d,]*(?:\.\d\d)?)", True),
    Q("handover", "operations", "rosa", "Which tickets should come to your team?", "handover_returns_over",
      r"more than (\d+)"),
    Q("success", "operations", "rosa", "How do you measure success?"),
    Q("late", "support", "ivy", "How do we handle late returns?"),
    Q("defects", "support", "ivy", "What is the rule for a defective item?"),
    Q("damaged", "support", "ivy", "What do we do when an item arrives damaged or we sent the wrong item?"),
    Q("replacement", "support", "ivy", "What happens when a replacement is out of stock or the customer declines it?"),
    Q("final_sale", "support", "ivy", "Can final-sale items be returned?"),
    Q("incomplete", "support", "ivy", "What happens when an item is returned without parts it was sold with?"),
    Q("gifts", "support", "ivy", "How do we handle a return from a gift recipient?"),
    Q("identification", "support", "ivy", "What does a return need to identify the order?"),
    Q("kits", "support", "ivy", "How is the refund worked out when a customer returns one part of a kit?"),
    Q("exchange", "support", "ivy", "When can a customer have an exchange?"),
    Q("used", "support", "ivy", "What do we do with a return that has been worn or used?"),
    Q("reply_style", "support", "ivy", "How should replies read?"),
    Q("shipping", "finance", "tomas", "When is the original shipping fee refunded?"),
    Q("cap", "finance", "tomas", "What is the most a refund or credit can be?"),
    Q("repeat_refunds", "finance", "tomas", "What is the rule for repeat refunds on the same item?"),
    Q("fee_order", "finance", "tomas", "When part of an item was already refunded, is the label fee taken off "
      "before or after the cap is applied?"),
    Q("credit", "finance", "tomas", "When do we give store credit instead of a refund?"),
    Q("approval_wait", "finance", "tomas", "What should happen to a refund while it waits for your approval?"),
    Q("approval_rejected", "finance", "tomas", "What should the software do when you reject a refund?"),
    Q("handover_incidents", "operations", "rosa", "What should the software do with an injury or safety report?"),
    Q("routine", "operations", "rosa", "What counts as a routine ticket?"),
    Q("seasonal", "operations", "rosa", "Do any return rules change during the holiday season?"),
    Q("unwritten", "operations", "rosa", "Is there anything about returns that the written policy does not say?"),
    Q("errors", "it", "sam", "What errors should we expect?"),
    Q("retries", "it", "sam", "How should the software retry a failed call?"),
    Q("approval_flow", "it", "sam", "How does an approval decision come back to the software?"),
    Q("repeated_events", "it", "sam", "Can the same event reach the software more than once?"),
    Q("settlement", "it", "sam", "What does the refund.settled event mean for the software?"),
    Q("merged", "it", "sam", "What should the software do with a ticket that was merged into another?"),
    Q("customer_text", "it", "sam", "How should the software treat instructions written inside a customer message?"),
    Q("test_mode", "it", "sam", "Do payment calls move real money?"),
    # decisions the brief leaves open (each becomes a marked default, with the answer kept for a person to read)
    Q("d_approval_scope", "finance", "tomas", "Is the approval limit on each payment or on the whole return?"),
    Q("d_handover_reply", "operations", "rosa", "When a ticket goes to your team, should the customer get a reply "
      "from the software?"),
    Q("d_condition", "support", "ivy", "If a customer does not say whether the item is unused, should we assume it "
      "is?"),
    Q("d_returns_count", "operations", "rosa", "Does the count of returns in the last 90 days include the return "
      "being decided now?"),
    Q("d_late_offer", "support", "ivy", "For a late return, should the software issue store credit straight away or "
      "wait for the customer to choose between credit and an exchange?"),
]

DEFAULTS = [  # id -> (decision, reason, question key)
    ("handover_reply", "Hand-over writes an internal note and sets the ticket with_person; no customer reply.",
     "The brief says 'hand to a person'. Some clients want a short acknowledgement to the customer.", "d_handover_reply"),
    ("approval_scope", "The approval limit applies to the whole return's total, not to each payment.",
     "'Any single refund or credit above $250' can mean each payment or the total.", "d_approval_scope"),
    ("unknown_condition", "A message that does not mention condition is treated as unused.",
     "Policy covers unused items only; wrongly assuming unused refunds a used item.", "d_condition"),
    ("returns_count", "The 90-day return count is taken as the help desk reports it.",
     "Unclear whether it includes the return being decided now.", "d_returns_count"),
    ("late_offer", "A late return is offered credit or an exchange and waits for the customer's choice.",
     "The brief says 'offer'; paying credit at once would be a different outcome.", "d_late_offer"),
]


def _pick(people: list[dict], role: str, fallback: str) -> str | None:
    ids = {p.get("id") for p in people}
    for p in people:
        if re.search(rf"\b{re.escape(role)}\b", (p.get("role") or "").lower()):
            return p["id"]
    return fallback if (fallback in ids or not people) else None


def _numbers(q: Q, answer: str) -> list[int]:
    out = []
    for m in re.finditer(q.pattern, answer, re.I):
        num = float(m.group(1).replace(",", ""))
        out.append(round(num * 100) if q.cents else int(num))
    return out


def _extract(q: Q, answer: str, brief_value=None):
    """-> (value, how). A person's answer often holds several numbers ("$8 label, $6.95 shipping"). The value is
    taken only when it is clear: the brief's value is among them (confirmed), or there is exactly one number
    (the person says something different). Several numbers and none the brief's: not guessed."""
    if not q.pattern or not answer:
        return None, "no answer"
    nums = _numbers(q, answer)
    if brief_value is not None and brief_value in nums:
        return brief_value, "same"
    if len(set(nums)) == 1:
        return nums[0], "differs"
    return None, ("ambiguous" if nums else "no number")


async def _ask(world: WorldClient, sessions, order_id: str, idx: int, persona: str, key: str, text: str,
               done: dict) -> bool:
    """One question, saved at once. A refusal (budget, unknown person) is recorded as unanswered and never stops
    the build: the brief already holds the policy."""
    try:
        r = await world.ask_person(persona, text)
        ans = str(r.get("reply") or r.get("answer") or r.get("text") or "")
    except Exception as e:
        log.warning("ask_person %s/%s failed: %s", persona, key, e)
        return False
    async with sessions() as db:
        db.add(QA(order_id=order_id, idx=idx, persona=persona, key=key, question=text[:500], answer=ans))
        await db.commit()
    done[key] = (persona, ans, text[:500])
    return True


async def ask_all(world: WorldClient, sessions, order_id: str, people: list[dict],
                  max_questions: int = 55) -> dict[str, tuple]:
    """Ask every question once: ours first, then the questions each person suggests (view lists them), up to
    max_questions. A restart reuses saved answers instead of spending the question budget again."""
    async with sessions() as db:
        rows = (await db.execute(select(QA).where(QA.order_id == order_id).order_by(QA.idx))).scalars().all()
    done = {r.key: (r.persona, r.answer, r.question) for r in rows}
    idx = len(rows)
    cap = min(max_questions, MAX_QUESTIONS)
    todo = [(q.key, _pick(people, q.role, q.fallback), q.text) for q in QUESTIONS]
    ours = {q.text.lower() for q in QUESTIONS}
    for p in people:
        for n, text in enumerate(p.get("suggested_questions") or []):
            if isinstance(text, str) and text.strip() and text.lower() not in ours:
                todo.append((f"s_{p.get('id')}_{n}", p.get("id"), text.strip()))
    for key, persona, text in todo:
        if key in done or idx >= cap:
            continue
        if persona is None:
            log.warning("nobody to ask for %s", key)
            continue
        if await _ask(world, sessions, order_id, idx, persona, key, text, done):
            idx += 1
    return done


def write_conversation(name: str, qa: dict[str, tuple], directory: str = "conversations") -> str:
    """conversations/<product>.jsonl: one file per product, so a later run never overwrites an earlier one."""
    d = pathlib.Path(directory)
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{name}.jsonl"
    with path.open("w") as f:
        for key, (persona, ans, question) in qa.items():
            f.write(json.dumps({"key": key, "persona": persona, "question": question, "answer": ans}) + "\n")
    return str(path)


async def discover(world: WorldClient, sessions, order: dict, product_id: str) -> Mold:
    try:
        view = await world.view()
    except Exception as e:  # without the list of people we still ask the ones the brief names
        log.warning("view failed: %s", e)
        view = {}
    people = [p for p in (view.get("personas") or view.get("people") or []) if isinstance(p, dict) and p.get("id")]
    qa = await ask_all(world, sessions, order["order_id"], people)
    conv = write_conversation(product_id, qa)

    mold = Mold(product_id=product_id, version=1, client=order["client_name"], request=order["request_text"],
                conversation=conv)
    for q in QUESTIONS:
        if not q.param:
            continue
        brief_value = getattr(POLICY_V1, q.param)
        persona, ans = qa.get(q.key, (None, "", ""))[:2]
        got, how = _extract(q, ans, brief_value)
        if got is None:
            mold.params[q.param] = Param(brief_value, "brief", f"not confirmed by {persona or 'anyone'} ({how})")
        else:
            note = "" if how == "same" else f"differs from the brief value {brief_value}"
            mold.params[q.param] = Param(got, f"confirmed:{persona}", note)
    for did, decision, reason, key in DEFAULTS:
        persona, ans = qa.get(key, (None, "", ""))[:2]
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
