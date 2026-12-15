"""Relay transport: the harness connects OUT to Sim Hours and long-polls for work (no public URL needed).

Loop (Factory contract v1 guide): endpoint_inbox_next -> endpoint_inbox_ack -> handle -> endpoint_reply.
Kinds: call (a contract tool), health, webhook, probe. Nothing is signed over relay; the relay key authenticates us.
Unacknowledged items are re-offered after 30 s with the same message_id, so every item is answered once and a
re-offer returns the first answer.

Real inbox item (confirmed from a live health check, see tests/fixtures/relay_health_item.json):
  {message_id, run_id, kind, sent_at, deadline, deadline_ms, delivery, tool, args}
`delivery` counts attempts (1 = first). parse_item() is the one place that knows the shape; it also tolerates a few
other field names. The worker saves the first raw item of each kind (secrets redacted) to records/relay_samples/.
"""
import asyncio
from datetime import datetime, timezone
import json
import logging
import pathlib
import re
import time

import httpx
from sqlalchemy.dialects.postgresql import insert as pg_insert

from .config import get_settings
from .front_door import FrontDoor, ToolError
from .models import WebhookSeen
from .runtime import make_door

log = logging.getLogger("harness.relay")
MAX_OUTPUT_BYTES = 64 * 1024
SAMPLES_DIR = pathlib.Path("records/relay_samples")
_SECRET_KEY = re.compile(r"token|secret|key|authorization", re.I)


class RelayError(Exception):
    pass


def redact(o):
    if isinstance(o, dict):
        return {k: ("<redacted>" if _SECRET_KEY.search(k) and isinstance(v, str) else redact(v)) for k, v in o.items()}
    if isinstance(o, list):
        return [redact(v) for v in o]
    return o


def parse_item(item: dict) -> tuple[str, str, str | None, dict]:
    """-> (message_id, kind, tool, arguments). Tolerant of field naming until the real shape is confirmed."""
    mid = item.get("message_id") or item.get("id")
    if not mid:
        raise RelayError("item has no message_id")
    kind = item.get("kind") or item.get("type") or "call"
    payload = item.get("payload") if isinstance(item.get("payload"), dict) else {}
    tool = item.get("tool") or item.get("name") or payload.get("tool") or payload.get("name")
    for src in (item, payload):
        for k in ("args", "input", "arguments", "params"):
            if isinstance(src.get(k), dict):
                return mid, kind, tool, src[k]
    return mid, kind, tool, payload if tool is None else {}


