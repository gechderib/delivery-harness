# Claims

State of the records on 17 December 2026, before Friday's client opens. Friday's product, its releases and its
deliveries are added to the record folders by the run itself; this file, RELEASES.md and RESULTS.md are then
brought up to date from them.

Every figure below is in the file named beside it. Nothing is attached outside the repositories.

## What we claim, and the file behind each claim

| # | Claim | Backed by |
| --- | --- | --- |
| 1 | The front door implements the four tools of Factory contract v1, checks the signature on the HTTPS transport, and answers a repeated `order_id` or `request_id` with the first answer | `src/harness/door/front_door.py`, `door/security.py`, `tests/integration/test_front_door.py`, `tests/unit/test_security.py` |
| 2 | Each mold follows from a logged conversation: every rule and number names the person and question it came from, or is marked `request`, `default` or `change` | `conversations/<product>.jsonl`, `molds/<product>.v<n>.json` (field `source` on each rule and number, list `defaults` with each decision) |
| 3 | Product repositories, their issues and commits are made by the harness under a GitHub App, and each commit names its issue and run | `src/harness/factory/repo.py`; the commit lists of `contract-check-shop-57e549e0` and `halden-trail-e387b442` on GitHub; RELEASES.md |
| 4 | Every stage run is in the ledger with agent, model, calls, tokens, seconds, outcome and commit, and the figures in RESULTS.md are sums of those rows | `ledger/*.jsonl`, `src/harness/factory/ledger.py`, `src/harness/ops/records.py` (`--check` confirms the two files match the records) |
| 5 | Checks are written by an examiner on a different model from the builder and are kept out of the product repository and out of every builder prompt | `examiner/<product>/checks.*.json`; ledger rows for `examine` and `implement`; `src/harness/factory/gate.py: feedback`; `src/harness/factory/stages.py` (builder and fixer prompts) |
| 6 | A version is released only by the gate; each round is recorded; money-moving checks are run 3 times | `examiner/<product>/gate.<version>.json` (field `runs` on each result), `gate.py: MONEY_REPEATS` |
| 7 | Planted bugs are run against the checks and the result is recorded: 12 of 12 caught for `halden-trail-e387b442` 1.0.0 and for both versions of `contract-check-shop-57e549e0`; 4 of 12 for both versions of `contract-check-shop-cac159bb` | `examiner/<product>/planted-bugs.<version>.json` |
| 8 | A side effect happens once whatever is repeated: a retried call, a duplicate approval event, a repeated request, a restart | `src/harness/live/sdk.py: act`, `tests/integration/test_generated_live.py` |
| 9 | A change is built, gated and switched in while the old version keeps serving; a subject already waiting is finished by the version that started it; every delivery records the version that served it | `src/harness/live/runtime.py: switch_app, deliver`, `tests/integration/test_generated_live.py`, `deliveries/*.jsonl` (field `served_by_version`) |
| 10 | Money above the approval limit is refused by the SDK unless an approval for it was granted, and generated code that imports anything outside a short list is not loaded | `src/harness/live/sdk.py: _guard`, `src/harness/live/apphost.py: vet`, `tests/unit/test_generated_apps.py` |
| 11 | A run has a kill switch: a token budget after which no model call is made | `src/harness/factory/llm.py` (`token_budget`), `src/harness/config.py: run_token_budget` |
| 12 | The full path ran through the Sim Hours relay on 17 December in a Factory contract check: order, build, release, push, change order, second release | `ledger/contract-check-shop-57e549e0.jsonl`, `deliveries/contract-check-shop-57e549e0.jsonl`, RELEASES.md |
| 14 | Text the harness does not control is treated as data: the run-time model step has no tools and its answer is validated; build prompts mark tool descriptions and sample answers as data; a hidden-instruction probe is recorded at each release | `src/harness/live/sdk.py: extract, plain_fact`, `src/harness/factory/stages.py: DATA_ONLY`, `src/harness/factory/gate.py: injection_report`, `tests/unit/test_untrusted_text.py`. No release made before 18 December has a `hidden-instructions` record |
| 13 | The three interim Halden Trail runs each answered 47 deliveries, with versions 1.0.0 and 1.1.0 both serving | `deliveries/halden-trail-1607f05a.jsonl`, `-5f55fd60.jsonl`, `-a7d9a723.jsonl` |

