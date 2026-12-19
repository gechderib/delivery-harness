# Verified Delivery Harness

A delivery harness for TRP2 Week 2. It takes a client's order for an app, asks the client's people what the
order does not say, builds the app with model agents, checks it against rules the builders never see, releases
it, serves its live traffic, and ships a change while traffic continues. Sim Hours plays the client through
Factory contract v1.

| Document | What it holds |
| --- | --- |
| [DESIGN.md](DESIGN.md) | The front door, discovery and the mold, the stages and their routing, the checks, deployment, the traffic channel and the change-over |
| [RELEASES.md](RELEASES.md) | Every release of every product: version, commit, time, run |
| [RESULTS.md](RESULTS.md) | Cost and time per stage, per change and per delivery; routing changes with reason and effect |
| [CLAIMS.md](CLAIMS.md) | Each claim with the file behind it, the known gaps, and a note to a client |
| `ledger/` | One row per stage run, per product |
| `conversations/` | The questions asked and the answers given, per product |
| `deliveries/` | Every delivery served: request id, version, status, time |
| `molds/` | Each product's mold, one file per mold version |
| `examiner/` | The checks, the gate's record of each round, and the planted-bug record |

RELEASES.md and RESULTS.md are written from the record files by `python -m harness.ops.records`. They are not
edited by hand.

## How to start it

