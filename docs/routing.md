## Routing

Each stage is given to a named agent; each agent has a difficulty; `MODEL_ROUTES` turns a difficulty into a
model, with a second model to fall back on (`src/harness/factory/agents.py`, `src/harness/factory/llm.py`,
`src/harness/config.py`). The ledger writes the agent, difficulty and model of every stage run.

| Agent | Stage | Difficulty | Route (first choice, fallback) |
| --- | --- | --- | --- |
| interviewer | discover | medium | gemini-3.5-flash, gemini-3.8-flash |
| explorer | explore | easy | gemini-3.5-flash-lite, gemini-3.1-flash-lite |
| analyst | analyse | hard | gemini-4-hydrogen, gemini-3.1-pro-preview |
| builder | implement | hard | gemini-4-hydrogen, gemini-3.1-pro-preview |
| examiner | examine | review | gemini-3.1-pro-preview, gemini-3.8-flash |
| fixer | repair | medium, moved to hard when a repair does not help | gemini-3.5-flash, then gemini-4-hydrogen |
| referee | referee | review | gemini-3.1-pro-preview, gemini-3.8-flash |
| reader | evaluate, mutate, live deliveries | easy | gemini-3.5-flash-lite, gemini-3.1-flash-lite |

The table above is the route of the Halden Trail build, the contract checks and Larkspur runs 1 and 2. Larkspur
runs 4 to 7 ran on the routes below (`MODEL_ROUTES` in `.env`; the `model` column of their ledgers shows them).
Run 3 was in between: OpenRouter models first on hard and review, Gemini as fallback (change 8).

| Difficulty | Agents | Route in runs 4 to 7 (first choice, fallback) |
| --- | --- | --- |
| easy | explorer, reader | `or:anthropic/claude-haiku-5.5`, `claude:haiku` |
| medium | interviewer, fixer | `claude:sonnet` |
| hard | analyst, builder | `claude:opus`, `claude:sonnet` |
| review | examiner, referee | `claude:sonnet`, `claude:opus` |

### Routing changes, with reason and effect

Only effects that a kept file shows are given a figure. Where the trial that motivated a change left no file
in this repository, that is said, and no figure is claimed.

1. **One model for everything → a route per difficulty** (commit `9ba74f7`, 17 December).
   Reason: reading a ticket and writing the app are not the same risk; a strong model on every call spends the
   budget on lookups. Effect, from `ledger/halden-trail-e387b442.jsonl`: of 321 model calls in the build, 277
   (evaluate, mutate, explore) ran on the easy route, 9 on medium (discover, repair), 33 on review (examine,
   referee) and 2 on hard (analyse, implement). The 6 repairs on the medium route raised the gate from 11 of 39
   checks to 36 of 39.
2. **The examiner and referee use a different model from the builder** (the `review` route, commit `9ba74f7`).
   Reason: a check written by the model that wrote the code repeats its reading of the rules. Effect: in every
   ledger file the `examine` and `referee` rows name `gemini-3.1-pro-preview` and the `implement` rows name
   `gemini-4-hydrogen`. Whether this catches more faults than one shared model was not measured.
3. **`gemini-4-carbon` removed from the review route** (17 December, same commit).
   Reason: in a trial it did not answer an examiner batch within the 180-second limit. Effect: no file of that
   trial was kept, so no figure is claimed. In the kept ledgers the examine stage on `gemini-3.1-pro-preview`
   took 49 s (`halden-trail-e387b442`) and 28 s (`contract-check-shop-cac159bb`, first build). In
   `contract-check-shop-57e549e0` the first build's examine stage took 261 s and its row names both
   `gemini-3.1-pro-preview` and the fallback `gemini-3.8-flash`: the first choice failed on at least one call
   and the fallback answered. The stage's time still varies widely.
4. **The fixer starts at medium and is moved to hard only when a repair passes no more checks than before**
   (commit `9ba74f7`). Reason: most repairs are small. Effect: in the Halden and contract-check ledgers every
   repair ran on `gemini-3.5-flash` (medium) and the move was not triggered. It was triggered in the first three
   Larkspur builds, and the `repair` rows there name `gemini-4-hydrogen` with difficulty `hard`. The gate
   counts before and after each repair, from the `evaluate` notes of the ledgers:

   | Ledger | Repairs on medium | Repairs on hard |
   | --- | --- | --- |
   | `larkspur-pantry-aba345c4` | 7→10 of 25, 10→11 of 24, 11→11 of 24 | 11→10 of 24, 10→13 of 24 |
   | `larkspur-pantry-c6dc915e` | 18→20 of 29, 20→15 of 26 | 15→22 of 26, 22→24 of 25 |
   | `larkspur-pantry-f7ff73c5` | 29→28 of 51 | 29→29 of 42, 29→36 of 42, 36→36 of 42 |

   Read plainly: the medium fixer's later repairs gained nothing or lost checks (two of six went down), and the
   builds reached their release counts only after the move to hard. The hard fixer is not reliable either: one
   of its seven repairs lost a check and two changed nothing. In run 4 the fixer on `claude:sonnet` (medium)
   took the change order from 50 to 56 of 60 and then down to 52 of 59 with its second repair; the harness kept
   the better build. The counts are not like for like across rows, because the referee withdraws checks
   between rounds.
5. **Antigravity CLI routes (`agy:`) switched off** (17 December). Reason: one build used most of a weekly
   quota. Effect: no ledger of that build was kept; no figure is claimed.
