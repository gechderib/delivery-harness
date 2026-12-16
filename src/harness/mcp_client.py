"""A minimal MCP client over Streamable HTTP (JSON-RPC 2.0). Used for the relay door and for the world door."""
import json
import re

import httpx

_SECRET_KEY = re.compile(r"token|secret|key|authorization", re.I)


class McpError(Exception):
    """A failed MCP call. `code` is the tool's error code when it gave one; `status` the HTTP status."""

    def __init__(self, message: str, code: str | None = None, status: int | None = None, payload=None):
        super().__init__(message)
        self.code, self.status, self.payload = code, status, payload


def redact(o):
    """Hide anything that looks like a secret before it reaches a log or a file."""
    if isinstance(o, dict):
        return {k: ("<redacted>" if _SECRET_KEY.search(k) and isinstance(v, str) else redact(v)) for k, v in o.items()}
    if isinstance(o, list):
        return [redact(v) for v in o]
    return o


def _error_details(res: dict) -> tuple[str, str | None, object]:
    """Pull (message, code, payload) out of a tool error whose exact shape we cannot rely on."""
    content = res.get("content") or []
    text = content[0].get("text", "") if content and isinstance(content[0], dict) else ""
    payload: object = res.get("structuredContent") or text
    if not isinstance(payload, dict):
        try:
            payload = json.loads(text)
        except ValueError:
            payload = {"message": text}
    if isinstance(payload, dict):
        err = payload.get("error", payload)
        if isinstance(err, dict):
            return str(err.get("message") or text or "tool error"), err.get("code"), payload
        if isinstance(err, str):
            return err, payload.get("code"), payload
    return text or "tool error", None, payload


class McpClient:
    error_cls: type[McpError] = McpError

    def __init__(self, url: str, token: str, transport: httpx.AsyncBaseTransport | None = None, timeout: float = 45):
        self.url = url
        # Measured on a real run: a call that had to open a NEW connection took about 5 s, one on an open
        # connection 0.3 s. So connections are kept open for minutes (httpx closes idle ones after 5 s by default)
        # and opened over IPv4 only, which skips the IPv6 name lookup that stalls on some networks.
        if transport is None:
            transport = httpx.AsyncHTTPTransport(
                local_address="0.0.0.0", retries=1,
                limits=httpx.Limits(max_connections=40, max_keepalive_connections=20, keepalive_expiry=300))
        self._http = httpx.AsyncClient(transport=transport, timeout=timeout,
                                       headers={"Authorization": f"Bearer {token}",
                                                "Accept": "application/json, text/event-stream"})
        self._id = 0
        self._session: str | None = None
        self._started = False

    async def _post(self, method: str, params: dict | None = None, notify: bool = False) -> dict | None:
        msg = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if not notify:
            self._id += 1
            msg["id"] = self._id
        headers = {"Mcp-Session-Id": self._session} if self._session else {}
        r = await self._http.post(self.url, json=msg, headers=headers)
        if r.status_code in (401, 403):
            raise self.error_cls(f"key rejected ({r.status_code})", code="unauthorized", status=r.status_code)
        if r.status_code >= 400:
            raise self.error_cls(f"HTTP {r.status_code}", status=r.status_code)
        self._session = r.headers.get("mcp-session-id", self._session)
        if notify or not r.content:
            return None
        if r.headers.get("content-type", "").startswith("text/event-stream"):
            for line in r.text.splitlines():
                if line.startswith("data:"):
                    d = json.loads(line[5:].strip())
                    if d.get("id") == msg["id"]:
                        return d
            raise self.error_cls("no JSON-RPC answer in event stream")
        return r.json()

    async def start(self) -> None:
        if self._started:
            return
        await self._post("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                        "clientInfo": {"name": "verified-delivery-harness", "version": "0.1.0"}})
        await self._post("notifications/initialized", notify=True)
        self._started = True

    async def list_tools(self) -> list[dict]:
        d = await self._post("tools/list")
        if "error" in d:
            raise self.error_cls(f"tools/list: {d['error'].get('message')}")
        return d["result"]["tools"]

    async def call(self, tool: str, args: dict | None = None) -> dict:
        d = await self._post("tools/call", {"name": tool, "arguments": args or {}})
        if "error" in d:
            e = d["error"]
            raise self.error_cls(f"{tool}: {e.get('message')}", code=str(e.get("code")), payload=e)
        res = d["result"]
        if res.get("isError"):
            msg, code, payload = _error_details(res)
            raise self.error_cls(f"{tool}: {msg}", code=code, payload=payload)
        if "structuredContent" in res:
            return res["structuredContent"]
        content = res.get("content") or []
        return json.loads(content[0]["text"]) if content else {}

    async def aclose(self) -> None:
        await self._http.aclose()
