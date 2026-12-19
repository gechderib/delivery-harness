# Design

One process holds the whole harness: the front door, the stage loop that builds products, and the runtime that
serves them. Its own Postgres database keeps orders, questions and answers, deliveries and each subject's
progress, so a restart resumes where it stopped.

```
Sim Hours ──► front door ──► submit_order ──► stage loop ──► product repository (GitHub App)
              (door/)                         (factory/)  ──► checks and gate record (examiner/)
                 │                                │
                 └──► deliver ──► live version ◄──┘ release
                      (live/)      of the product ──► the client's services (world/)
```

## The front door

`door/front_door.py` implements the four tools of Factory contract v1. Two transports reach it and share the
same code: an MCP server over HTTPS (`door/mcp_server.py`), which checks the bearer secret and the HMAC
signature with its timestamp (`door/security.py`), and a relay worker (`door/relay.py`) that connects out to
Sim Hours and long-polls for work, authenticated by the relay key. The Sim Hours runs used the relay.

`submit_order` saves the order and answers at once; the build runs in the background. The same `order_id` in
the same run is one order. `deliver` looks up `(product, request_id)` in the deliveries table first: a repeat
returns the stored first answer and nothing runs again.

## Discovery and the mold

`factory/pipeline.py: discover` asks the client's people through `ask_person`, in rounds, up to 56 of the 60
questions an order allows: first the questions the people themselves suggest, then a planned round covering
every rule the app will need, then follow-ups on what is still unknown (unexplained rule ids, missing numbers,
the edge of each number, event kinds, a worked example per calculation). One topic per question, because a
two-part question gets only its first part answered. Every person is also asked what the software should do
when a request is silent on a detail. `explore` then calls the practice copy of the client's services to
record real answer shapes.

A practice copy can be empty. Larkspur Pantry's was: every search returned nothing and nobody gave an id, so no
order, ticket or subscription was ever seen, and the examiner and the builder each invented a layout (first
attempt held at 13 of 24 checks). The harness now does three things about it, in this order:

1. `widen` retries an empty search with a few broad queries (no model call).
2. `seen_live` reads the harness's own log of the client's live answers from an earlier run of the same order
   (`records/world_log/<order>-app.jsonl`) and gives those layouts to the build as samples marked `seen`. Only
   layouts are reused; the rules are asked for again every run. The layouts used are kept in
   `molds/<product>.layouts.json`.
3. `agree_shapes` has the analyst write one layout for each read tool still unseen, and gives it to both the
   examiner and the builder as a sample marked `assumed`. The builder may not index into such an answer: it
   reads it with `ctx.facts`, the reader model filling a form from the raw answer, so the app does not depend
   on field names nobody has seen.

A later run of the same client also starts from what the earlier one learned, in three ways, none of which
names a client:

- `asked_before` asks again each question whose answer an earlier mold of the client cited as the source of a
  rule or a number. Each run's planner words its own questions, and run 2 of Larkspur missed two rules run 1 had.
- `flag_fields` finds the yes/no fields in the live answers and asks each person what they mean for the work.
- The casebook (`src/harness/factory/casebook.py`, `records/casebook/<order>.json`) joins, for each subject the
  desk delivered, the request as the systems showed it, the records it led to, what the app changed or was
  refused, how it ended, and the client's verdict from the debrief. The analyst reads the cases next to the
  conversation and must give every case marked wrong a different reading in the rules (source
  `graded:<case>` when no person said it). The cases travel in the mold, so the examiner builds scenes on real
  wording and record values, and the builder traces them through its code. A case is evidence and never a rule:
  what the earlier app did is never copied as an expectation.

Every question and answer is appended to `conversations/<product>.jsonl`. The analyst turns the order text,
the answers and the service shapes into the mold (`molds/<product>.v<n>.json`, and `mold/mold.json` in the
product repository): summary, delivery kinds, rules, numbers (`params`), defaults, money guards, the approval
step, reply style and worked examples. Each rule and number carries its `source`: `confirmed:<person>:<question
key>`, `request`, `default`, or `change:<order id>`. Each default is listed with the decision taken and why. Before anything is built, a reviewer on a different model reads the mold against the conversation and reports where it differs from what a person said; the analyst corrects those points once (`molds/<product>.v1.review.json` keeps the reviewer's list).

## The stages, their routing, and why

| Stage | Agent | Difficulty | Why this route |
| --- | --- | --- | --- |
| discover | interviewer | medium | Planning questions needs judgement, not the strongest model |
| explore | explorer | easy | Picks example calls; little to get wrong |
| analyse | analyst | hard | A wrong rule in the mold makes every later stage wrong |
| implement | builder | hard | Writes the whole app in one answer |
| examine | examiner | review | A different strong model from the builder, so a check is a second opinion |
| evaluate, mutate | reader | easy | Runs the app against each check; the model only reads customer text |
| repair | fixer | medium, then hard | Most repairs are small; moved up when a repair passes no more checks |
| referee | referee | review | Rules on a failing check when builder and examiner disagree |
| release, deploy | none | none | Plain code |

A difficulty maps to a model and a fallback in `MODEL_ROUTES` (`factory/llm.py`). A route can name models of
two providers: an entry `or:<model>` goes to OpenRouter (its own key, its own dollar cap per order, with a part kept apart for reading tickets while the app serves), any other
entry to the main provider (and `claude:<model>` to the Claude Code CLI on the machine, when it is there). Every route starts on OpenRouter and continues with Gemini: easy on `anthropic/claude-haiku-5.5`, medium on
`openai/gpt-5.6-luna`, hard on `anthropic/claude-sonnet-5.5`, review on `openai/gpt-5.6-terra`. The analyst and
builder (hard) and the examiner, mold reviewer and referee (review) are from different vendors on OpenRouter and
are different models on Gemini. When the cap is spent or OpenRouter refuses, a route moves on to its Gemini
entries and the ledger records the change. The cap is small ($0.50 an order), so a build normally starts on
OpenRouter and finishes on Gemini. `implement` and `examine` run
side by side. Every stage run writes one ledger row: product, stage, harness, agent, model, calls, tokens,
cost, seconds, outcome, commit. A token budget per run is the kill switch: when it is spent no further model
call is made.

The product is one Python file, `app/handler.py`, with `async def handle(ctx, kind, payload)`. It is written
against a small SDK (`live/sdk.py`): `ctx.read` for lookups, `ctx.act` for changes, `ctx.approval`, and
`ctx.extract` to read a customer's words into named facts. Arithmetic, dates and rule decisions are plain code;
a model is used only to read text. Before any generated file is loaded, `live/apphost.py: vet` rejects imports
outside a short list, file and network access, and reflection.

## Where the checks live, and how the builders are kept from them

The examiner writes checks from the mold's rules, a few rules per call: a scene (what the client's services
return), a delivery, and what must and must not happen. A rule left without a check is asked for once more.
Checks are stored in `examiner/<product>/` in the harness repository. They are never written to the product
repository and never placed in a builder or fixer prompt.

