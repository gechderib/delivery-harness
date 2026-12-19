"""OpenRouter beside the main provider: "or:<model>" entries go to it, with its own cap, and the route moves on
when the cap is spent, the credit is gone, or no key is set."""
import json
import types

import httpx

from harness.factory.llm import OPENROUTER, Models, Provider, parse_routes, second_from

ROUTES = "review=or:anthropic/claude-sonnet-5.5,gemini-pro;hard=gemini-hard;easy=gemini-lite"
MSG = [{"role": "user", "content": "x"}]


def world(seen, openrouter_status=200, cost=0.3):
    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        seen.append((req.url.host, body["model"], req.headers["authorization"], body.get("usage")))
        if req.url.host == "openrouter.ai":
            if openrouter_status != 200:
                return httpx.Response(openrouter_status, json={"error": {"message": "no credit"}})
            return httpx.Response(200, json={"choices": [{"message": {"content": "hi"}}],
                                             "usage": {"prompt_tokens": 10, "completion_tokens": 5, "cost": cost}})
        return httpx.Response(200, json={"choices": [{"message": {"content": "hi"}}], "usage": {"prompt_tokens": 3, "completion_tokens": 1}})
    return httpx.MockTransport(handler)


def models(seen, second=Provider("openrouter", OPENROUTER, "or-key", 0.5), **kw):
    return Models(Provider("gemini", "http://gemini/v1", "g-key"), parse_routes(ROUTES), transport=world(seen, **kw), second=second)


async def test_an_or_entry_goes_to_openrouter_with_its_own_key_and_its_billed_cost():
    seen = []
    m = models(seen)
    r = await m.chat(MSG, agent="examiner")
    assert seen == [("openrouter.ai", "anthropic/claude-sonnet-5.5", "Bearer or-key", {"include": True})]
    assert (r.provider, r.model, r.cost_usd) == ("openrouter", "or:anthropic/claude-sonnet-5.5", 0.3)
    await m.chat(MSG, agent="builder")                       # other tiers stay on the main provider
    assert seen[-1][:3] == ("gemini", "gemini-hard", "Bearer g-key") and m.second_spent == 0.3


async def test_when_the_cap_for_the_order_is_spent_the_route_moves_on_and_says_why():
    seen = []
    m = models(seen)
    await m.chat(MSG, agent="examiner")
    await m.chat(MSG, agent="examiner")                      # 0.6 spent of 0.5
    r = await m.chat(MSG, agent="examiner")
    assert [s[1] for s in seen] == ["anthropic/claude-sonnet-5.5"] * 2 + ["gemini-pro"] and r.provider == "gemini"
    assert "cap of $0.50" in m.routing_events[-1]["reason"]


async def test_a_refused_key_or_spent_credit_does_not_stop_the_build():
    for status in (401, 402):
        seen = []
        m = models(seen, openrouter_status=status)
        assert (await m.chat(MSG, agent="examiner")).model == "gemini-pro"
        await m.chat(MSG, agent="examiner")
        assert [s[0] for s in seen] == ["openrouter.ai", "gemini", "gemini"]      # not asked again this hour


async def test_without_a_key_the_or_entries_are_dropped():
    seen = []
    m = models(seen, second=None)
    assert m.routes["review"] == ["gemini-pro"]
    assert second_from(types.SimpleNamespace(openrouter_api_key="")) is None
    p = second_from(types.SimpleNamespace(openrouter_api_key="k", openrouter_order_usd=0.5))
    assert (p.name, p.base_url, p.budget_usd) == ("openrouter", OPENROUTER, 0.5)


async def test_calls_side_by_side_cannot_all_slip_under_the_cap():
    import asyncio
    seen = []
    m = models(seen, second=Provider("openrouter", OPENROUTER, "or-key", 0.5), cost=0.3)
    await m.chat(MSG, agent="examiner")                      # 0.3 spent: one more call of that size reaches the cap
    await asyncio.gather(*[m.chat(MSG, agent="examiner") for _ in range(6)])
    assert [s[0] for s in seen].count("openrouter.ai") == 2 and m.second_spent == 0.6 and m._second_held == 0


async def test_a_part_is_kept_for_reading_tickets_while_the_app_serves():
    seen = []
    routes = "review=or:big,gemini-pro;easy=or:small,gemini-lite"
    m = Models(Provider("gemini", "http://gemini/v1", "g-key"), parse_routes(routes), transport=world(seen, cost=0.5),
               second=Provider("openrouter", OPENROUTER, "or-key", 0.5, 0.25))
    await m.chat(MSG, agent="examiner")                      # the build spends its whole cap
    assert (await m.chat(MSG, agent="reader", stage="evaluate")).provider == "gemini"
    assert (await m.chat(MSG, agent="reader", stage="deliver")).provider == "openrouter"
    p = second_from(types.SimpleNamespace(openrouter_api_key="k", openrouter_order_usd=0.5, openrouter_live_usd=0.25))
    assert (p.budget_usd, p.live_usd) == (0.5, 0.25)