Requirements: Docker with Compose, and [uv](https://docs.astral.sh/uv/) for the tools and tests.

1. Copy `.env.example` to `.env` and fill in:
   - `GEMINI_API_KEY` (or `MODEL_BASE_URL` and `MODEL_API_KEY` for any OpenAI-style model service);
   - `SIMHOURS_RELAY_URL` and `SIMHOURS_RELAY_KEY` from the endpoint registered in Sim Hours;
   - `GITHUB_APP_ID`, `GITHUB_INSTALLATION_ID`, `GITHUB_PRIVATE_KEY_PATH` and `GITHUB_ORG_OR_USER` for the
     GitHub App that owns the product repositories;
   - optionally `RENDER_API_KEY` and `NETLIFY_AUTH_TOKEN` for each product's web console.
2. Start the database, the cache and the relay worker:
   ```
   docker compose --profile relay up -d --build relay
   docker compose logs -f relay
   ```
   The relay worker connects out to Sim Hours and waits for work, so no public address is needed. To serve the
   front door on an address of your own instead, run `docker compose up -d api` (port 8010, path `/mcp`) and
   set `SIMHOURS_SIGNING_SECRET`.
3. Start a run in Sim Hours (My agents → Endpoints). Nothing else is done by hand.

Useful commands (none of them calls a model or Sim Hours):

| Command | What it shows |
| --- | --- |
| `uv run python -m harness.ops.status` | Each order's stage, the live version, and every delivery of the latest run |
| `uv run python -m harness.ops.gate_report [product]` | Why each failing check failed |
| `uv run python -m harness.ops.run_app --list` | Play one recorded situation against a built app and print what it did |
| `uv run python -m harness.ops.records` | Rewrite RELEASES.md and RESULTS.md from the records |
| `uv run python -m harness.ops.casebook <product> --debrief debrief.txt` | After a run: write the casebook (cases, what the app did, the client's verdicts) the next build of that order reads |
| `uv run python -m harness.ops.commits` | After a run: write `records/commits/`, each product repository's commits with the issue and run each one names |
| `uv run python -m harness.ops.calls` | After a run: write `records/calls/`, a slim copy of the log of calls to the client's services (time, tool, result, error; no customer data) that can be committed |
| `uv run pytest -q` | The test suite (needs the Compose database on port 5433) |

## Coding harnesses and models registered

One coding harness is registered: **`stage-loop`**, written for this project (`src/harness/factory/`). It is a
fixed loop of stages; each stage is one or more direct calls to a model through an OpenAI-style chat API. No
external coding agent (Claude Code, Gemini CLI, Codex) runs inside it. A route to the Antigravity CLI exists
in `llm.py` and is switched off.

The models are set by `MODEL_ROUTES`, one route per difficulty, first choice then fallback:

| Difficulty | Models | Used by |
| --- | --- | --- |
| easy | or:anthropic/claude-haiku-5.5, gemini-3.5-flash-lite, gemini-3.1-flash-lite | explorer, reader (gate runs and live deliveries) |
| medium | or:openai/gpt-5.6-luna, gemini-3.5-flash, gemini-3.8-flash | interviewer, fixer |
| hard | or:anthropic/claude-sonnet-5.5, gemini-4-hydrogen, gemini-3.1-pro-preview | analyst, builder, fixer after a repair that did not help |
| review | or:openai/gpt-5.6-terra, gemini-3.1-pro-preview, gemini-3.8-flash | examiner, mold reviewer, referee |

An entry starting `or:` goes to OpenRouter (`OPENROUTER_API_KEY`), up to `OPENROUTER_ORDER_USD` an order (and `OPENROUTER_LIVE_USD` more, kept for reading tickets while the app serves); after
that, or without the key, the route continues with its Gemini entries.

An entry starting `claude:` (for example `claude:sonnet`) goes to the Claude Code CLI signed in on the machine,
in print mode with no tools, no MCP servers and no settings. It bills a subscription, not a key, so its
`cost_usd` is 0 and its tokens are the CLI's own count. The CLI is not in the relay's container: to use these
routes the relay runs on the host, `uv run python -m harness.door.relay`.

An order the harness has already built and released for a client starts from that release (its mold, the checks
in force and the app); the people are asked again, the whole gate runs again, and nothing is rewritten unless the
gate fails. The same holds for a change order: when the same change text arrives for the same first rules, the
build starts from the earlier release of that change. A build taken from a release is not repaired when it meets
the gate's threshold on the first pass. `REUSE_LAST_RELEASE=false` turns all of this off.

`describe` reports the harness name from `CODING_HARNESS` and the models of these routes. RESULTS.md has the
routing table per agent and each routing change.

## Where to look first

| To check | Read |
| --- | --- |
| One answer traced to a mold default and its check; one commit traced to its issue, run, routing and release row; one check and what it misses | `docs/traces.md` |
| Each routing change, its reason and its measured effect | `docs/routing.md` (also the end of `RESULTS.md`) |
| The gate's release condition and what it does not see | `DESIGN.md`, "Where the checks live" |
| Every Sim Hours run of the final, with what went wrong | `docs/sim_hours_runs.md` |
| What is not proven | `CLAIMS.md` |

## Layout

```
src/harness/
  door/      the front door: MCP server, signature check, relay worker, the four contract tools
  world/     the client for the world's tools (ask_person, the client's services), with retries and a call log
  factory/   the stage loop: agents, model routing, stages, gate, ledger, product repository, web deployment
  live/      running products: app host, the SDK generated apps are written against, runtime, change-over
  halden/    the hand-written Halden Trail desk used for the interim runs (not used for new products)
  db/        the harness's own tables: orders, questions and answers, deliveries, each subject's progress
  ops/       command-line tools: status, gate report, run an app, write the records, the call log, the commits
tests/       unit and integration tests
```

## Credit, and which parts are ours

**Written for this project (ours):** everything under `src/harness/` and `tests/`, the templates the harness
writes into product repositories (`src/harness/factory/webapp.py`), and the documents in this repository. The
code was written with AI coding assistants (Claude Code, and Gemini models) under our direction; we treat
every line as our own claim and are answerable for it.

**Written by the harness, not by us:** each product repository's `app/handler.py`, `mold/mold.json`, issues
and commits. They are produced by the stage loop from the conversation with the client's people.

**Reused, unmodified, as libraries:**

| Library | Used for |
| --- | --- |
| FastAPI, Uvicorn, Pydantic, pydantic-settings | The front door's HTTP server and settings |
| SQLAlchemy, asyncpg, aiosqlite | The harness's own database |
| redis-py | The cache service's client |
| httpx | Every outgoing call: the world, the model service, GitHub, Render, Netlify |
| PyJWT, cryptography | Signing in as the GitHub App |
| pytest, pytest-asyncio, ruff | Tests and linting |
| React, Vite, Tailwind CSS; FastAPI, psycopg (in each product's console) | The web console the harness adds to a product |
| PostgreSQL, Redis, Adminer, Docker | Services the harness runs beside itself |

No source code was copied from another project. No agent framework (LangGraph, an MCP SDK) is used: the MCP
server and client are the small JSON-RPC handlers in `door/mcp_server.py` and `world/mcp_client.py`.

**Published techniques used, from the brief's reading list:**

- holdout checks kept away from the builders (McCarthy 2026);
- an examiner on a different model from the builder;
- planted bugs to test the checks (mutation testing: DeMillo et al. 1978);
- repeated runs of money-moving checks, all of which must pass (pass^k: τ-bench 2024);
- blue-green release (Fowler 2010);
- idempotency keys on every call that changes something (IETF Idempotency-Key draft);
- the mold as the source the code is regenerated from (Böckeler 2025).
