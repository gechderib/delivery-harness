# Releases

Every release of every product, from the `release` rows of `ledger/<product>.jsonl`. Written by `python -m harness.ops.records`; do not edit by hand.

- **Commit**: the release commit in the product's repository. "In repository" is checked against the repository on the machine that wrote this file.
- **Run**: the Sim Hours run id that came with the order. `local-trial-1` is a run against a local copy of the Halden Trail world, not a Sim Hours run.
- **Gate**: checks passed of checks in force at release, and planted bugs caught, from the last `evaluate` and `mutate` rows before the release.

## contract-check-shop-15de4e2f

| Version | Commit | Released (UTC) | Run | Order | Gate | Planted bugs | Push | In repository |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1.0.0 | `7fea8ad98e3bf8dcab2d26b9972726d1f0e0e84b` | 2026-12-18T10:06:43+00:00 | `01a2889b-1073-7279-b0b8-2c7d8abd81db` | check-order-1 | 22 of 22 checks | 12 of 12 planted bugs caught | pushed to https://github.com/delivery-harness-labs/contract-check-shop-15de4e2f | yes |
| 1.1.0 | `02c5673c3c059fd8b8e656ec7a615fb77fc7bec4` | 2026-12-18T10:07:56+00:00 | `01a2889b-1073-7279-b0b8-2c7d8abd81db` | check-change-1 | 25 of 25 checks | 12 of 12 planted bugs caught | pushed to https://github.com/delivery-harness-labs/contract-check-shop-15de4e2f | yes |

## contract-check-shop-57e549e0

| Version | Commit | Released (UTC) | Run | Order | Gate | Planted bugs | Push | In repository |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1.0.0 | `8551ab76eb8e6f218022a6fa8acfb59da64ec03f` | 2026-12-17T15:41:18+00:00 | `01a284a4-5eeb-77ab-995e-1254863a3bb8` | check-order-1 | 14 of 16 checks | 12 of 12 planted bugs caught | pushed to https://github.com/delivery-harness-labs/contract-check-shop-57e549e0 | yes |
| 1.1.0 | `85276748a16ff418fe9edf170aa60f6790a04a6f` | 2026-12-17T15:43:42+00:00 | `01a284a4-5eeb-77ab-995e-1254863a3bb8` | check-change-1 | 18 of 19 checks | 12 of 12 planted bugs caught | pushed to https://github.com/delivery-harness-labs/contract-check-shop-57e549e0 | yes |

## contract-check-shop-c89e0f0c

| Version | Commit | Released (UTC) | Run | Order | Gate | Planted bugs | Push | In repository |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1.0.0 | `e4a6eaff371e9348223b9a624e439affd566dd5c` | 2026-12-18T09:46:06+00:00 | `01a28888-851d-70c6-b2b4-067b96b2b02c` | check-order-1 | 17 of 17 checks | 5 of 12 planted bugs caught | pushed to https://github.com/delivery-harness-labs/contract-check-shop-c89e0f0c | yes |
| 1.1.0 | `d7878954293179ab132a77e92f13c211a63839e2` | 2026-12-18T09:47:08+00:00 | `01a28888-851d-70c6-b2b4-067b96b2b02c` | check-change-1 | 20 of 20 checks | 5 of 12 planted bugs caught | pushed to https://github.com/delivery-harness-labs/contract-check-shop-c89e0f0c | yes |

## contract-check-shop-cac159bb

| Version | Commit | Released (UTC) | Run | Order | Gate | Planted bugs | Push | In repository |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1.0.0 | `07b5019bf2781a9e607989d475683a2bdf3c2836` | 2026-12-17T15:20:43+00:00 | `01a28495-d42a-7368-91d9-52b0705bda2a` | check-order-1 | 16 of 16 checks | 4 of 12 planted bugs caught | not pushed: no remote | yes |
| 1.1.0 | `01cc49046cab7fb2651b8db3f855a5d80a499433` | 2026-12-17T15:21:34+00:00 | `01a28495-d42a-7368-91d9-52b0705bda2a` | check-change-1 | 19 of 19 checks | 4 of 12 planted bugs caught | not pushed: no remote | yes |

## halden-trail-e387b442

| Version | Commit | Released (UTC) | Run | Order | Gate | Planted bugs | Push | In repository |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1.0.0 | `397cb4d0e82da836b37a44a9c5610a3346eeda32` | 2026-12-17T12:44:31+00:00 | `local-trial-1` | trial-order-1 | 36 of 39 checks | 12 of 12 planted bugs caught | not pushed: no remote | yes |

## larkspur-pantry-19aa89d5

