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
