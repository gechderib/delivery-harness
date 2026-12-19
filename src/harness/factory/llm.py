"""Model access for every stage: routing, fallback, metering, and the budget kill switch.

Two coding harnesses are registered:
  stage-loop        direct calls to a model API (below). Works everywhere, including the sandbox.
  antigravity-cli   the `agy` command, signed in on this machine. A route entry "agy:<model>" uses it. Stronger
                    models than our free API key gives, but only where the CLI is installed and signed in; where
                    it is not, such entries are dropped from the routes and the API models take over.

The API speaks one wire protocol (OpenAI chat completions), from three possible sources, in this order:
  1. the order's `model_gateway` (Sim Hours' metered service: it measures our cost per delivery itself)
  2. SIMHOURS_MODEL_OPENAI_BASE_URL / SIMHOURS_MODEL_API_KEY (the sandbox run)
  3. Gemini's OpenAI-compatible endpoint with GEMINI_API_KEY (our own machine)

A second provider can work beside the first: OpenRouter, with OPENROUTER_API_KEY. A route entry "or:<model>" goes
to it, so one route can name models of both ("review=or:anthropic/claude-sonnet-5.5,gemini-3.1-pro-preview"). It
has its own dollar cap per order (OPENROUTER_ORDER_USD); when the cap is reached, or OpenRouter refuses, the route
moves on to its next entry and the change is recorded like any other. Its cost is the figure OpenRouter bills.

A ROUTE is an ordered list of models for one tier ("strong" for building and examining, "cheap" for reading text
at run time). When a model refuses (quota, overload, retired), the next one is tried and the change is recorded
with its reason: those records are the routing changes RESULTS.md reports.

Cost is what the provider bills: tokens x the configured price per million. Prices default to 0 (the free tier
bills nothing); set MODEL_PRICES to get dollar figures. Tokens are always recorded exactly as the provider
reported them, so no figure here is estimated."""
import asyncio
import json
import logging
import os
import pathlib
import re
import shutil
import time
from dataclasses import dataclass, field

import httpx

from harness.factory.agents import AGENTS

log = logging.getLogger("harness.llm")
GEMINI_OPENAI = "https://generativelanguage.googleapis.com/v1beta/openai"
SKIP_STATUS = {400, 404, 408, 409, 429, 500, 502, 503, 504, 529}  # this model cannot answer now: try the next


class BudgetExceeded(Exception):
    """The run's model budget is spent. The kill switch: no further model call is made for this run."""


class ModelError(Exception):
    pass


@dataclass
class Provider:
    name: str
    base_url: str
    api_key: str
    budget_usd: float | None = None
    live_usd: float = 0.0     # kept apart from the build's cap, for reading tickets while the app serves


@dataclass
class Reply:
    text: str
    model: str
    provider: str
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    seconds: float = 0.0
    tried: list = field(default_factory=list)  # [(model, reason)] for models skipped before this one answered

    def json(self):
        return parse_json(self.text)


def parse_json(text: str):
    """Models wrap JSON in prose or code fences often enough that we never trust the raw text."""
    t = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if m:
        t = m.group(1).strip()
    try:
        return json.loads(t)
    except ValueError:
        pass
    start = min([i for i in (t.find("{"), t.find("[")) if i >= 0], default=-1)
    end = max(t.rfind("}"), t.rfind("]"))
    if start < 0 or end <= start:
        raise ModelError("the model did not return JSON")
    try:
        return json.loads(t[start:end + 1])
    except ValueError as e:
        raise ModelError(f"the model returned broken JSON: {e}")


def parse_code(text: str) -> str:
    """The Python source out of a reply (the largest fenced block, or the whole text)."""
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, re.S)
    if not blocks:
        cut = re.search(r"```(?:python|py)?\s*\n(.*)", text, re.S)   # an answer cut off before its closing fence
        blocks = [cut.group(1)] if cut else [text]
    code = max(blocks, key=len).strip() + "\n"
    if "def " not in code:
        raise ModelError("the model did not return a Python file")
    return code