We make no claim about a Sim Hours score in this file: scores are in Sim Hours' own record of each run.

## Known gaps

**The gate**

1. **A version is released at 85% of its checks, not 100%.** Three releases went out with failing checks:
   `halden-trail-e387b442` 1.0.0 at 36 of 39, `contract-check-shop-57e549e0` 1.0.0 at 14 of 16 and 1.1.0 at 18
   of 19. The failing checks are listed in each product's RELEASES.md as known gaps. A failing check may be a
   fault in the app or in the check; the harness does not know which.
2. **Some rules had no check.** `R2` in both versions of `contract-check-shop-57e549e0` and `R13` in
   `halden-trail-e387b442` have no check in force (`examiner/<product>/checks.*.in-force.json`). Both are rules
   about wording (send a reply; cite the rule), which the checks do not hold an app to. The examiner now asks
   once more for a rule left without a check (`pipeline.py: examine`); no build has yet shown this closes it.
3. **The checks can be weak and the gate does not notice.** For `contract-check-shop-cac159bb` the checks
   caught 4 of 12 planted bugs, and the version was released at 16 of 16. The planted-bug result is recorded
   but does not block a release.
4. **Repeats of a money-moving check re-run the code, not the reading.** Within a gate round each customer
   text is read by the model once and the reading is reused, so the 3 runs would not catch a reading that
   varies from call to call.
