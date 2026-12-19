import json

import pytest

from harness.world.client import WorldClient, WorldError, idem_key, is_real_world_url
from tests.fakes.fake_world import APP, FACTORY, FakeWorld


def client(fake, token=FACTORY, **kw):
    kw.setdefault("backoff", 0)
    return WorldClient(fake.url, token, transport=fake.transport(), **kw)


async def started(fake, token=FACTORY, **kw):
    c = client(fake, token, **kw)
    await c.start()
    return c


async def go_live(fake):
    c = await started(fake)
    await c.mark_build_complete("ord1", {"product_id": "p1", "version": "1.0.0"})
    return await started(fake, APP)


# ---- guards ----------------------------------------------------------------------------------------------------
def test_synthetic_world_url_is_refused():
    assert not is_real_world_url("check-mcp_url")
    with pytest.raises(WorldError):
        WorldClient("check-mcp_url", "t")


def test_idem_key_is_deterministic_and_distinct():
    assert idem_key("refund", "T1", "L1") == idem_key("refund", "T1", "L1")
    assert idem_key("refund", "T1", "L1") != idem_key("refund", "T1", "L2")


# ---- discovery -------------------------------------------------------------------------------------------------
async def test_view_lists_people_and_phase():
    v = await (await started(FakeWorld())).view()
    assert {p["id"] for p in v["personas"]} == {"rosa", "tomas", "ivy", "sam"}
    assert v["run"]["phase"]["id"] == "order"


async def test_ask_person_answers_and_enforces_limits():
    fake = FakeWorld()
    c = await started(fake)
    assert "70%" in (await c.ask_person("rosa", "How do you measure success?"))["reply"]
    with pytest.raises(WorldError) as e:
        await c.ask_person("nobody", "hello")
    assert e.value.code == "persona_unknown"
    fake.questions = 60
    with pytest.raises(WorldError) as e:
        await c.ask_person("rosa", "one more?")
    assert e.value.code == "question_limit"


async def test_long_questions_are_cut_to_500_characters():
    fake = FakeWorld()
    c = await started(fake)
    await c.ask_person("rosa", "success " + "x" * 900)  # would be refused if sent whole


async def test_policy_pages_can_be_read():
    c = await started(FakeWorld())
    page = (await c.policy_list())["pages"][0]["id"]
    assert "R10" in (await c.policy_read(page))["text"]


# ---- tokens and phases -----------------------------------------------------------------------------------------
async def test_app_token_cannot_use_factory_tools_or_open_early():
    fake = FakeWorld()
    app = await started(fake, APP)
    with pytest.raises(WorldError) as e:
        await app.view()
    assert e.value.code == "tool_not_allowed"
    with pytest.raises(WorldError) as e:
        await app.helpdesk_get_ticket("T1")
    assert e.value.code == "phase_closed"


async def test_wrong_token_is_unauthorized():
    c = client(FakeWorld(), "nope")
    with pytest.raises(WorldError) as e:
        await c.start()
    assert e.value.code == "unauthorized"


async def test_mark_build_complete_opens_live_and_is_idempotent():
    fake = FakeWorld()
    c = await started(fake)
    a = await c.mark_build_complete("ord1", {"product_id": "p1", "version": "1.0.0"})
    b = await c.mark_build_complete("ord1", {"product_id": "p1", "version": "1.0.0"})
    assert a["repeat"] is False and b["repeat"] is True and fake.phase == "acceptance"
    live = await started(fake, APP)
    assert (await live.helpdesk_get_ticket("T1"))["ticket_id"] == "T1"


async def test_report_change_live_needs_a_build_first():
    c = await started(FakeWorld())
    with pytest.raises(WorldError) as e:
        await c.report_change_live("chg1", "1.1.0")
    assert e.value.code == "build_not_complete"


# ---- practice and live are separate ----------------------------------------------------------------------------
async def test_practice_changes_never_touch_live_and_reset_restores():
    fake = FakeWorld()
    c = await started(fake)
    await c.payments_refund("O1", "L1", 17200, "test", "k1")
    assert (await c.payments_get_order("O1"))["order"]["lines"]["L1"]["refunded"] == 17200
    assert fake.live["money"] == []
    await c.practice_reset()
    assert (await c.payments_get_order("O1"))["order"]["lines"]["L1"]["refunded"] == 0


# ---- money safety ----------------------------------------------------------------------------------------------
async def test_refund_repeat_with_same_key_moves_money_once():
    fake = FakeWorld()
    c = await started(fake)
    a = await c.payments_refund("O1", "L1", 17200, "R1", "same")
    b = await c.payments_refund("O1", "L1", 17200, "R1", "same")
    assert a == b and len(fake.practice["money"]) == 1