class RelayClient:
    """Minimal MCP (Streamable HTTP, JSON-RPC) client for the relay door."""

    def __init__(self, url: str, key: str, transport: httpx.AsyncBaseTransport | None = None, timeout: float = 45):
        self.url = url
        self._http = httpx.AsyncClient(transport=transport, timeout=timeout,
                                       headers={"Authorization": f"Bearer {key}",
                                                "Accept": "application/json, text/event-stream"})
        self._id = 0
        self._session: str | None = None

    async def _post(self, method: str, params: dict | None = None, notify: bool = False) -> dict | None:
        msg = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if not notify:
            self._id += 1
            msg["id"] = self._id
        headers = {"Mcp-Session-Id": self._session} if self._session else {}
        r = await self._http.post(self.url, json=msg, headers=headers)
        if r.status_code == 401:
            raise RelayError("relay key rejected (401)")
        r.raise_for_status()
        self._session = r.headers.get("mcp-session-id", self._session)
        if notify or not r.content:
            return None
        if r.headers.get("content-type", "").startswith("text/event-stream"):
            for line in r.text.splitlines():
                if line.startswith("data:"):
                    d = json.loads(line[5:].strip())
                    if d.get("id") == msg["id"]:
                        return d
            raise RelayError("no JSON-RPC answer in event stream")
        return r.json()

    async def start(self) -> None:
        await self._post("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                        "clientInfo": {"name": "verified-delivery-harness", "version": "0.1.0"}})
        await self._post("notifications/initialized", notify=True)

    async def call(self, tool: str, args: dict) -> dict:
        d = await self._post("tools/call", {"name": tool, "arguments": args})
        if "error" in d:
            raise RelayError(f"{tool}: {d['error'].get('message')}")
        res = d["result"]
        if res.get("isError"):
            raise RelayError(f"{tool}: {res.get('content')}")
        if "structuredContent" in res:
            return res["structuredContent"]
        return json.loads(res["content"][0]["text"])

    async def aclose(self) -> None:
        await self._http.aclose()


class RelayWorker:
    def __init__(self, client: RelayClient, door: FrontDoor, sessions, wait_s: int = 20, max_concurrency: int = 4):
        self.client, self.door, self.sessions, self.wait_s = client, door, sessions, wait_s
        self._sem = asyncio.Semaphore(max(max_concurrency, 8))
        self._tasks: set[asyncio.Task] = set()
        self._sampled: set[str] = set()

    # ---- polling -------------------------------------------------------------------------------------------
    async def poll_once(self) -> bool:
        """One long-poll. True if an item arrived (handled in the background, ack sent alongside)."""
        out = await self.client.call("endpoint_inbox_next", {"wait_s": self.wait_s})
        item = out.get("item")
        if not item:
            return False
        t = asyncio.create_task(self._guarded(item, time.time()))
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)
        return True

    async def drain(self) -> None:
        while self._tasks:
            await asyncio.gather(*list(self._tasks))

    async def _poller(self, stop: asyncio.Event | None) -> None:
        backoff = 1.0
        while not (stop and stop.is_set()):
            try:
                await self.poll_once()
                backoff = 1.0
                await asyncio.sleep(0)  # always yield, so handlers run even if a poll answers instantly
            except (httpx.HTTPError, RelayError) as e:
                log.warning("relay poll failed: %s (retry in %.0fs)", e, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 15)

    async def run_forever(self, stop: asyncio.Event | None = None, pollers: int = 4) -> None:
        """Several polls at once (the guide allows 4) so one slow item never delays the next."""
        await self.client.start()
        await asyncio.gather(*(self._poller(stop) for _ in range(pollers)))
        await self.drain()

    # ---- handling ------------------------------------------------------------------------------------------
    async def _guarded(self, item: dict, received: float) -> None:
        mid = item.get("message_id") or item.get("id")
        # Ack runs alongside the work: an unacked item is only re-offered after 30 s, so it must not delay the reply.
        ack = asyncio.create_task(self.client.call("endpoint_inbox_ack", {"message_id": mid}))
        async with self._sem:
            try:
                status = await self._handle(item)
            except Exception:  # never let one item kill the loop
                log.exception("relay item failed")
                status = "failed"
        try:
            await ack
        except (httpx.HTTPError, RelayError) as e:
            log.warning("ack failed for %s: %s", mid, e)
        self._log_timing(item, received, status)

    def _log_timing(self, item: dict, received: float, status: str | None) -> None:
        lag = ""
        try:
            sent = datetime.fromisoformat(item["sent_at"]).astimezone(timezone.utc).timestamp()
            lag = f"{(received - sent) * 1000:.0f}ms after sent, "
        except (KeyError, ValueError, TypeError):
            pass
        log.info("relay %s %s -> %s (%shandled in %.0fms, delivery %s)", item.get("kind"), item.get("tool") or "",
                 status, lag, (time.time() - received) * 1000, item.get("delivery"))

    def _sample(self, kind: str, item: dict) -> None:
        if kind in self._sampled:
            return
        self._sampled.add(kind)
        SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
        (SAMPLES_DIR / f"{kind}.json").write_text(json.dumps(redact(item), indent=2))

    async def _compute(self, kind: str, tool: str | None, args: dict) -> dict:
        if kind == "health":
            return await self.door.describe({})
        if kind == "probe":
            return {"ok": True}
        if kind == "webhook":  # step 6 routes these to the live version; for now acknowledge receipt
            return {"received": True}
        if kind == "call":
            fn = self.door.tools().get(tool or "")
            if fn is None:
                return {"__error__": {"code": "unknown_tool", "message": f"unknown tool {tool}"}}
            try:
                return await fn(args)
            except ToolError as e:
                return {"__error__": {"code": "invalid_input", "message": str(e)}}
        return {"__error__": {"code": "unknown_kind", "message": f"unknown kind {kind}"}}

    async def _handle(self, item: dict) -> str | None:
        try:
            mid, kind, tool, args = parse_item(item)
        except RelayError as e:
            log.error("unparseable relay item: %s", e)
            self._sample("unparseable", item)
            return "unparseable"
        self._sample(kind, item)
        if kind == "health" or (kind == "call" and tool == "describe"):
            # Pure and fast: no database. Health has a 5 s deadline and every round trip to Sim Hours costs ~0.3 s.
            res = await self.client.call("endpoint_reply", {"message_id": mid, "output": await self.door.describe({})})
            return res.get("status")
        key = f"relay:{mid}"
        async with self.sessions() as db:
            seen = await db.get(WebhookSeen, key)
        if seen is not None:  # re-offered item: first answer, nothing runs again
            reply = json.loads(seen.response)
        else:
            out = await self._compute(kind, tool, args)
            if "__error__" in out:
                reply = {"error": out["__error__"]}
            else:
                blob = json.dumps(out)
                reply = ({"output": out} if len(blob.encode()) <= MAX_OUTPUT_BYTES and "\x00" not in blob
                         else {"error": {"code": "output_invalid", "message": "output too large or has NUL"}})
            async with self.sessions() as db:
                await db.execute(pg_insert(WebhookSeen).values(webhook_id=key, response=json.dumps(reply))
                                 .on_conflict_do_nothing())
                await db.commit()
                reply = json.loads((await db.get(WebhookSeen, key)).response)
        res = await self.client.call("endpoint_reply", {"message_id": mid, **reply})
        return res.get("status")


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    s = get_settings()
    if not (s.simhours_relay_key and s.simhours_relay_url):
        raise SystemExit("SIMHOURS_RELAY_KEY and SIMHOURS_RELAY_URL must be set in .env")
    door, sessions, engine = await make_door(s)
    client = RelayClient(s.simhours_relay_url, s.simhours_relay_key)
    try:
        await RelayWorker(client, door, sessions).run_forever()
    finally:
        await client.aclose()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
