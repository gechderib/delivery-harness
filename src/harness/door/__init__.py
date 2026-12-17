"""The front door: how orders and live traffic come in.

  front_door.py   the four Factory contract v1 tools (describe, submit_order, order_status, deliver)
  mcp_server.py   the MCP protocol around them, for a direct HTTPS call
  security.py     checks that an HTTPS call really came from Sim Hours
  relay.py        the worker that fetches calls from Sim Hours' relay when we have no public address
"""