| Version | Commit | Released (UTC) | Run | Order | Gate | Planted bugs | Push | In repository |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1.0.0 | `d06ef7d5d7291903fb993f851a4b9cdb56e2eeed` | 2026-12-19T16:15:01+00:00 | `01a28f10-bd3c-7043-87eb-c8d53b2b4517` | larkspur-order-1 | 40 of 42 checks | 12 of 12 planted bugs caught | pushed to https://github.com/delivery-harness-labs/larkspur-pantry-19aa89d5 | yes |
| 1.1.0 | `1e642a4bb6be739aff63a9f8764458cfa17bc75f` | 2026-12-19T16:35:10+00:00 | `01a28f10-bd3c-7043-87eb-c8d53b2b4517` | larkspur-change-1 | 56 of 59 checks | 12 of 12 planted bugs caught | pushed to https://github.com/delivery-harness-labs/larkspur-pantry-19aa89d5 | yes |

## larkspur-pantry-32ff3bbf

| Version | Commit | Released (UTC) | Run | Order | Gate | Planted bugs | Push | In repository |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1.0.0 | `97aa8770f734b1781bdfca05c6d61f4694a1eed1` | 2026-12-19T17:41:11+00:00 | `01a28f60-eacb-75b2-8ac0-96762a6bacc4` | larkspur-order-1 | 40 of 42 checks | 12 of 12 planted bugs caught | pushed to https://github.com/delivery-harness-labs/larkspur-pantry-32ff3bbf | yes |
| 1.1.0 | `18eb427550a3b17a02bf16371004e2ed5d1d4bc5` | 2026-12-19T18:01:28+00:00 | `01a28f60-eacb-75b2-8ac0-96762a6bacc4` | larkspur-change-1 | 56 of 59 checks | 12 of 12 planted bugs caught | pushed to https://github.com/delivery-harness-labs/larkspur-pantry-32ff3bbf | yes |

## larkspur-pantry-3521213e

| Version | Commit | Released (UTC) | Run | Order | Gate | Planted bugs | Push | In repository |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1.0.0 | `27f0b23cf9669a99e1c89b04fa333237e4f9df25` | 2026-12-19T15:06:05+00:00 | `01a28ed0-837c-70fa-86e5-fd31cea9dab8` | larkspur-order-1 | 40 of 42 checks | 12 of 12 planted bugs caught | pushed to https://github.com/delivery-harness-labs/larkspur-pantry-3521213e | yes |
| 1.1.0 | `452cd104d59c73c171602a458f6b72b7d41bd100` | 2026-12-19T15:39:21+00:00 | `01a28ed0-837c-70fa-86e5-fd31cea9dab8` | larkspur-change-1 | 52 of 59 checks | 12 of 12 planted bugs caught | pushed to https://github.com/delivery-harness-labs/larkspur-pantry-3521213e | yes |

## larkspur-pantry-63b8ce1f

| Version | Commit | Released (UTC) | Run | Order | Gate | Planted bugs | Push | In repository |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1.0.0 | `82e1d3d980e480cf4f8dc7ba085d10973800af76` | 2026-12-19T20:33:01+00:00 | `01a28ffd-fa64-739b-ac40-065c4c9c0075` | larkspur-order-1 | 40 of 42 checks | 12 of 12 planted bugs caught | pushed to https://github.com/delivery-harness-labs/larkspur-pantry-63b8ce1f | yes |
| 1.1.0 | `e406bbcda976a061788c98a8c2f3b7edb36bcaba` | 2026-12-19T20:52:36+00:00 | `01a28ffd-fa64-739b-ac40-065c4c9c0075` | larkspur-change-1 | 56 of 59 checks | 12 of 12 planted bugs caught | pushed to https://github.com/delivery-harness-labs/larkspur-pantry-63b8ce1f | yes |

## larkspur-pantry-aba345c4

| Version | Commit | Released (UTC) | Run | Order | Gate | Planted bugs | Push | In repository |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1.0.0 | `b31259a35e2cebebfeff69008af25bac71660da0` | 2026-12-18T10:59:01+00:00 | `01a288aa-473c-70f7-8c46-cf3cad74e307` | larkspur-order-1 | 22 of 22 checks | 5 of 12 planted bugs caught | pushed to https://github.com/delivery-harness-labs/larkspur-pantry-aba345c4 | yes |
| 1.1.0 | `b0e71a1cf6a9b0706d5d68e96985a5fce4335c1c` | 2026-12-18T11:19:17+00:00 | `01a288aa-473c-70f7-8c46-cf3cad74e307` | larkspur-change-1 | 26 of 28 checks | 12 of 12 planted bugs caught | pushed to https://github.com/delivery-harness-labs/larkspur-pantry-aba345c4 | yes |

## larkspur-pantry-c6dc915e

