"""The casebook: an earlier run's cases with the client's verdicts, the questions worth asking again, the yes/no
fields worth asking about, and a refused "#channel" tried again without the hash."""
import asyncio
import json

import pytest

from harness.factory import casebook, pipeline, stages
from harness.live import sdk

DEBRIEF = "Axis\tCase\tDelivery\tWhy\noutcome_correctness\tK-2\tmsg_1\twrong outcome\nexactly_once\tK-2\tmsg_1\tduplicate side effect\n" \
          "availability\tR-1\tmsg_2\tendpoint timeout\nchange\tK-3\tmsg_3\twrong outcome\ndiscovery\trequirement 2\t–\tnot disclosed\n"


def call(t, tool, args, response=None, error=None):
    ok = error is None
    return json.dumps({"t": t, "tool": tool, "args": args, "ok": ok, "error": error,
                       "result": {"ok": True, "data": {"status": "ok", "response": response}} if ok else None})


@pytest.fixture
def run(tmp_path):
    at = "2026-12-18T12:00:00+00:00"
    t = 1797595200.0 + 10
    (tmp_path / "d.jsonl").write_text("\n".join(json.dumps(d) for d in [
        {"at": at, "request_id": "K-1", "ticket_id": "K-1", "kind": "ticket.created", "status": "handled", "summary": "refunded"},
        {"at": at, "request_id": "K-2", "ticket_id": "K-2", "kind": "ticket.created", "status": "handled", "summary": "refunded"},
        {"at": at, "request_id": "K-3", "ticket_id": "K-3", "kind": "ticket.created", "status": "handled", "summary": "credited"},
        {"at": at, "request_id": "R-1", "ticket_id": "R-1", "kind": "ticket.created", "status": "deferred", "summary": "still processing"}]))
    rows = [call(1.0, "desk_get", {"ticket_id": "K-1"}, {"text": "old run", "order_id": "O-9"})]   # before this run
    for n, (soup, amount) in enumerate([("meal", 1250), ("soup", 1250), ("fish", 1400)], 1):
        rows += [call(t, "desk_get", {"ticket_id": f"K-{n}"}, {"text": f"missing {soup} in O-{n}", "order_id": f"O-{n}"}),
                 call(t, "orders_get", {"order_id": f"O-{n}"}, {"lines": [{"item": soup, "price": "8.00"}]}),
                 call(t, "pay_refund", {"order_id": f"O-{n}", "amount": amount, "idempotency_key": "x"}, {"ok": True})]
    rows += [call(t, "pay_refund", {"order_id": "O-2", "amount": 1250, "idempotency_key": "x"}, {"ok": True}),
             call(t, "chat_ask", {"channel": "#desk", "subject": "K-1", "idempotency_key": "x"}, {"error": "channel_unknown"})]
    (tmp_path / "w.jsonl").write_text("\n".join(rows))
    return casebook.build(tmp_path / "d.jsonl", tmp_path / "w.jsonl", casebook.verdicts(DEBRIEF))


def test_verdicts_are_read_from_the_debrief_tables():
    v = casebook.verdicts(DEBRIEF)
    assert v["K-2"] == ["outcome_correctness: wrong outcome", "exactly_once: duplicate side effect"]
    assert "Case" not in v and v["requirement 2"] == ["discovery: not disclosed"]


def test_a_case_joins_the_request_its_records_what_was_done_and_the_verdict(run):
    by = {c["case"]: c for c in run}
    k2 = by["K-2"]
    assert k2["request"]["desk_get"]["text"] == "missing soup in O-2"
    assert list(k2["records"].values()) == [{"lines": [{"item": "soup", "price": "8.00"}]}]
    assert k2["earlier_app_did"] == [{"tool": "pay_refund", "args": {"order_id": "O-2", "amount": 1250}, "done": 2,
                                      "note": "carried out more than once"}]
    assert by["K-1"]["request"]["desk_get"]["text"] == "missing meal in O-1"          # not the earlier run's answer
    assert {"tool": "chat_ask", "args": {"channel": "#desk", "subject": "K-1"}, "refused": "chat_ask: channel_unknown"} in by["K-1"]["earlier_app_did"]
    assert by["K-1"]["client_verdict"] == ["graded, not marked wrong"] and by["R-1"]["request"] == {}


