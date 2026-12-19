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
   (commit `9ba74f7`). Reason: most repairs are small. Effect: in the three kept ledgers every repair ran on
   `gemini-3.5-flash` (medium); the move to hard was not triggered, so its effect is not measured.
5. **Antigravity CLI routes (`agy:`) switched off** (17 December). Reason: one build used most of a weekly
   quota. Effect: no ledger of that build was kept; no figure is claimed.
6. **Thinking effort set per difficulty** (`EFFORT` in `llm.py`: low for easy and medium, medium for hard and
   review; commit `9ba74f7`). Reason: on these models thinking tokens count against the answer's length limit,
   and a first trial returned code cut off mid-line. Effect: no file of the failed trial was kept; in the kept
   ledgers no `analyse` or `implement` stage failed.
7. **Routes to the Claude Code CLI (`claude:`) added** (19 December, after run 3). Reason: the Gemini credit and
   the OpenRouter allowance were both spent. Effect: run 4 (score 87) ran on them with OpenRouter for the reader; its ledger has 587,428 tokens in and 239,190 out for the change order and 159,652 in and 61,925 out for the first release.
