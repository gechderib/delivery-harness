"""The world's answer envelope, exactly as seen on the first real contract-check run (records/world_log)."""
import pytest

from harness.world.client import WorldError, unwrap

TICKET = {"ok": True, "data": {"status": "ok", "replayed": False, "response": {
    "merged_into": "", "replies": 0, "text": "Please refund order CKO-1, 10.00.",
    "ticket": {"id": "CK-1", "customer": "cust-cko-1", "order_id": "CKO-1", "channel": "email", "kind": "message",
               "text": "Please refund order CKO-1, 10.00.", "status": "open"}, "ticket_id": "CK-1"},
    "tool": "helpdesk_get_ticket"}, "error": None, "grade": None}
ASK = {"ok": True, "data": {"persona_id": "sam", "reply": "At 09:00: The test shop gets a handful of orders a day."},
       "error": None, "grade": None}


def test_a_service_answer_is_unwrapped_to_its_response():
    t = unwrap("helpdesk_get_ticket", TICKET)
    assert t["text"].startswith("Please refund") and t["ticket"]["customer"] == "cust-cko-1" and t["merged_into"] == ""


def test_a_factory_answer_is_unwrapped_to_its_data():
    assert unwrap("ask_person", ASK)["reply"].endswith("orders a day.")


def test_an_answer_without_an_envelope_is_left_alone():
    assert unwrap("x", {"order_id": "O1", "lines": []}) == {"order_id": "O1", "lines": []}


@pytest.mark.parametrize("out,code,retry", [
    ({"ok": False, "data": None, "error": {"code": "out_of_stock", "message": "none left"}}, "out_of_stock", False),
    ({"ok": True, "data": {"status": "error", "tool": "payments_refund",
                           "response": {"code": "exceeds_remaining", "message": "too much"}}, "error": None},
     "exceeds_remaining", False),
    ({"ok": True, "data": {"status": "unavailable", "tool": "helpdesk_get_ticket", "response": None}, "error": None},
     "unavailable", True),
    ({"ok": False, "data": None, "error": "service_unavailable"}, "service_unavailable", True),
])
def test_a_wrapped_failure_becomes_an_error_with_the_worlds_code(out, code, retry):
    with pytest.raises(WorldError) as e:
        unwrap("tool", out)
    assert e.value.code == code and e.value.retryable is retry