def parse_prices(spec: str) -> dict:
    """'model=in/out,model=in/out' in US dollars per million tokens."""
    out = {}
    for part in filter(None, (p.strip() for p in (spec or "").split(","))):
        name, _, rest = part.partition("=")
        a, _, b = rest.partition("/")
        try:
            out[name.strip()] = (float(a), float(b or a))
        except ValueError:
            log.warning("ignored model price %r", part)
    return out


OLD_NAMES = {"cheap": "easy", "strong": "hard", "examiner": "review"}   # the names routes had before agents


def parse_routes(spec: str) -> dict:
    """'hard=a,b;easy=c' -> {'hard': ['a','b'], 'easy': ['c'], ...}. A difficulty with no route of its own
    borrows one: medium from hard, review from hard, easy from medium (see factory/agents.py)."""
    out = {}
    for part in filter(None, (p.strip() for p in (spec or "").split(";"))):
        tier, _, models = part.partition("=")
        tier = OLD_NAMES.get(tier.strip(), tier.strip())
        out[tier] = [m.strip() for m in models.split(",") if m.strip()]
    for tier, lend in (("hard", "medium"), ("medium", "hard"), ("review", "hard"), ("easy", "medium")):
        if not out.get(tier) and out.get(lend):
            out[tier] = list(out[lend])
    return out


def provider_from(settings, gateway: dict | None = None, env=os.environ) -> Provider | None:
    """Where model calls go for this order (see the module text for the order of preference)."""
    g = gateway if isinstance(gateway, dict) else {}
    url = g.get("openai_base_url") or g.get("base_url") or g.get("url")
    key = g.get("api_key") or g.get("key") or g.get("token")
    if url and key:
        return Provider("simhours-gateway", str(url).rstrip("/"), str(key), _num(g.get("budget_usd")))
    url, key = env.get("SIMHOURS_MODEL_OPENAI_BASE_URL"), env.get("SIMHOURS_MODEL_API_KEY")
    if url and key:
        return Provider("simhours-sandbox", url.rstrip("/"), key, _num(env.get("SIMHOURS_BUDGET_USD")))
    if getattr(settings, "model_base_url", "") and getattr(settings, "model_api_key", ""):
        return Provider("own-key", settings.model_base_url.rstrip("/"), settings.model_api_key)
    if settings.gemini_api_key:
        return Provider("gemini", GEMINI_OPENAI, settings.gemini_api_key)
    return None


def second_from(settings) -> Provider | None:
    """OpenRouter beside the main provider, when its key is set."""
    key = getattr(settings, "openrouter_api_key", "")
    return Provider("openrouter", OPENROUTER, key, getattr(settings, "openrouter_order_usd", None),
                    float(getattr(settings, "openrouter_live_usd", 0.0) or 0.0)) if key else None


