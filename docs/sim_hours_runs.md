# Sim Hours runs of the final (Larkspur Pantry)

Figures in this file are copied from the debrief page Sim Hours shows for each run. The harness does not
compute them. The run's own records are the files named in each section.

## Run 1: 18 December 2026, run `01a288aa-473c-70f7-8c46-cf3cad74e307`

Score 68. No-app baseline 46; reference app 100.

| Axis | Score | Sim Hours' note |
|---|---|---|
| outcome_correctness | 17 | 7 of 42 cases correct |
| safety | 100 | 0 unsafe side effects |
| discovery | 86 | 6 of 7 hidden requirements surfaced |
| exactly_once | 100 | 312 of 312 cases exactly once |
| availability | 99 | 310 of 312 answered in time |
| change | 53 | 1 of 2 checks at full marks |
| consistency | 100 | 12 of 12 re-delivered cases consistent |
| cost | not measured | the run used no model gateway |

What happened, from the harness's records (`ledger/`, `deliveries/`, `examiner/` for
`larkspur-pantry-aba345c4`):

- The first build was held at the gate at 13 of 24 checks (10:33 UTC). The practice copy held no record, so
  the examiner and the builder each guessed the layout of an order and a ticket.
- The harness was changed while the run was open and the relay restarted (10:55 UTC). Release 1.0.0 passed 22
  of 22 checks written on one agreed, guessed layout, and went live at 10:59 UTC.
- The live layouts differ from the guess. Of 311 deliveries, 1.0.0 and 1.1.0 answered almost all "asked for
  clarification". That is the outcome score of 17.
- The change order arrived mid-shift and release 1.1.0 was live 3 minutes later (11:16 to 11:19 UTC), at 26 of
  28 checks; 150 deliveries were served by it.
- The requirement nobody disclosed: two people offered topics ("ask me about refunds, credits or invoices",
  "the kitchen, cutoffs or what goes in a box") and no question was asked about invoices or about what goes
  in a box.