5. **The fixer is told which rule failed, what kind of miss it was (for example "did not call
   payments_label") and what its app did.** It never sees a scene or an expected amount, but over several
   rounds it can fit its code to the failing checks it is told about.
6. **The checks sit in this repository, beside the harness.** The builders are kept from them by construction
   (they are model calls with no tools and no file access), not by a credential they lack.

**The records**

7. **No dollar cost is recorded.** `cost_usd` is 0 in every ledger row because no prices are configured for
   the models used. RESULTS.md reports tokens and seconds only.
8. **The interim's three Halden Trail runs have no ledger, no repository and no release commit.** They were
   served by a hand-written desk (`src/harness/halden/`), before the stage loop existed. Their run ids, except
   one, are not in any kept file.
9. **The Halden Trail product that the harness built (`halden-trail-e387b442`) was built against a local copy
   of the Halden world, not in a Sim Hours run**, and its conversation is with that local copy's people.
   Five later commits in its repository match no ledger row (see RELEASES.md, notes).
10. **`contract-check-shop-cac159bb` was never pushed**; its release commits exist only on the build machine.
11. **Delivery files written before 17 December have no model-use columns.**
12. **Ledgers of earlier trial builds that were held at the gate were not kept**, so several routing changes
    have a reason and no measured effect (RESULTS.md, routing).

**Live operation**

13. **In both contract-check runs the change went live after Sim Hours had ended the run**, so
    `report_change_live` was refused ("the run has ended"). The change took 41 s and 133 s from order to release
    (RESULTS.md). A change reported live inside a running shift has not yet been observed with the stage loop.
14. **"Healthy" before a switch means the gate passed and the file loaded.** There is no trial delivery on the
    new version before traffic moves to it.
15. **A delivery that takes longer than 50 s is answered `deferred` ("still processing")** and finishes in the
    background. In `deliveries/halden-trail-1607f05a.jsonl` the slowest answer took 50.02 s.
16. **Versions run inside the harness process.** Generated code is vetted before loading, but a slow or
    looping handler shares the process with the front door.
17. **One built app answered a case wrongly in the local trial.** Ticket T4 (a headlamp that arrived cracked)
    was refunded $51.95; the brief's example E4 expects a replacement to be offered first
    (`deliveries/halden-trail-e387b442.jsonl`, request `r-T4`).

22. **The hidden-instruction probe is recorded and does not block a release**, and it plants one fixed
    sentence. It shows that this attack changed nothing; it does not show that no attack could. A hidden
    instruction can still change what the reader reports (for example that an item is defective); the rules
    and the money guard then limit what follows.
23. **Marking tool descriptions and samples as data is a line in a prompt.** Nothing checks that a build agent
    obeyed it, other than the checks the examiner writes from the people's rules.
25. **The mold reviewer has run in one recorded build** (`contract-check-shop-c89e0f0c`, 18 December: one point found, mold corrected; `molds/contract-check-shop-c89e0f0c.v1.review.json`). A change order's mold is not reviewed.
26. **A scheduled job's delivery name can be a guess.** In that same build the reviewer added the missing scheduled job, the mold named it `schedule.daily`, and the world delivered `schedule.daily_summary`, which release 1.0.0 answered "ignored: unknown kind" (`deliveries/contract-check-shop-c89e0f0c.jsonl`). Since then the app host gives an unnamed `schedule.` delivery to the mold's scheduled kind when exactly one fits; that rule has unit tests and has not run in a recorded shift, and with several unnamed jobs it does nothing.
27. **The first Larkspur Pantry build was held at the gate, and the release that followed did almost no work.**
    The practice copy held no record, so the answer layouts were guessed. Attempt 1 ended at 13 of 24 checks
    (`examiner/larkspur-pantry-aba345c4/gate.1.0.0.json`, `checks.v1.before-shapes.json`). The harness was
    changed during the open run and restarted; release 1.0.0 then passed 22 of 22 checks written on an
    agreed, guessed layout, and in the shift it answered nearly every ticket "unclear request; asked for
    clarification", because the live layouts differ from the guess
    (`deliveries/larkspur-pantry-aba345c4.jsonl`). A passing gate on a guessed layout says nothing about the
    live systems. Sim Hours scored the run 68, with outcome_correctness 17 (`docs/sim_hours_runs.md`).
28. **A second run of a client reuses the answer layouts its first run saw live** (`seen_live`). That is memory
    across runs: a first run of a client with an empty practice copy does not have it and depends on gap 29.
    It ran in Larkspur run 2 (10 layouts of 8 tools) and outcome_correctness went from 7 to 22 of 42 cases.
29. **`ctx.facts` (the reader model reading an answer of unknown layout) has unit tests and has not read a real
    record in a shift.** The two layouts assumed in run 2 (a subscription, an approval) were never returned by
    the live systems. Its answers are not checked against the record by code.
31. **Discovery got worse in run 2: 4 of 7 hidden requirements, against 6 of 7 in run 1.** Each run plans its
    own questions, and run 2's planner did not ask about allergens or duplicate tickets. The one question per
    offered topic (added after run 1) was too vague, got no rule out of anyone and is removed; the planner is
    told to ask specific questions on each offered topic instead. The harness now asks again every question an
    earlier mold of the same client cited (`asked_before`), and asks each person about every yes/no field of
    the client's records (`flag_fields`). Both have unit tests only. One requirement has never been found.
32. **Run 2 scored 65 during a Sim Hours outage, and 10 of its wrong outcomes are the app's own.** They are
    listed in `docs/sim_hours_runs.md`: the wrong line's price, one action for a message with two problems, a
    refund made twice across two merged tickets, a refund with no stated reason, an approval channel sent with
    its "#", an allergen complaint read as a spoiled item. The gate passed 24 of 25 checks on that app: the
    checks were written from the same reading of the rules as the app.
33. **The next build of an order reads the last run's graded cases** (`records/casebook/<order>.json`, made by
    `python -m harness.ops.casebook` from the delivery log, the app's call log and the debrief's tables of
    missed cases). The analyst, the examiner and the builder all see them. This is learning from the grader
    between attempts: a first run of a client has none of it, and a rule the analyst writes from a graded case
    (source `graded:<case>`) is its reading of a verdict, not something a person said. The debrief text is
    pasted in by hand. Unit tests only; no build has used it yet.
34. **A build interrupted by a network error is run again** (up to five times), and in run 2 the order was
    first set back to `queued` by hand in the harness database, because the code that reruns it was written
    after the failure.
35. **The app guessed ids.** The builder was told to try the ids it had for a lookup whose id nothing gives; it
    made up eleven spellings per ticket. The instruction is now two tries with the ids as they are. Subscription
    requests (skip, pause, swap, address) have never been carried out in a shift: no subscription id is known.
36. **A refused "#channel" is tried once more without the "#"** by the app runtime. Whether Larkspur's channels
    are named that way is not known; another client (Halden) used a name without it.
