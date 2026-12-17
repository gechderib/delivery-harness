"""The interim's Halden Trail refund desk, written by hand before the factory existed.

Kept for the record of the interim run and as a reference app; BUILD_MODE=hand_desk selects it. New products
are built by harness.factory.

  policy.py / intent.py / engine.py   the rules as numbers, reading a message into flags, the pure decision
  executor.py / store.py              carrying a decision out exactly once; where decisions are kept
  discovery.py / mold.py              its fixed question list and its mold
  pipeline.py / selftest.py           its build pipeline and self-tests
"""