6. **Thinking effort set per difficulty** (`EFFORT` in `llm.py`: low for easy and medium, medium for hard and
   review; commit `9ba74f7`). Reason: on these models thinking tokens count against the answer's length limit,
   and a first trial returned code cut off mid-line. Effect: no file of the failed trial was kept; in the kept
   ledgers no `analyse` or `implement` stage failed.
7. **Routes to the Claude Code CLI (`claude:`) added** (19 December, after run 3). Reason: the Gemini credit was
   spent and the OpenRouter allowance could not pay for a build. Effect, from
   `ledger/larkspur-pantry-3521213e.jsonl` (run 4): the change order was analysed and built on `claude:opus` and
   examined, repaired and refereed on `claude:sonnet`; its first gate pass was 50 of 60 checks and it was
   released at 52 of 59 with 12 of 12 planted bugs caught. The Gemini-built change orders of runs 1 and 2 were
   released at 26 of 28 and 19 of 22. These are different check sets, so the three are not a like-for-like
   comparison. Cost: the CLI reports tokens and no price, so these rows carry `cost_usd` 0 (CLAIMS gap 44).
   The change order of run 4 used 587,428 tokens in and 239,190 out.
8. **OpenRouter added as a second provider, with a spending cap per order** (18 December, after run 2;
   `OPENROUTER_ORDER_USD`). Reason: run 2 scored 65 with a mold of 13 rules; a stronger analyst and builder were
   wanted for the first build. Effect, from `ledger/larkspur-pantry-f7ff73c5.jsonl` (run 3): the analyst on
   `or:anthropic/claude-sonnet-5.5` wrote 27 rules against 13 in run 2 and 11 in run 1, the examiner wrote 51
   checks against 29, and the build was released at 36 of 42. Recorded cost $1.26: analyse $0.61, implement
   $0.47, examine $0.15. Negative effects: the cap of $0.75 did not hold, because calls running side by side
   each passed the test before any was billed (CLAIMS gap 38, fixed since); the build used 821,140 tokens in and
   372,729 out against 309,228 and 181,721 in run 2; and with the money gone the change order of run 3 failed in
   `analyse` (its ledger row is a `ModelError`) and run 3 scored 63.
9. **The reader moved from `gemini-3.5-flash-lite` to `or:anthropic/claude-haiku-5.5`** (19 December, run 4).
   Reason: the Gemini credit was spent, and the reader is the one agent the serving app cannot do without.
   Effect: the same app and the same 42 checks were gated five times. With the Gemini reader in run 3 the last
   round passed 36 of 42 (`ledger/larkspur-pantry-f7ff73c5.jsonl`); with the Haiku reader in runs 4, 5, 6 and 7
   the first round passed 40 of 42 each time. So four checks changed side with the reader alone. This also
   shows a weakness: the gate's count depends on the model that reads the ticket, not only on the app. Cost of
   one gate pass of 42 checks: 40 calls, $0.008. Cost of reading the tickets of a whole shift in run 7: 299
   calls, $0.05 (`deliveries/larkspur-pantry-63b8ce1f.jsonl`).
10. **A repeated order starts from its last release, and a repeated change order from its earlier release**
   (19 December; `last_release`, `last_change` in `factory/pipeline.py`). Reason: the same order arrived in
   every run, and rebuilding it cost the most and decided the least. Effect: `analyse` and `implement` rows
   with 0 model calls in the ledgers of runs 4 to 7. First build: 821,140 tokens in (run 3) against 88,441
   (run 7). Change order: 587,428 tokens in (run 4) against 116,850 (run 7), and live about two and a half
   minutes after it arrived where run 4 took 15. What it did not gain: the mold is run 3's, so the answers of
   later runs were recorded and not used; the same two failing checks were released four times; and the scores
   of runs 4 to 7 (87, 87, 85, 95) follow Sim Hours' outages and one harness fault, not this rule.
11. **Review models compared, as far as the kept ledgers allow.** No build was run twice on the same mold with
   two review models, so this is a table of what each did, not a controlled comparison.

   | Ledger, order | Examiner and referee | Checks written | First gate pass | Failing checks the referee withdrew as wrong | Planted bugs caught |
   | --- | --- | --- | --- | --- | --- |
   | `larkspur-pantry-aba345c4`, first build | `gemini-3.1-pro-preview` | 25 for 11 rules | 7 of 25 | 1 of 15, then 1 of 1 | 5 of 12 |
   | `larkspur-pantry-c6dc915e`, first build | `gemini-3.1-pro-preview` | 29 for 13 rules | 18 of 29 | 3 of 9, then 1 of 3 | 12 of 12 |
   | `larkspur-pantry-f7ff73c5`, first build | `gemini-3.1-pro-preview` | 51 for 27 rules | 29 of 51 | 9 of 22, then 0 of 1 | 12 of 12 |
   | `larkspur-pantry-3521213e`, change order | `claude:sonnet` | 29 for 6 rules | 50 of 60 | 1 of 4 | 12 of 12 |

   What it shows: with the Gemini review model the referee judged 15 of 51 failing checks to be wrong checks;
   with `claude:sonnet` 1 of 4. That is too few cases, on different orders, to say which reviews better. One
   thing is worse in the `claude:sonnet` row: examiner and referee were the same model, and the fixer was too,
   so the referee judged checks its own model had written. The builder was a different model (`claude:opus`)
   in every row.