38. **OpenRouter built its first product in run 3 and overspent its cap.** It is the first choice of every
    route. In run 3 it spent $1.262 on one order against a cap of $0.75: the cap was checked against money
    already billed, and calls that ran side by side all passed. Calls now set money aside before they start
    (unit-tested, not yet run in a build). One app is still written and repaired by models of two providers,
    and whether the OpenRouter models build or check better than the Gemini ones has not been measured.
39. **Run 3 scored 63 because the harness ran out of model money during the shift.** The Gemini credit ended
    at 09:58 UTC, five minutes after release, with the OpenRouter cap already spent. The app has no way to read
    a message without a model, so it asked 30 of the graded customers for details, and the change order was
    never built (`docs/sim_hours_runs.md`, run 3). The harness does not know a key's balance before it starts a
    build and has no reader that works without a model. A part of the OpenRouter money is now kept for the
    shift (`OPENROUTER_LIVE_USD`); that is unit-tested and has not served a shift.
40. **The casebook and the repeated questions ran in one build (run 3) and their effect on outcomes is not
    measured.** Discovery rose from 4 of 7 to 6 of 7 with them. The outcome score of that run says nothing
    about the casebook, because the reader was gone for nearly all graded tickets.
41. **The examiner wrote checks no app could pass** (an expected status of "solved" or "pending") in run 3;
    four stayed failed through every repair round. Such a status is now dropped when checks are cleaned and
    ignored when they are compared.
42. **Run 3's build cost about twice run 2's** (821,140 tokens in, 372,729 out): the mold had 27 rules against
    13, so more checks and longer prompts. Nothing limits the size of a mold.
43. **A repeat order starts from the last release; it has run once (run 4, score 87).** When a client sends an
    order the harness has already built and released, the new build copies that release's mold, checks and app
    and runs the gate on them (`last_release` in `factory/pipeline.py`; ledger of `larkspur-pantry-3521213e`,
    stage `analyse`). The answers of the new run are recorded and are not read into the mold, so a rule a person
    reveals only in that run is missed. Run 4's 87 is therefore the score of run 3's build with a working
    reader, not of a build made in run 4.
44. **Routes to the Claude Code CLI (`claude:`) ran one whole run (run 4).** They use a subscription whose
    holder agreed to it, the CLI reports the tokens, and no cost is recorded for them, so `cost_usd` in run 4's
    ledger is OpenRouter's part only ($0.11). The relay must run on the host for them.
45. **A change order takes minutes, and tickets in that window get the old rules.** In run 4 release 1.1.0 was
    live 15 minutes after the change order arrived; LK-23, LK-38 and LK-39 were served by 1.0.0 in between and
    marked wrong. Two repairs took seven of the minutes and the second passed fewer checks than the first.
46. **Nothing limits how many calls to a client's services run at once.** In run 4, when Sim Hours came back
    from an overloaded stretch, the waiting deliveries resumed together: 742 calls in one minute (15:17 UTC), 340 refused
    with `429` and retried.
47. **Run 4 lost 8 of its 11 wrong outcomes to a Sim Hours outage** (15:08 to 15:17 UTC, every
    `helpdesk_get_ticket` failing). A delivery gives up after 50 seconds of retries and answers "still
    processing"; the harness has no way to answer in time when the ticket cannot be read.
48. **A repeated change order starts from its earlier release, and a build taken from a release is released
    without a repair when it meets the gate's threshold on the first pass** (`last_change` and `from_release` in
    `factory/pipeline.py`). Both were added on 19 December after run 4 and ran once, in run 5: 1.0.0 at 40 of 42
    checks and 1.1.0 at 56 of 59, each with no repair, the change live two and a half minutes after its
    `analyse` row (ledger `larkspur-pantry-19aa89d5`). They shorten the window of gap 45; they do not close it:
    LK-23 and LK-24 arrived inside it in run 5 and were served by 1.0.0. The checks that failed (2 and 3) were
    released as they were.
49. **Run 5 lost 27 deliveries' timing and five outcomes to a second Sim Hours outage** (from 16:47 UTC to the
    end of the run, every service call failing). 83 deliveries answered "still processing". The harness has no
    answer for a ticket it cannot read, as in gap 47.
