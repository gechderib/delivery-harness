"""Agents ask for a difficulty; the router turns it into a model. Easy work must not reach the strong model."""
import json

import httpx

from harness.config import Settings
from harness.factory.agents import AGENTS, EASY, HARD, MEDIUM, REVIEW, escalate, roster
from harness.factory.llm import Models, Provider, parse_routes

ROUTES = "easy=small;medium=mid;hard=big;review=other-big"


def _models(asked: list) -> Models:
    def handler(req: httpx.Request) -> httpx.Response:
        asked.append(json.loads(req.content)["model"])
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}],
                                         "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 40}})
    return Models(Provider("gemini", "http://m/v1", "k"), parse_routes(ROUTES), transport=httpx.MockTransport(handler))


async def test_each_agent_is_routed_by_its_difficulty():
    asked = []
    m = _models(asked)
    for name in ("explorer", "reader", "interviewer", "fixer", "analyst", "builder", "examiner", "referee"):
        await m.chat([{"role": "user", "content": "x"}], agent=name)
    assert asked == ["small", "small", "mid", "mid", "big", "big", "other-big", "other-big"]
    assert [(e["agent"], e["tier"], e["stage"]) for e in m.log][:3] == [
        ("explorer", EASY, "explore"), ("reader", EASY, "deliver"), ("interviewer", MEDIUM, "discover")]
    assert m.log[0]["tokens_out"] == 30          # thinking is billed as output: total minus prompt


async def test_an_escalated_fixer_gets_the_hard_model():
    asked = []
    m = _models(asked)
    await m.chat([{"role": "user", "content": "x"}], agent="fixer")
    await m.chat([{"role": "user", "content": "x"}], agent="fixer", tier=escalate(AGENTS["fixer"].difficulty))
    assert asked == ["mid", "big"] and escalate(HARD) == HARD and escalate(REVIEW) == REVIEW and escalate(EASY) == MEDIUM


def test_the_examiner_does_not_start_on_the_builders_model():
    r = parse_routes(Settings(_env_file=None).model_routes)
    assert r[REVIEW][0] != r[HARD][0] and r[EASY][0] not in (r[HARD][0], r[REVIEW][0])
    team = {a["agent"]: a for a in roster(r)}
    assert team["builder"]["models"][0] != team["examiner"]["models"][0] and len(team) == 8


def test_old_route_names_and_missing_difficulties_still_work():
    r = parse_routes("strong=a;examiner=b;cheap=c")
    assert (r[HARD], r[REVIEW], r[EASY], r[MEDIUM]) == (["a"], ["b"], ["c"], ["a"])


async def test_the_token_budget_stops_the_run():
    import pytest

    from harness.factory.llm import BudgetExceeded
    m = _models([])
    m.token_budget = 50
    await m.chat([{"role": "user", "content": "x"}], agent="builder")
    await m.chat([{"role": "user", "content": "x"}], agent="builder")
    with pytest.raises(BudgetExceeded):
        await m.chat([{"role": "user", "content": "x"}], agent="builder")
