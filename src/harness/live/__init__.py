"""Live operation: running released versions and carrying each delivery through them.

  runtime.py   which version of each product is live, the traffic channel, the blue-green switch, restart recovery
  apphost.py   loads generated code (after a static safety check) and serves deliveries, approvals and repeats
  sdk.py       what a generated app runs on: exactly-once actions, remembered reads, approvals, the money guard
"""