def _num(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


AGY = "agy:"
OR = "or:"
OPENROUTER = "https://openrouter.ai/api/v1"
# Thinking is billed as output and shares the answer's length limit. Easy work gets little of it.
EFFORT = {"easy": "low", "medium": "low", "hard": "medium", "review": "medium"}
# Words in a model's name, best first. Used only on a provider whose models we did not choose (fit_routes).
STRONG_WORDS = ("opus", "sonnet", "gpt-5", "pro", "o3", "o4", "gpt-4.1", "gpt-4o", "large", "flash", "haiku", "mini")
CHEAP_WORDS = ("haiku", "flash-lite", "nano", "mini", "flash", "lite", "small", "sonnet")
NOT_CHAT = ("embed", "whisper", "tts", "image", "audio", "moderation", "rerank", "dall", "realtime", "vision-only")


def rank_models(offered: list[str], tier: str) -> list[str]:
    """The provider's chat models, the most suitable for the tier first. Names it gives no hint for keep
    the provider's own order at the end."""
    words = CHEAP_WORDS if tier == "easy" else STRONG_WORDS
    chat = [m for m in offered if m and not any(w in m.lower() for w in NOT_CHAT)]

    def score(m: str) -> tuple:
        low = m.lower()
        hit = next((i for i, w in enumerate(words) if w in low), len(words))
        if tier != "easy" and any(w in low for w in ("mini", "nano", "lite")) and hit < words.index("flash"):
            hit = words.index("flash")          # "gpt-5-mini" is not the strong choice
        return (hit, chat.index(m))
    return sorted(chat, key=score)


async def agy_chat(model: str, messages: list[dict], workdir: str, timeout: float) -> dict:
    """One prompt through the Antigravity CLI in print mode. It is an agent with tools, so it runs in an empty
    scratch folder with its terminal sandbox on, and only its text answer is used."""
    scratch = pathlib.Path(workdir) / "agy-scratch"
    scratch.mkdir(parents=True, exist_ok=True)
    prompt = ("Answer in text only. Do not use tools, do not read or write files, do not ask questions.\n\n"
              + "\n\n".join(f"[{m['role'].upper()}]\n{m['content']}" for m in messages))
    proc = await asyncio.create_subprocess_exec(
        "agy", "--print", prompt, "--model", model, "--output-format", "json", "--sandbox",
        "--print-timeout", f"{int(timeout)}s", cwd=str(scratch),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout + 20)
    except asyncio.TimeoutError:
        proc.kill()
        raise ModelError(f"no answer in {timeout:.0f}s")
    try:
        data = json.loads(out.decode(errors="replace").strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise ModelError((err.decode(errors="replace") or out.decode(errors="replace")).strip()[-160:] or "no output")
    if data.get("status") != "SUCCESS" or not str(data.get("response") or "").strip():
        raise ModelError(str(data.get("error") or data.get("status") or "no answer")[:160])
    return data


CLAUDE = "claude:"
_claude_slots = asyncio.Semaphore(6)     # the CLI is one person's subscription: a few calls at a time, not a burst


async def claude_chat(model: str, messages: list[dict], workdir: str, timeout: float) -> dict:
    """One prompt through the Claude Code CLI in print mode, signed in on this machine. It runs in an empty scratch
    folder with no tools, no MCP servers, no settings and no saved session: only its text answer is used."""
    scratch = pathlib.Path(workdir) / "claude-scratch"
    scratch.mkdir(parents=True, exist_ok=True)
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system") or "Answer the request."
    prompt = "\n\n".join(m["content"] if m["role"] == "user" else f"[{m['role'].upper()}]\n{m['content']}"
                         for m in messages if m["role"] != "system")
    async with _claude_slots:
        proc = await asyncio.create_subprocess_exec(
            "claude", "-p", "--model", model, "--output-format", "json", "--tools", "", "--strict-mcp-config",
            "--disable-slash-commands", "--no-session-persistence", "--setting-sources", "",
            "--system-prompt", system + "\n\nAnswer in text only, complete, with nothing before or after it.",
            cwd=str(scratch), stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            out, err = await asyncio.wait_for(proc.communicate(prompt.encode()), timeout + 20)
        except asyncio.TimeoutError:
            proc.kill()
            raise ModelError(f"no answer in {timeout:.0f}s")
    try:
        data = json.loads(out.decode(errors="replace").strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise ModelError((err.decode(errors="replace") or out.decode(errors="replace")).strip()[-160:] or "no output")
    if not isinstance(data, dict) or data.get("is_error") or not str(data.get("result") or "").strip():
        raise ModelError(str((data.get("result") if isinstance(data, dict) else "") or "no answer")[:160])
    return data


class Models:
    """One per order. `on_call(reply, stage)` is told about every answered call (the ledger listens)."""

    def __init__(self, provider: Provider | None, routes: dict, prices: dict | None = None,
                 budget_usd: float = 5.0, transport: httpx.AsyncBaseTransport | None = None, timeout: float = 180,
                 workdir: str = "workdir", token_budget: int = 0, second: Provider | None = None):
        self.token_budget = token_budget       # a second kill switch that needs no prices
        self.agy = shutil.which("agy") is not None and transport is None
        if not self.agy:  # the CLI is not on this machine (the sandbox, a container): its entries cannot be used
            routes = {t: [m for m in ms if not m.startswith(AGY)] for t, ms in routes.items()}
        self.claude = shutil.which("claude") is not None and transport is None
        if not self.claude:
            routes = {t: [m for m in ms if not m.startswith(CLAUDE)] for t, ms in routes.items()}
        if second is None:  # no OpenRouter key: its entries cannot be used, the rest of each route stands
            routes = {t: [m for m in ms if not m.startswith(OR)] for t, ms in routes.items()}
        self.second, self.second_spent = second, 0.0
        self._second_held, self._second_calls = 0.0, 0   # money of calls still in the air, and calls answered
        self.provider, self.routes, self.prices, self.workdir = provider, routes, prices or {}, workdir
        self.budget_usd = min(budget_usd, provider.budget_usd) if provider and provider.budget_usd else budget_usd
        self.spent_usd, self.calls, self.tokens_in, self.tokens_out = 0.0, 0, 0, 0
        self.routing_events: list[dict] = []   # every time a route moved off its first choice, and why
        self.log: list[dict] = []              # one entry per answered call; the ledger sums slices of it
        self.no_wait = transport is not None   # tests: never sleep between rounds
        self.killed = False
        self._cool: dict[str, float] = {}      # model -> time before which it is not tried again
        self._fitted = False
        self.timeout = timeout
        self._http = httpx.AsyncClient(transport=transport, timeout=timeout) if provider or second else None

    @property
    def available(self) -> bool:
        return (self.provider is not None or self.second is not None or self.agy or self.claude) and not self.killed

    def kill(self) -> None:
        self.killed = True

    async def fit_routes(self) -> None:
        """Once per order, on a provider that is not ours (the sandbox's model service, an order's gateway): our
        routes name the models of our own key, which that provider may not have. Keep the entries it does offer;
        for a tier left empty, choose from its list (rank_models). The choice is recorded as a routing event."""
        if self._fitted or self.provider is None or self.provider.name == "gemini":
            return
        self._fitted = True
        offered = await self.discover_models()
        if not offered:
            return
        for tier, route in list(self.routes.items()):
            keep = [m for m in route if m in offered or m.startswith((AGY, OR, CLAUDE))]
            if keep:
                self.routes[tier] = keep
                continue
            ranked = rank_models(offered, tier)
            if tier == "review" and len(ranked) > 1 and ranked[0] == (self.routes.get("hard") or [""])[0]:
                ranked = ranked[1:] + ranked[:1]     # a second opinion: not the builder's first choice
            if tier == "medium" and len(ranked) > 2:
                ranked = ranked[1:] + ranked[:1]     # the next one down from the strongest
            self.routes[tier] = ranked[:3]
            self.routing_events.append({"t": time.time(), "stage": "routing", "tier": tier,
                                        "from": route[0] if route else "", "to": ranked[0] if ranked else "",
                                        "reason": f"{self.provider.name} does not offer the configured models; "
                                                  f"chosen from its list of {len(offered)}"})
            log.info("route %s on %s: %s", tier, self.provider.name, self.routes[tier])

    async def discover_models(self) -> list[str]:
        """What the provider offers (GET /models). Used when a route names nothing the provider has."""
        try:
            r = await self._http.get(self.provider.base_url + "/models",
                                     headers={"Authorization": f"Bearer {self.provider.api_key}"})
            return [str(m.get("id", "")).removeprefix("models/") for m in r.json().get("data", [])]
        except Exception as e:
            log.warning("could not list models: %s", e)
            return []

    async def chat(self, messages: list[dict], *, agent: str = "", tier: str = "", stage: str = "",
                   json_mode: bool = False, max_tokens: int = 8000, temperature: float = 0.0,
                   patience: int | None = None) -> Reply:
        """One call by one agent. The agent's difficulty picks the route; `tier` overrides it (an escalation).
        `patience`: how many times the whole route is tried, with a growing wait between. Build stages can
        wait out a provider's busy minute (default 4); a live delivery cannot (default 1, 25 s)."""
        who = AGENTS.get(agent)
        tier = OLD_NAMES.get(tier, tier) or (who.difficulty if who else "hard")
        stage = stage or (who.stage if who else "")
        live = stage == "deliver"
        if self.killed or self.spent_usd >= self.budget_usd:
            self.killed = True
            raise BudgetExceeded(f"model budget of ${self.budget_usd:.2f} is spent (${self.spent_usd:.4f})")
        if self.token_budget and self.tokens_in + self.tokens_out >= self.token_budget:
            self.killed = True
            raise BudgetExceeded(f"token budget of {self.token_budget:,} is spent")
        await self.fit_routes()
        route = self.routes.get(tier) or next(iter(self.routes.values()), [])
        tried, started = [], time.monotonic()
        rounds = patience if patience is not None else (1 if live else 4)
        for round_ in range(rounds):
            for model in route:
                if round_ == 0 and self._cool.get(model, 0) > time.monotonic():
                    tried.append((model, "cooling down after an earlier refusal"))
                    continue
                if round_ > 0:
                    self._cool.pop(model, None)
                if model.startswith(AGY):
                    try:
                        data = await agy_chat(model[len(AGY):], messages, self.workdir, self.timeout)
                    except ModelError as e:
                        tried.append((model, str(e)))
                        self._cool[model] = time.monotonic() + 120
                        continue
                    u = data.get("usage") or {}
                    # the CLI adds its own instructions to every prompt; these are its counts, overhead included
                    tin = int(u.get("input_tokens") or 0)
                    tout = int(u.get("output_tokens") or 0) + int(u.get("thinking_tokens") or 0)
                    return self._answered(str(data["response"]), model, "antigravity-cli", tin, tout, 0.0,
                                          tried, route, stage, tier, started, agent)
                if model.startswith(CLAUDE):
                    try:
                        data = await claude_chat(model[len(CLAUDE):], messages, self.workdir,
                                                 40 if live and rounds == 1 else max(self.timeout, 600))
                    except ModelError as e:
                        tried.append((model, str(e)))
                        self._cool[model] = time.monotonic() + 120
                        continue
                    u = data.get("usage") or {}
                    # what the subscription was charged in tokens, cached parts included; no money is billed per call
                    tin = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
                    return self._answered(str(data["result"]), model, "claude-cli", tin, int(u.get("output_tokens") or 0),
                                          0.0, tried, route, stage, tier, started, agent)
                prov, name = (self.second, model[len(OR):]) if model.startswith(OR) else (self.provider, model)
                if prov is None:
                    tried.append((model, "no model API is configured"))
                    continue
                hold = 0.0
                if prov is self.second and prov.budget_usd is not None:
                    # Calls that run side by side all pass a check made only on what is already billed, so each
                    # call first sets aside what a call has cost so far. Reading a live ticket may also use the
                    # part kept for the shift, so a costly build cannot leave the serving app without a reader.
                    cap = prov.budget_usd + (prov.live_usd if live else 0.0)
                    if self.second_spent + self._second_held >= cap:
                        tried.append((model, f"{prov.name} cap of ${cap:.2f} for this order is spent"))
                        continue
                    hold = max(0.01, self.second_spent / self._second_calls) if self._second_calls else 0.01
                    self._second_held += hold
                body = {"model": name, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
                if EFFORT.get(tier) and prov.name == "gemini":
                    body["reasoning_effort"] = EFFORT[tier]    # how long the model may think before it writes
                if prov.name == "openrouter":
                    body["usage"] = {"include": True}          # the answer then carries what the call cost
                if json_mode:
                    body["response_format"] = {"type": "json_object"}
                try:
                    r = await self._http.post(prov.base_url + "/chat/completions", json=body,
                                              headers={"Authorization": f"Bearer {prov.api_key}"},
                                              timeout=25 if live and rounds == 1 else self.timeout)
                except httpx.HTTPError as e:
                    self._second_held -= hold
                    tried.append((model, f"no answer in {self.timeout:.0f}s" if isinstance(e, httpx.TimeoutException)
                                  else f"network: {type(e).__name__}"))
                    self._cool[model] = time.monotonic() + 300
                    continue
                if r.status_code == 400 and re.search(r"max_tokens|max_completion_tokens|temperature|reasoning", r.text):
                    alt = {k: v for k, v in body.items() if k not in ("max_tokens", "temperature", "reasoning_effort")}
                    alt["max_completion_tokens"] = max_tokens
                    try:
                        r = await self._http.post(prov.base_url + "/chat/completions", json=alt,
                                                  headers={"Authorization": f"Bearer {prov.api_key}"})
                    except httpx.HTTPError:
                        pass
                self._second_held -= hold
                if r.status_code != 200:
                    reason = f"HTTP {r.status_code}: {_short(r)}"
                    tried.append((model, reason))
                    if prov is self.second and r.status_code in (401, 402, 403):
                        self._cool[model] = time.monotonic() + 3600    # key refused or credit spent: the route goes on
                        continue
                    if r.status_code in (401, 403):
                        raise ModelError(f"{prov.name} refused the key ({r.status_code})")
                    if r.status_code == 402:     # the credit is spent: no call on this key works until it is topped up
                        for m in route:
                            if not m.startswith((AGY, OR, CLAUDE)):
                                self._cool[m] = time.monotonic() + 600
                        continue
                    if r.status_code in SKIP_STATUS:
                        self._cool[model] = time.monotonic() + (600 if r.status_code == 404 else 60)
                        continue
                    raise ModelError(f"{model}: {reason}")
                data = r.json()
                text = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
                u = data.get("usage") or {}
                tin, tout = int(u.get("prompt_tokens") or 0), int(u.get("completion_tokens") or 0)
                # a thinking model bills its thinking as output; it shows only in the total
                tout = max(tout, int(u.get("total_tokens") or 0) - tin)
                pin, pout = self.prices.get(model, (0.0, 0.0))
                cost = _num(u.get("cost")) if u.get("cost") is not None else (tin * pin + tout * pout) / 1e6
                if prov is self.second:
                    self.second_spent += cost or 0.0
                    self._second_calls += 1
                cut = (data.get("choices") or [{}])[0].get("finish_reason") == "length"
                if not text.strip() or (cut and (json_mode or agent in ("builder", "fixer"))):
                    # The answer is unusable (the thinking used up the room, or the text was cut mid-way), but
                    # it was billed: it goes in the totals and the log so no token is left out of the ledger.
                    self._count(tin, tout, cost or 0.0)
                    self.log.append({"stage": stage, "agent": agent, "tier": tier, "model": model, "tokens_in": tin,
                                     "tokens_out": tout, "cost_usd": cost or 0.0, "seconds": 0.0,
                                     "harness": "stage-loop", "wasted": "cut at the length limit" if cut else "empty"})
                    tried.append((model, "answer cut at the length limit" if cut else "empty answer"))
                    if cut and body.get("max_tokens", 0) < 60000:
                        body["max_tokens"] = max_tokens = min(body["max_tokens"] * 2, 64000)
                    continue
                return self._answered(text, model, prov.name, tin, tout, cost or 0.0,
                                      tried, route, stage, tier, started, agent)
            if round_ < rounds - 1:
                await asyncio.sleep(0 if self.no_wait else 15 * 2 ** round_)
        raise ModelError("no model on the route answered: " + "; ".join(f"{m}: {w}" for m, w in tried))

    def _count(self, tin: int, tout: int, cost: float) -> None:
        self.calls, self.tokens_in, self.tokens_out = self.calls + 1, self.tokens_in + tin, self.tokens_out + tout
        self.spent_usd += cost

    def _answered(self, text, model, provider, tin, tout, cost, tried, route, stage, tier, started, agent="") -> Reply:
        self._count(tin, tout, cost)
        if tried and model != route[0]:
            self.routing_events.append({"t": time.time(), "stage": stage, "agent": agent, "tier": tier, "from": route[0],
                                        "to": model, "reason": "; ".join(f"{m}: {w}" for m, w in tried)})
        secs = time.monotonic() - started
        self.log.append({"stage": stage, "agent": agent, "tier": tier, "model": model, "tokens_in": tin, "tokens_out": tout,
                         "cost_usd": cost, "seconds": round(secs, 3),
                         "harness": "antigravity-cli" if model.startswith(AGY) else "claude-cli" if model.startswith(CLAUDE) else "stage-loop"})
        return Reply(text, model, provider, tin, tout, cost, secs, tried)

    async def aclose(self) -> None:
        if self._http:
            await self._http.aclose()


def _short(r: httpx.Response) -> str:
    try:
        d = r.json()
        d = d[0] if isinstance(d, list) and d else d
        return str((d.get("error") or {}).get("message") or d)[:160]
    except Exception:
        return r.text[:160]