def test_only_what_was_done_wrong_under_the_first_rules_counts_as_wrong(run):
    by = {c["case"]: c for c in run}
    assert casebook._wrong(by["K-2"]) and not casebook._wrong(by["K-1"])
    assert not casebook._wrong(by["K-3"])                      # graded against a change order
    assert not casebook._wrong(by["R-1"])                      # a late reply
    picked = casebook.pick(run)
    assert [c["case"] for c in picked] == ["K-2", "K-1", "K-3"]      # wrong first; the unread case is left out


def test_the_casebook_is_saved_per_order_and_reaches_the_three_agents(run, tmp_path):
    casebook.save("order-1", "shop-aaaa", run, tmp_path)
    cases = casebook.load("order-1", tmp_path)
    assert [c["case"] for c in cases][0] == "K-2" and casebook.load("order-2", tmp_path) == []
    text = stages._cases({"cases": cases})
    assert "missing soup in O-2" in text and "duplicate side effect" in text and "never rules" in text
    assert stages._cases({}) == "" and "missing soup" in stages._build_brief({"cases": cases}, [], [])


def test_questions_an_earlier_mold_cited_are_asked_again(tmp_path):
    (tmp_path / "shop-aaaa.v1.json").write_text(json.dumps({
        "rules": [{"id": "R1", "source": "confirmed:ann:dups"}, {"id": "R2", "source": "default"}, {"id": "R3", "source": "confirmed:ann:dups2"}],
        "params": {"limit": {"value": 1, "source": "confirmed:bob:limit"}}}))
    (tmp_path / "shop-aaaa.jsonl").write_text("\n".join(json.dumps(q) for q in [
        {"key": "dups", "persona": "ann", "question": "Duplicates?", "answer": "Merge and act once."},
        {"key": "dups2", "persona": "ann", "question": "Twice?", "answer": "Merge and act once."},
        {"key": "limit", "persona": "bob", "question": "Limit?", "answer": "300."},
        {"key": "chat", "persona": "bob", "question": "Hello?", "answer": "Busy week."}]))
    got = pipeline.asked_before("shop-bbbb", tmp_path, tmp_path)
    assert got == [{"key": "again_dups", "persona": "ann", "question": "Duplicates?"},
                   {"key": "again_limit", "persona": "bob", "question": "Limit?"}]
    assert pipeline.asked_before("shop-aaaa", tmp_path, tmp_path) == []          # never from its own run
    assert pipeline.asked_before("other-bbbb", tmp_path, tmp_path) == []         # never from another client


def test_yes_no_fields_of_the_records_are_found():
    samples = [{"tool": "orders_get", "answer": {"ok": True, "order": {"final_sale": False, "gift": True, "total": 5}}},
               {"tool": "orders_get", "answer": {"order": {"final_sale": True}}}, {"tool": "x", "error": "nope"}]
    assert pipeline.flag_fields(samples) == ["final_sale", "gift"]


def test_a_refused_hash_channel_is_tried_once_without_the_hash():
    calls = []

    class World:
        async def call(self, tool, args):
            calls.append(dict(args))
            if str(args.get("channel", "")).startswith("#"):
                raise sdk.Refused("channel_unknown")
            return {"approval_id": "ap_1", "status": "pending"}

    rec = sdk.new_record("ticket.created", {"ticket_id": "T1"}, "2026-03-09T09:00:00Z", "1.0.0")

    async def save(r):
        pass
    c = sdk.Ctx(world=World(), record=rec, subject="ticket:T1", params={}, guards={}, mutating=None, save=save, models=None)
    c._call = World().call
    assert asyncio.run(c.act("ask", "chat_ask", channel="#desk", amount=5))["approval_id"] == "ap_1"
    assert [a["channel"] for a in calls] == ["#desk", "desk"] and calls[0]["idempotency_key"] != calls[1]["idempotency_key"]
    with pytest.raises(sdk.Refused):          # another refusal is not retried
        async def no(tool, args):
            raise sdk.Refused("order_unknown")
        c._call = no
        asyncio.run(c.act("ask2", "chat_ask", channel="#desk"))
