"""The Verified Delivery Harness.

  door/     how orders and live traffic come in (Factory contract v1)
  world/    how we call the client's world (Sim Hours)
  factory/  order -> mold -> checks -> app -> gate -> release
  live/     running released versions and serving deliveries
  halden/   the interim's hand-built refund desk
  db/       tables
  ops/      operator tools
  main.py   HTTPS entrypoint; config.py   settings
"""
__version__ = "0.1.0"
