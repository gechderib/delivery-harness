"""When the practice copy shows no record: search wider, then give the examiner and the builder one layout."""
import asyncio

from harness.factory import pipeline, stages

TOOLS = [
    {"name": "helpdesk_search", "what": "", "args": {"query": "string"}, "mutating": False},
    {"name": "orders_get", "what": "", "args": {"order_id": "string"}, "mutating": False},
    {"name": "kitchen_get_cutoffs", "what": "", "args": {}, "mutating": False},
    {"name": "payments_refund", "what": "", "args": {"order_id": "string", "amount": "integer"}, "mutating": True},
]


class World:
    def __init__(self, hits):
        self.hits, self.calls = hits, []

    async def call(self, tool, args):
        self.calls.append((tool, args))
        return {"ticket_ids": self.hits.get(args.get("query"), [])}


def test_only_text_search_tools_are_widened():
    assert pipeline._search_arg(TOOLS[0]) == "query"
    assert pipeline._search_arg(TOOLS[1]) is None and pipeline._search_arg(TOOLS[3]) is None


def test_an_empty_search_is_tried_with_broad_queries_until_one_finds_something():
    seen = [{"tool": "helpdesk_search", "args": {"query": "subscription"}, "answer": {"ticket_ids": []}}]
    world = World({"e": ["T-1", "T-2"]})
    assert asyncio.run(pipeline.widen(world, TOOLS, seen)) == 1
    assert seen[-1] == {"tool": "helpdesk_search", "args": {"query": "e"}, "answer": {"ticket_ids": ["T-1", "T-2"]}}
    assert all(t == "helpdesk_search" for t, _ in world.calls)


def test_a_search_that_already_found_something_is_left_alone():
    seen = [{"tool": "helpdesk_search", "args": {"query": "x"}, "answer": {"ticket_ids": ["T-9"]}}]
    world = World({})
    assert asyncio.run(pipeline.widen(world, TOOLS, seen)) == 0 and world.calls == []


def test_unsampled_names_read_tools_with_arguments_and_no_answer():
    samples = [{"tool": "helpdesk_search", "args": {"query": "a"}, "answer": {"ticket_ids": []}},
               {"tool": "orders_get", "args": {"order_id": "o1"}, "error": "order_unknown"}]
    assert [t["name"] for t in pipeline.unsampled(TOOLS, samples)] == ["orders_get"]


def test_agreed_layouts_join_the_samples_marked_assumed(monkeypatch):
    async def fake(models, mold, missing, samples):
        return {"orders_get": {"args": {"order_id": "o1"}, "answer": {"order": {"order_id": "o1", "items": []}}},
                "payments_refund": {"args": {}, "answer": {"ok": True}},       # not a tool that was asked for
                "helpdesk_search": {"args": {}, "answer": {}}}
    monkeypatch.setattr(stages, "assume_shapes", fake)
    samples = [{"tool": "helpdesk_search", "args": {"query": "a"}, "answer": {"ticket_ids": []}}]
    assert asyncio.run(pipeline.agree_shapes(None, {}, TOOLS, samples)) == 1
    assert samples[-1] == {"tool": "orders_get", "args": {"order_id": "o1"},
                           "answer": {"order": {"order_id": "o1", "items": []}}, "assumed": True}
    assert asyncio.run(pipeline.agree_shapes(None, {}, TOOLS, samples)) == 0     # nothing left unsampled


def _line(tool, args, response, ok=True):
    import json
    return json.dumps({"t": 1, "tool": tool, "args": args, "ok": ok,
                       "result": {"ok": True, "data": {"status": "ok", "response": response, "tool": tool}, "error": None}})


def test_layouts_an_earlier_run_saw_live_come_back_as_samples(tmp_path):
    log = tmp_path / "order-1-app.jsonl"
    log.write_text("\n".join([
        _line("orders_get", {"order_id": "O-1"}, {"order": {"total": 10}}),
        _line("orders_get", {"order_id": "O-2"}, {"order": {"total": 20, "lines": [{"price": "1.00"}] * 6}}),
        _line("orders_get", {"order_id": "O-3"}, {"order": {"total": 30}}),                 # same layout as O-1
        _line("payments_refund", {"order_id": "O-1", "amount": 5, "idempotency_key": "k"}, {"ok": True}),
        _line("helpdesk_search", {"query": "x"}, {"ticket_ids": []}),                        # found nothing: no layout
        '{"t": 1, "tool": "orders_get", "args": {}, "ok": false, "code": "order_unknown"}', "not json"]))
    got = pipeline.seen_live(log)
    assert [(x["tool"], x["args"]) for x in got] == [("orders_get", {"order_id": "O-2"}), ("orders_get", {"order_id": "O-1"}),
                                                     ("payments_refund", {"order_id": "O-1", "amount": 5})]
    assert len(got[0]["answer"]["order"]["lines"]) == 4 and all(x["seen"] for x in got)
    assert pipeline.seen_live(tmp_path / "missing.jsonl") == []


def test_a_tool_seen_live_needs_no_assumed_layout():
    known = [{"tool": "orders_get", "args": {"order_id": "O-1"}, "answer": {"order": {}}, "seen": "live systems, earlier run"}]
    assert "orders_get" not in [t["name"] for t in pipeline.unsampled(TOOLS, known)]


def test_topics_a_person_offers_each_get_a_question():
    got = pipeline.offered_topics([("declan", "Ask me about the kitchen, cutoffs or what goes in a box."),
                                   ("aoife", "Ask me about refunds, credits or invoices."),
                                   ("roisin", "We want every customer sorted the same day. Ask me about anything specific."),
                                   ("tomas", "I look after our office customers.")])
    assert got == [("declan", "kitchen"), ("declan", "cutoffs"), ("declan", "what goes in a box"),
                   ("aoife", "refunds"), ("aoife", "credits"), ("aoife", "invoices")]