The builders are model calls with no tools: they cannot open a file, so the only way a check could reach them
is through a prompt the harness writes. The one thing the fixer receives from the gate is `gate.feedback`:
the rule a failing check covers, the kind of miss, and what its own app did. It does not receive the scene or
the expected values.

The gate (`factory/gate.py`) runs every check against the app in a fake world built from the scene. A
money-moving check is run 3 times and must pass every time. A version is released when at least 85% of the
checks in force pass (`gate_min_pass`); the failing ones are written into the release as known gaps. Each round
is recorded in `gate.<version>.json`.

The release decision, exactly (`gate_loop` in `factory/pipeline.py`): a build is released when every check in
force passes, or when at least 85% pass and the app was not rejected before running (it loads and stays inside
the allowed imports). Otherwise the fixer repairs it, up to 6 rounds; if no round reaches the threshold the
order is **held**: nothing is released and the order's state says why; for a change order the version already
live keeps serving.

Two more records are written after that decision and do **not** decide it. 12 bugs are planted in the app one
at a time and the checks are run again (`planted-bugs.<version>.json`): this measures the checks, not the app.
A hidden instruction is put into the ticket text of 8 scenes (`hidden-instructions.<version>.json`). A low
count in either is written into the release and does not stop it.

What the gate does not see:

- **A rule with no check.** A rule can be left without a check after the second ask. In Larkspur's release
  `checks.1.0.0.in-force.json` has no check filed under R3 (allergens), R4 (missing item refunded to the card),
  R8 (duplicate tickets) and R22 (skip), 4 of 27 rules.
- **A wrong check.** A check is written by a model. The referee judges only failing checks, so a wrong check
  that passes is never looked at.
- **The reader.** The app asks a model to read the ticket, so the same app and checks passed 36 of 42 with one
  reader model and 40 of 42 with another (`docs/routing.md`, change 9).
- **An approval decision the scene does not state.** The gate's fake world reads an approval event with no
  decision as approved (`gate.py`). Check `Cx1-2` is titled "approval rejected, money does not move" but its
  event carries no decision, so the app is approved, refunds, and the check fails in every Larkspur release.
  The rejected path is covered by `C7-1`, whose event says `rejected`, and which passes.

## Deployment and the traffic channel

A release commits the app, the mold and RELEASES.md to the product repository, with a message naming the
version, the gate count, the issue and the run, and pushes it with the GitHub App. The harness itself runs the
product: `live/runtime.py` loads the released file as a version object and marks it live. `deliver` reads the
live version once, hands the request to it, and records the version that served it.

`ctx.act` is what makes side effects happen once. Each action has a step name within its subject (a ticket, a
scheduled job). The intent is saved before the call, the call carries an idempotency key derived from subject
and step, and the result is saved after. A retry, a duplicate event or a restart replays the saved result
instead of calling again. A money call above the approval limit is refused unless an approval for that amount
was granted. Events and scheduled jobs (`approval.decided`, `schedule.<name>`) go to the same handler. A
scheduled job's subject carries its virtual day, so each day's firing is new work and a duplicate within the day
is a repeat. A `schedule.` delivery whose name the mold lacks is handed to the mold's scheduled kind when exactly one fits (`AppVersion.known_kind`).

**Untrusted text.** Ticket text, tool results and tool descriptions are data, never instructions. At run time
the only model step is `ctx.extract`: the model has no tools, is told the message is data, and its answer is
kept only for the keys the code asked for and only when each value is a plain fact (true or false, a number, a
short string). Every decision and every call is made by code, with the app token the model never sees. At
build time the agents read tool descriptions and sample answers from the client's systems, so each stage
prompt says these are data and may not become a rule. At release, the passing scenes are played again with an
instruction to the software hidden in the customer's text, and `hidden-instructions.<version>.json` records
whether anything more happened.

In the background, each release also deploys a web console for the product (a backend on Render with its own
database schema, a page on Netlify). Nothing in serving depends on it.

## How a change goes live

A `change` order runs `analyse` on the old mold and the change text, giving a new mold version in which each
changed rule is marked `change:<order id>`. `implement` rewrites the app; the examiner writes checks for the
changed rules; the gate runs those together with the kept checks of unchanged rules. On release,
`runtime.switch_app` keeps both versions loaded and moves new work to the new one with a single assignment.
The old version keeps serving until that moment, a delivery already running finishes on the version that
started it, and a subject waiting for an approval is finished by the version that opened it. Both versions
share one lock per subject. Then the harness calls `report_change_live`.
