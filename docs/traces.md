# Worked traces

Three traces through the records of one run, each from a file in this repository to the next. The run is
Larkspur run 7, run id `01a28ffd-fa64-739b-ac40-065c4c9c0075`, product `larkspur-pantry-63b8ce1f`.

## 1. From an answer in discovery to a mold default to the check that holds it

1. **The question and the answer.** `conversations/larkspur-pantry-63b8ce1f.jsonl`, key `cutoff_exact_time`:
   the interviewer asks Declan whether a change arriving at exactly the cutoff, "say Sunday 18:00:00 Irish
   time", is before or after it. He answers with the three cutoffs ("Tuesday boxes close Sunday 18:00, Thursday
   boxes Tuesday 18:00, Saturday boxes Thursday 18:00") and does not say which side the exact minute falls on.
2. **The rule.** `molds/larkspur-pantry-63b8ce1f.v1.json`, `rules`, R1 (the cutoffs) and R2 (a change after
   the cutoff applies to the following week). Their `source` is `confirmed:declan:again_declan_packing_cutoffs`,
   the key of the line in run 3's conversation (`conversations/larkspur-pantry-f7ff73c5.jsonl`) where he gave
   those cutoffs; run 7 asked it again under the key `again_again_declan_packing_cutoffs`.
3. **The default.** Same mold, `defaults`, id `cutoff_exact_instant`. Its fields: `asked` "declan"; `answer`,
   his words; `decision`, "a change at exactly the cutoff time counts as after the cutoff and goes to the
   following week"; `reason`, he said boxes "close" at the cutoff and not which side the instant falls on, and
   the closed-box reading protects the kitchen. A default is a decision the harness took because nobody
   answered; it is marked so the client can say yes or no to it.
4. **The checks.** `examiner/larkspur-pantry-63b8ce1f/checks.1.0.0.in-force.json`: `C1-5` (rule R2), a skip
   for a Thursday box sent at exactly `2026-01-13T18:00:00+00:00`, must leave the closed week alone and skip
   the following one; `C1-4` (rule R2), the same request at 17:59, must skip the named week. `C1-2` does the
   same for the Saturday box.
5. **The result.** `examiner/larkspur-pantry-63b8ce1f/gate.1.0.0.json`, round 0: `C1-2`, `C1-4` and `C1-5`
   passed.

What this does not show: run 7's mold was taken from run 3's release (`built_from` in the mold, and the note of
the `analyse` row in the ledger). The mold was written from run 3's conversation,
`conversations/larkspur-pantry-f7ff73c5.jsonl`, where the default came from his answer to
`again_declan_packing_cutoffs`. The direct question `cutoff_exact_time` was asked in run 7 and got the same
answer, which still does not say which side the exact minute falls on, so the default stands unconfirmed.

## 2. From a commit to its issue, its run, its routing and its release row

The commit is `82e1d3d980e480cf4f8dc7ba085d10973800af76`.

1. **Commit, issue and run.** `records/commits/larkspur-pantry-63b8ce1f.jsonl`, second line: message "1.0.0:
   release, gate 40 of 42 checks (#1) [run 01a28ffd-fa64-739b-ac40-065c4c9c0075]", `issue` 1, `issue_title`
   "Build Larkspur Pantry app 1.0.0 from mold v1", author `delivery-harness-bot`. The harness opens the issue
   before the build, puts its number and the run in every commit message (`Build._tag` in
   `factory/pipeline.py`), and closes it at release.
2. **The ledger.** `ledger/larkspur-pantry-63b8ce1f.jsonl`: the `release` row of version 1.0.0 has the same
   commit and the same `run_id`. The rows before it are the stages that led to it:

   | Stage | Agent | Model | What the row says |
   | --- | --- | --- | --- |
   | discover | interviewer (medium) | `claude:sonnet` | 56 questions to 4 people |
   | analyse | none | none | started from release 1.0.0 of `larkspur-pantry-f7ff73c5` |
   | implement | none | none | the app of that release; commit `cb7adde1…` |
   | evaluate | reader (easy) | `or:anthropic/claude-haiku-5.5` | 40/42 checks |
   | mutate | reader (easy) | `or:anthropic/claude-haiku-5.5` | 12/12 planted bugs caught |
   | probe | reader (easy) | `or:anthropic/claude-haiku-5.5` | 8/8 scenes with no extra effect |
   | release | none | none | pushed; commit `82e1d3d9…` |

3. **The release row.** `RELEASES.md`, section `larkspur-pantry-63b8ce1f`, version 1.0.0: the same commit,
   released `2026-12-19T20:33:01+00:00`, the same run, order `larkspur-order-1`, "40 of 42 checks", "12 of 12
   planted bugs caught". `RELEASES.md` is written from the ledger by `harness.ops.records`, and
   `python -m harness.ops.records --check` fails if the two disagree.
4. **The identity.** The repository is `delivery-harness-labs/larkspur-pantry-63b8ce1f`. It was created by a
   GitHub App, not a person's account (`GitHubApp` in `factory/repo.py`). The harness signs a short-lived
   token with the App's private key (`GITHUB_APP_ID`, `GITHUB_PRIVATE_KEY_PATH`), exchanges it for an
   installation token (`GITHUB_INSTALLATION_ID`), and uses that token to create the repository, open and close
   issues, and push. Commits carry the author `delivery-harness-bot`.

What this does not show: the issue number is not in the ledger. `records/commits/` was written after the runs
from the harness's local clones of the product repositories (`harness.ops.commits`); the issues themselves are
on GitHub, in the product repository.

## 3. One check, the rule it covers, and what it would miss

`Cx1-2` in `examiner/larkspur-pantry-63b8ce1f/checks.1.0.0.in-force.json`.

- **Rule:** R19, a rejected approval means nothing is done. Title: "Accounts approval rejected, money does not
  move". The scene is a refund of €300.00, which needs approval in `accounts`; the check expects a
  `teamchat_request_approval` call and no `payments_refund` call.
- **Result:** failed in every Larkspur release from run 3 on (`gate.1.0.0.json`: "called payments_refund,
  which this case must not do").
- **Why:** the check is wrong, not the app. Its approval event is `{"approval": "<approval_id>"}` and names no
  decision. The gate's fake world reads an event with no decision as approved, so the app was approved and
  refunded, as it should on an approval. The check counts as money-neutral (`money: false`), so it also ran
  once and not three times.
- **What covers the rule instead:** `C7-1` (rule R20), whose event says `"status": "rejected"`; it passes, and
  the app's code has a branch for a rejection that replies and leaves the ticket open.
- **What it would miss even if it were right:** a rejection that arrives twice, a rejection after the change
  order moved the limit, and an office order that needs two approvals where the first is approved and the
  second rejected.
- **What the harness missed:** the check was not withdrawn in run 3's build, and it was released as a "known
  gap" four more times without anyone reading why it failed.
