"""The factory: turns an order into a checked, released app. Nothing here knows any one client.

  pipeline.py      the stage loop for a new product and for a change order
  conversation.py  asking the client's people, and the log of what was asked and answered
  stages.py        the model-driven stages and what each is allowed to see
  gate.py          runs the examiner's checks against a build; planted bugs; what a builder may be told
  llm.py           model access: routing, fallback, metering, the budget kill switch
  ledger.py        one line per stage run
  repo.py          the product's git repository, issues and commits, under the harness's own identity
"""