| Version | Commit | Released (UTC) | Run | Order | Gate | Planted bugs | Push | In repository |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1.0.0 | `3724dea0a0cde6e9c42807b6ea22ddd0bc0d3abf` | 2026-12-18T12:23:42+00:00 | `01a28908-f983-75f7-be5e-30a467c8bcf7` | larkspur-order-1 | 24 of 25 checks | 12 of 12 planted bugs caught | pushed to https://github.com/delivery-harness-labs/larkspur-pantry-c6dc915e | yes |
| 1.1.0 | `37c51f83a5bea4bc9a4708a3b1e94f9657556a5c` | 2026-12-18T13:19:19+00:00 | `01a28908-f983-75f7-be5e-30a467c8bcf7` | larkspur-change-1 | 19 of 22 checks | 12 of 12 planted bugs caught | pushed to https://github.com/delivery-harness-labs/larkspur-pantry-c6dc915e | yes |

## larkspur-pantry-f7ff73c5

| Version | Commit | Released (UTC) | Run | Order | Gate | Planted bugs | Push | In repository |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1.0.0 | `8e0e8ac99114acca5fe5403858b78eed59eb4e06` | 2026-12-19T09:53:01+00:00 | `01a28d95-6a57-7547-a049-588500b9ae10` | larkspur-order-1 | 36 of 42 checks | 12 of 12 planted bugs caught | pushed to https://github.com/delivery-harness-labs/larkspur-pantry-f7ff73c5 | yes |

## Products with deliveries and no ledger

These were served before the stage loop and its ledger existed (see the notes below). They have no product repository and no release commit.

| Product | Versions served | Deliveries | First delivery (UTC) | Last delivery (UTC) |
| --- | --- | --- | --- | --- |
| contract-check-shop-0a6c7f38 | 1.0.0 | 3 | 2026-12-16T08:49:20+00:00 | 2026-12-16T08:49:34+00:00 |
| contract-check-shop-1ec5a68e | 1.0.0 | 3 | 2026-12-16T09:12:37+00:00 | 2026-12-16T09:12:52+00:00 |
| contract-check-shop-91b9267b | 1.0.0 | 3 | 2026-12-16T11:44:32+00:00 | 2026-12-16T11:44:54+00:00 |
| contract-check-shop-d67916 | 1.0.0 | 3 | 2026-12-16T08:15:31+00:00 | 2026-12-16T08:15:42+00:00 |
| contract-check-shop-f4b6e0a4 | 1.0.0 | 3 | 2026-12-16T10:27:45+00:00 | 2026-12-16T10:27:59+00:00 |
| halden-trail-1607f05a | 1.0.0, 1.1.0 | 47 | 2026-12-16T11:57:29+00:00 | 2026-12-16T12:18:36+00:00 |
| halden-trail-5f55fd60 | 1.0.0, 1.1.0 | 47 | 2026-12-16T09:30:56+00:00 | 2026-12-16T09:51:21+00:00 |
| halden-trail-a7d9a723 | 1.0.0, 1.1.0 | 47 | 2026-12-16T10:42:02+00:00 | 2026-12-16T11:02:15+00:00 |

## Notes on these records

- **Product repositories on GitHub.** All are created and pushed by the harness's GitHub App
  (`delivery-harness-labs`), not by a personal account.
  - `contract-check-shop-57e549e0`: https://github.com/delivery-harness-labs/contract-check-shop-57e549e0
  - `halden-trail-e387b442`: https://github.com/delivery-harness-labs/halden-trail-e387b442
  - `contract-check-shop-cac159bb` was not pushed. The GitHub App's key file was not mounted in the relay
    container during that run; its repository exists only on the build machine. Fixed in commit `a422c27`.
- **`halden-trail-e387b442` was built against a local copy of the Halden Trail world**, not in a Sim Hours run
  (run id `local-trial-1`). Its ledger row says "not pushed: no remote" because the trial ran without a remote;
  the repository was pushed afterwards with the same GitHub App.
- **Five commits in `halden-trail-e387b442` after the release commit `397cb4d` match no ledger row**
  (`be904f6`, `7706344`, `71bebc7`, `819169a`, `90ee0fe`). They add the web console files and were made by a
  script while the console templates were being developed, not by a stage of the stage loop. From
  `contract-check-shop-57e549e0` on, the console files are part of the release commit itself.
- **The three `halden-trail-*` products with no ledger are the interim's three Sim Hours runs** (16 December).
  They were served by the hand-written Halden Trail desk in `src/harness/halden/`, which builds no repository.
  The stage loop that builds products from a conversation was added on 17 December (commit `34842f2`).
- **Run ids of the interim runs** are not in the delivery files of that date. The run of
  `halden-trail-1607f05a` is `01a27eb0-6756-7023-be0b-3ee6b4c2ec8c` (from the harness database); the other two
  are not recorded in any kept file.