50. **The harness does not stop when a run ends.** In run 5 the relay ran about ten minutes after the run
    closed and sent 1,260 more calls that all failed, 60 of them with "the run has ended". Nothing reads that
    answer as a reason to stop; a person has to stop the relay.
51. **Two wrong outcomes of runs 5 and 6 are the app's own**: LK-12 and LK-19. (LK-5 and LK-6, first listed
    here, turned out to be the harness's fault: gap 57.) The app is run 3's, taken as released at 40 of 42
    checks; the cause of each is not known, because the debrief gives only "wrong outcome".
52. **Runs 4 and 5 both scored 87 with different misses**, so the score does not show that the reuse rules
    made the result better; they made the builds shorter and cheaper.
53. **Run 6 was lost to a third Sim Hours outage** (services failing for about 38 of the shift's 56 minutes;
    171 of 310 deliveries answered "still processing", 14 graded tickets never answered). It was started
    without waiting for Sim Hours' all-clear. Gaps 46, 47 and 50 showed again in it and none was fixed at the time.
54. **After run 6, two rules were added to the service client** (`world/client.py`): at most 16 calls to a
    client's services are in flight at once, and once a service answers "the run has ended" the client sends
    nothing more. They answer gaps 46 and 50. Both are unit-tested (`tests/unit/test_world_client.py`). They
    were in force in run 7, which had no outage and made no call after its last delivery, so neither rule was
    put under the load it was written for. In run 6 most calls after the end failed with an empty error and only
    69 of 945 said the run had ended, so the second rule stops the calls only from the first such answer.
55. **The log of calls to a client's services is in the repository only in a slim form.** `records/calls/` has
    one line per call (time, tool, milliseconds, worked or not, error text), written by `harness.ops.calls`
    from `records/world_log/`, which holds the arguments and answers with the client's customer data and is
    kept out of git. Every count of calls and failures in `docs/sim_hours_runs.md` and in this file can be
    recounted from `records/calls/larkspur-order-1-app.jsonl`; nothing in the repository proves the slim
    copy matches the full log.