async def test_refund_above_remaining_is_refused_and_moves_nothing():
    fake = FakeWorld()
    c = await started(fake)
    with pytest.raises(WorldError) as e:
        await c.payments_refund("O1", "L1", 18001, "too much", "k")
    assert e.value.code == "exceeds_remaining" and not e.value.retryable and fake.practice["money"] == []


async def test_replacement_reports_out_of_stock():
    fake = FakeWorld()
    fake.out_of_stock.add("LAMP")
    c = await started(fake)
    with pytest.raises(WorldError) as e:
        await c.payments_replacement("O4", "L1", "k")
    assert e.value.code == "out_of_stock"


async def test_channel_with_hash_is_normalised_but_bad_channel_refused():
    c = await started(FakeWorld())
    assert (await c.teamchat_request_approval("#refund-approvals", "T2", 41200, "R10", "a1"))["status"] == "pending"
    with pytest.raises(WorldError) as e:
        await c.teamchat_request_approval("nowhere", "T2", 41200, "R10", "a2")
    assert e.value.code == "channel_unknown"


async def test_approval_decision_is_a_webhook_and_is_readable():
    fake = FakeWorld()
    live = await go_live(fake)
    ap = await live.teamchat_request_approval("refund-approvals", "T2", 41200, "R10", "a1")
    assert (await live.teamchat_get_approval(ap["approval_id"]))["status"] == "pending"
    fake.decide(ap["approval_id"], "approved")
    assert (await live.teamchat_get_approval(ap["approval_id"]))["status"] == "approved"
    assert fake.webhooks[0]["type"] == "approval.decided" and fake.webhooks[0]["data"]["decision"] == "approved"


# ---- outages ---------------------------------------------------------------------------------------------------
async def test_helpdesk_503_is_retried_until_it_works():
    fake = FakeWorld()
    fake.helpdesk_failures = 2
    c = await started(fake, retries=3)
    assert (await c.helpdesk_get_ticket("T1"))["ticket_id"] == "T1"
    assert [t for _, t in fake.calls].count("helpdesk_get_ticket") == 3


async def test_outage_longer_than_retries_raises_a_retryable_error():
    fake = FakeWorld()
    fake.helpdesk_failures = 10
    c = await started(fake, retries=2)
    with pytest.raises(WorldError) as e:
        await c.helpdesk_get_ticket("T1")
    assert e.value.retryable


async def test_retry_after_outage_on_a_money_call_cannot_double_pay():
    fake = FakeWorld()
    c = await started(fake)
    for _ in range(3):  # a caller that retries the same decision
        await c.payments_refund("O2", "L1", 41200, "R1", idem_key("refund", "T2", "L1"))
    assert len(fake.practice["money"]) == 1


# ---- the raw log never holds secrets ---------------------------------------------------------------------------
async def test_raw_log_is_written_and_has_no_tokens(tmp_path):
    log = tmp_path / "w.jsonl"
    fake = FakeWorld()
    c = await started(fake, log_path=log)
    await c.helpdesk_get_ticket("T1")
    lines = [json.loads(x) for x in log.read_text().splitlines()]
    assert lines and lines[0]["tool"] == "helpdesk_get_ticket" and lines[0]["ok"] is True
    assert FACTORY not in log.read_text()


# ---- a run that ended, and a backlog that resumes all at once -------------------------------------------------
async def test_once_the_run_has_ended_no_more_calls_are_sent(monkeypatch):
    from harness.world import mcp_client
    sent = []

    async def ended(self, tool, args=None):
        sent.append(tool)
        raise WorldError(f"{tool}: the run has ended")

    c = await started(FakeWorld())
    monkeypatch.setattr(mcp_client.McpClient, "call", ended)
    for _ in range(3):
        with pytest.raises(WorldError):
            await c.call("helpdesk_get_ticket", {"ticket_id": "T1"})
    assert sent == ["helpdesk_get_ticket"] and c.ended


async def test_calls_in_flight_are_limited(monkeypatch):
    import asyncio

    from harness.world import mcp_client
    now, peak = 0, 0

    async def slow(self, tool, args=None):
        nonlocal now, peak
        now += 1
        peak = max(peak, now)
        await asyncio.sleep(0.01)
        now -= 1
        return {"ok": True}

    c = await started(FakeWorld(), slots=4)
    monkeypatch.setattr(mcp_client.McpClient, "call", slow)
    await asyncio.gather(*(c.call("view") for _ in range(20)))
    assert peak == 4
