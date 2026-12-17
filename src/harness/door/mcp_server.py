"""Minimal MCP server over HTTP (JSON-RPC 2.0): initialize, ping, tools/list, tools/call."""
import json

from harness.door.front_door import FrontDoor, ToolError

PROTOCOL_VERSION = "2025-03-26"
_OBJ = {"type": "object"}

TOOL_SPECS = [
    {"name": "describe", "description": "Identify this harness (contract v1).",
     "inputSchema": {**_OBJ, "properties": {}}},
    {"name": "submit_order", "description": "Place an order (new product or change). Same order_id twice is one order.",
     "inputSchema": {**_OBJ, "required": ["order_id", "run_id", "kind", "client_name", "request_text", "world"],
                     "properties": {"order_id": {"type": "string"}, "run_id": {"type": "string"},
                                    "kind": {"enum": ["new_product", "change"]}, "product_id": {"type": "string"},
                                    "client_name": {"type": "string"}, "request_text": {"type": "string"},
                                    "world": _OBJ, "virtual_now": {"type": "string"}, "model_gateway": _OBJ}}},
    {"name": "order_status", "description": "State of an order.",
     "inputSchema": {**_OBJ, "required": ["order_id"], "properties": {"order_id": {"type": "string"}}}},
    {"name": "deliver", "description": "Live request for a product. Same request_id twice returns the first result.",
     "inputSchema": {**_OBJ, "required": ["product_id", "request_id", "kind"],
                     "properties": {"product_id": {"type": "string"}, "request_id": {"type": "string"},
                                    "kind": {"type": "string"}, "virtual_now": {"type": "string"},
                                    "payload": _OBJ}}},
]


def _ok(id_, result): return {"jsonrpc": "2.0", "id": id_, "result": result}
def _err(id_, code, msg): return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": msg}}


async def handle_message(msg: dict, door: FrontDoor) -> dict | None:
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or "method" not in msg:
        return _err(msg.get("id") if isinstance(msg, dict) else None, -32600, "invalid request")
    id_, method, params = msg.get("id"), msg["method"], msg.get("params") or {}
    if "id" not in msg:  # notification: no reply
        return None
    if method == "initialize":
        return _ok(id_, {"protocolVersion": PROTOCOL_VERSION, "capabilities": {"tools": {}},
                         "serverInfo": {"name": door.settings.harness_name, "version": "0.1.0"}})
    if method == "ping":
        return _ok(id_, {})
    if method == "tools/list":
        return _ok(id_, {"tools": TOOL_SPECS})
    if method == "tools/call":
        fn = door.tools().get(params.get("name"))
        if fn is None:
            return _err(id_, -32602, f"unknown tool {params.get('name')}")
        try:
            out = await fn(params.get("arguments") or {})
            return _ok(id_, {"content": [{"type": "text", "text": json.dumps(out)}],
                             "structuredContent": out, "isError": False})
        except ToolError as e:
            return _ok(id_, {"content": [{"type": "text", "text": str(e)}], "isError": True})
    return _err(id_, -32601, f"method not found: {method}")
