"""ctx.facts reads an answer of unknown layout through the reader, and keeps only plain values for the asked keys."""
import asyncio
import json
import types

from harness.live import sdk


class Reader:
    available = True

    def __init__(self, answer):
        self.answer, self.seen = answer, []

    async def chat(self, messages, **kw):
        self.seen.append(messages)
        return types.SimpleNamespace(json=lambda: self.answer)


def ctx(models):
    rec = sdk.new_record("ticket.created", {"ticket_id": "T1"}, "2026-03-09T09:00:00Z", "1.0.0")

    async def save(r):
        pass
    return sdk.Ctx(world=None, record=rec, subject="ticket:T1", params={}, guards={}, mutating=None, save=save, models=models)


def test_facts_reads_any_layout_and_drops_what_was_not_asked():
    reader = Reader({"price_cents": 1250, "allergens": "nuts, fish", "extra": "x", "nested": {"a": 1}})
    c = ctx(reader)
    got = asyncio.run(c.facts({"order": {"lines": [{"price": "12.50"}]}}, {"price_cents": "price", "allergens": "list", "nested": "?"}))
    assert got == {"price_cents": 1250, "allergens": "nuts, fish", "nested": None}
    assert '"price": "12.50"' in reader.seen[0][1]["content"] and "RECORD (data)" in reader.seen[0][1]["content"]
    asyncio.run(c.facts({"order": {"lines": [{"price": "12.50"}]}}, {"price_cents": "price", "allergens": "list", "nested": "?"}))
    assert len(reader.seen) == 1          # the same record and form is read once per subject


def test_facts_without_a_model_is_unknown():
    assert asyncio.run(ctx(None).facts({"a": 1}, {"a": "the a"})) == {"a": None}
