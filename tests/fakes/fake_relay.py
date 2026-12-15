"""A fake Sim Hours relay door (MCP JSON-RPC) for tests. Item shape = our best reading of the guide."""
import json

import httpx


class FakeRelay:
    def __init__(self, key="swrelay.v1.test"):
        self.key, self.queue, self.acked, self.replies, self.initialized = key, [], [], [], False

    def push(self, **item):
        self.queue.append(item)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def _handle(self, req: httpx.Request) -> httpx.Response:
        if req.headers.get("authorization") != f"Bearer {self.key}":
            return httpx.Response(401)
        m = json.loads(req.content)
        if m["method"] == "notifications/initialized":
            self.initialized = True
            return httpx.Response(202)
        if m["method"] == "initialize":
            return self._ok(m, {"protocolVersion": "2025-03-26", "capabilities": {}, "serverInfo": {"name": "fake"}})
        assert m["method"] == "tools/call"
        name, args = m["params"]["name"], m["params"]["arguments"]
        if name == "endpoint_inbox_next":
            return self._ok(m, {"item": self.queue.pop(0) if self.queue else None})
        if name == "endpoint_inbox_ack":
            self.acked.append(args["message_id"])
            return self._ok(m, {"acked": True})
        if name == "endpoint_reply":
            dup = any(r["message_id"] == args["message_id"] for r in self.replies)
            self.replies.append(args)
            return self._ok(m, {"status": "duplicate" if dup else "accepted"})
        return httpx.Response(400)

    @staticmethod
    def _ok(m, structured):
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": m["id"], "result": {
            "content": [{"type": "text", "text": json.dumps(structured)}],
            "structuredContent": structured, "isError": False}})