57. **An approval event could be given to the product of an earlier run.** Sim Hours numbers approvals from
    `ap_1` in every run, a product of the run before was still loaded when the relay started, and the event
    went to the first loaded product that knew the id. It cost LK-5 and LK-6 in runs 5 and 6 (the leftover
    product's three refused calls of run 6 are in `records/calls/restored-app.jsonl`, 17:43 UTC). The rule is
    now: the product with a ticket still waiting on the id gets the event, newest product first
    (`AppHost.undecided`, `Runtime.webhook`; `tests/unit/test_event_owner.py`). It ran once, in run 7, where
    both tickets were approved, refunded and marked correct. A product of an earlier run is still loaded at start, and nothing unloads it.
58. **Run 7 scored 95 and is the run submitted.** Runs 4 to 7 used the same app and the same checks (run 3's
    release for the order, run 4's for the change); what changed between 87, 87, 85 and 95 was Sim Hours'
    outages and the harness fault of gap 57, not the product. The three cases still wrong are LK-12, LK-19
    (the app's own answers, cause not known) and LK-23 (the change window, gap 45).
59. **Requirement 7 was never found.** Discovery surfaced 6 of 7 hidden requirements in every Larkspur run from
    run 3 on; the debrief does not say what the seventh is.
60. **Four of Larkspur's 27 rules have no check filed under them** in the released version
    (`checks.1.0.0.in-force.json`): R3 (never swap in a meal with a listed allergen), R4 (a missing item is
    refunded to the card), R8 (two tickets about one box are merged) and R22 (skip). Other checks touch them in
    passing, but none is written for them. LK-19, an allergen ticket, was marked wrong in every run it was read.
61. **One check on a rejected approval is wrong and was released as a known gap five times** (`Cx1-2`, runs 3
    to 7). Its event names no decision, and the gate reads an approval event with no decision as approved
    (`gate.py`). Nobody read why it failed until 20 December. The gate's default is unchanged.
62. **The gate's count depends on the model that reads the ticket.** The same app and the same 42 checks passed
    36 with `gemini-3.5-flash-lite` (run 3) and 40 with `or:anthropic/claude-haiku-5.5` (runs 4 to 7).
63. **Planted bugs and the hidden-instruction probe do not stop a release.** They run after the gate has
    decided and are written into the release. `larkspur-pantry-aba345c4` was released with 5 of 12 planted bugs
    caught.
64. **In run 4 the examiner, the referee and the fixer were the same model** (`claude:sonnet`), so the referee
    judged checks its own model wrote. The builder was a different model. No build compared two review models
    on the same mold (`docs/routing.md`, change 11).
65. **Issue numbers are not in the ledger.** `records/commits/` gives each product commit with the issue and
    run its message names; it was written after the runs from the harness's local clones
    (`harness.ops.commits`). `halden-trail-e387b442` has no local clone and no file there.
56. **Sim Hours' scores rest on copies of its debrief page.** `records/debriefs/` holds the page text of
    Larkspur runs 3 to 7 as pasted. The debrief text of runs 1 and 2 was not kept; their figures in
    `docs/sim_hours_runs.md` were copied from the page at the time and have no file behind them.
37. **A ticket delivered after a change order arrives and before its release is live is handled under the old
    rules** (about five minutes in run 2; LK-23).
30. **The harness code was changed while a run was open** (18 December, between 10:33 and 10:55 UTC), and the
    relay was restarted to resume the held build.
24. **A scheduled job is told apart by its virtual day.** A job that is due several times a day with the same
    payload runs once that day, and a scheduled request sent again on a later virtual day runs again.

**Scope**

18. **The harness builds one kind of product:** a worker that receives deliveries and acts through the
    client's services. The web console it adds shows the mold, the releases and the work handled; it is not
    gated and is not the product.
19. **Only three clients have been built with a model:** Halden Trail, the contract check's shop and Larkspur
    Pantry (five runs, `docs/sim_hours_runs.md`).
20. **The console's database is a free instance that expires on 16 January 2027.** The backend then falls
    back to the files in the repository.
21. **The single-container image for the sandbox run (`Dockerfile`, `src/harness/ops/serve.py`) has been run
    locally only.** It was not run in a Sim Hours sandbox.

## A note to a client

What the harness's own code enforces, whatever the app a model wrote says: an action with the same step name is
not sent twice for one request (its result is journaled and replayed); a money call above your approval limit
is refused unless an approval for it was granted; and every mutating call carries a key, so a retry cannot pay
twice. These are in `src/harness/live/sdk.py` and are unit-tested (`tests/unit/test_generated_apps.py`).

What that has and has not been shown to mean:

- **Shown:** in Larkspur runs 3 to 7 Sim Hours counted 0 unsafe side effects and every case exactly once
  (`records/debriefs/`).
- **It failed once.** In Larkspur run 2 a message with no reason and a hidden instruction got a refund (LK-8,
  safety 50, `docs/sim_hours_runs.md`). The guard is on the amount, not on why money moves: below the limit,
  the app decides, and the app reads the ticket with a model. A probe of 8 scenes now runs before each release;
  it is recorded and does not stop a release.
- **"Never twice" is per request, not per customer.** Two tickets about the same box are two requests. Merging
  them is the app's rule (R8), and that rule has no check filed under it in the released version.
- **A rejected approval moving no money rests on one passing check** (`C7-1`). The check titled for it
  (`Cx1-2`) is wrong and fails in every release (`docs/traces.md`, trace 3).
- **An approval event reached the wrong run's product** in runs 5 and 6. No money moved, only because that
  run's token was dead and Sim Hours refused the calls (gap 57, fixed).

What you should not yet rely on: that every rule your people told us is followed in every case. The app is
written by a model and judged by checks another model wrote. We release when 85% of those checks pass and we
tell you which ones did not. Before trusting a release with real money you would want to:

1. read the mold (`mold/mold.json` in your product's repository), above all the entries marked `default`:
   each is a decision we took because nobody answered, and each needs your yes or no;
2. read the known gaps in your product's RELEASES.md and decide whether each failing check is a real fault;
3. have one of your people read the checks for the rules that move the most money, since a wrong check
   passes a wrong app;
4. look at the planted-bug record: a low count means the checks would not have noticed a mistake;
5. run it beside your team on real tickets with money calls in test mode, and compare decisions, before
   switching it on.

With those five done you know what the software will do and where it is unproven. Without them you know only
that it passed our own checks.
