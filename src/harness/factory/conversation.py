"""Asking the client's people, and the log of it. Every answer is saved the moment it arrives, so a restart
never spends the order's question budget twice, and every mold can be traced to the lines that produced it."""
import json
import logging
import pathlib

from harness.db.models import QA
from harness.world.client import WorldClient

log = logging.getLogger("harness.conversation")


async def ask(world: WorldClient, sessions, order_id: str, idx: int, persona: str, key: str, text: str,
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


def write_conversation(name: str, qa: dict[str, tuple], directory: str = "conversations") -> str:
    """conversations/<product>.jsonl: one file per product, so a later run never overwrites an earlier one."""
    d = pathlib.Path(directory)
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{name}.jsonl"
    with path.open("w") as f:
        for key, (persona, ans, question) in qa.items():
            f.write(json.dumps({"key": key, "persona": persona, "question": question, "answer": ans}) + "\n")
    return str(path)
