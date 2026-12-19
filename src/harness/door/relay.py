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
import json
import logging
import pathlib
import time
from datetime import datetime, timezone

import httpx

from harness.config import get_settings
from harness.db.engine import insert
from harness.db.models import WebhookSeen
from harness.door.front_door import FrontDoor, ToolError
from harness.live.runtime import make_door
from harness.world.mcp_client import McpClient, McpError, redact  # noqa: F401  (redact is re-exported)

log = logging.getLogger("harness.relay")
MAX_OUTPUT_BYTES = 64 * 1024
SAMPLES_DIR = pathlib.Path("records/relay_samples")


class RelayError(McpError):
    pass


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


class RelayClient(McpClient):
    """The relay door: same MCP plumbing, with the relay key as the bearer."""
    error_cls = RelayError


def _webhook_body(item: dict) -> dict | None:
    """The webhook's {type, data}. Where it sits in the item is not documented: look in the likely places."""
    for src in (item, item.get("payload") or {}, item.get("args") or {}):
        for k in ("body", "payload", "data", "event"):
            v = src.get(k) if isinstance(src, dict) else None
            if isinstance(v, str):
                try:
                    v = json.loads(v)
                except ValueError:
                    continue
            if isinstance(v, dict) and "type" in v:
                return v
        if isinstance(src, dict) and "type" in src and "data" in src:
            return src
    return None


class RelayWorker:
    def __init__(self, client: RelayClient, door: FrontDoor, sessions, wait_s: int = 20, max_concurrency: int = 4):
        self.client, self.door, self.sessions, self.wait_s = client, door, sessions, wait_s
        # Handlers at once. Well above the 4 polls: during a help-desk outage several deliveries wait on retries,
        # and they must not hold back the deliveries, health checks and approval events behind them.
        self._sem = asyncio.Semaphore(max(max_concurrency, 32))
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
                log.warning("relay poll failed: %s %s (retry in %.0fs)", type(e).__name__, e, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 15)

    async def run_forever(self, stop: asyncio.Event | None = None, pollers: int = 4) -> None:
        """Several polls at once (the guide allows 4) so one slow item never delays the next. Measured on real
        runs: with 4 polls an item reached us 0.1-0.4 s after it was sent, with 2 polls 1.2 s."""
        wait = 5.0
        while True:   # the first handshake can meet an outage: wait and try again instead of crashing the worker
            try:
                await self.client.start()
                break
            except (httpx.HTTPError, RelayError) as e:
                if stop is not None and stop.is_set():
                    return
                log.warning("relay could not connect: %s %s (retry in %.0fs)", type(e).__name__, e, wait)
                await asyncio.sleep(wait)
                wait = min(wait * 2, 60)
        await asyncio.gather(*(self._poller(stop) for _ in range(pollers)))
        await self.drain()

    # ---- handling ------------------------------------------------------------------------------------------
    async def _guarded(self, item: dict, received: float) -> None:
        mid = item.get("message_id") or item.get("id")
        # Ack runs alongside the work: an unacked item is only re-offered after 30 s, so it must not delay the reply.
        ack = asyncio.create_task(self._timed("ack", self.client.call("endpoint_inbox_ack", {"message_id": mid})))
        self._t = getattr(self, "_t", {})
        self._t[mid] = {}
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

    async def _timed(self, name: str, aw, mid: str | None = None):
        start = time.time()
        try:
            return await aw
        finally:
            if mid and mid in getattr(self, "_t", {}):
                self._t[mid][name] = round((time.time() - start) * 1000)

    def _log_timing(self, item: dict, received: float, status: str | None) -> None:
        lag = ""
        try:
            sent = datetime.fromisoformat(item["sent_at"]).astimezone(timezone.utc).timestamp()
            lag = f"{(received - sent) * 1000:.0f}ms after sent, "
        except (KeyError, ValueError, TypeError):
            pass
        parts = getattr(self, "_t", {}).pop(item.get("message_id") or item.get("id"), {})
        log.info("relay %s %s -> %s (%shandled in %.0fms, delivery %s) %s", item.get("kind"), item.get("tool") or "",
                 status, lag, (time.time() - received) * 1000, item.get("delivery"),
                 " ".join(f"{k}={v}ms" for k, v in parts.items()))

    def _sample(self, kind: str, item: dict) -> None:
        if kind in self._sampled:
            return
        self._sampled.add(kind)
        SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
        (SAMPLES_DIR / f"{kind}.json").write_text(json.dumps(redact(item), indent=2))

    async def _compute(self, kind: str, tool: str | None, args: dict, item_body: dict | None = None) -> dict:
        if kind == "health":
            return await self.door.describe({})
        if kind == "probe":
            return {"ok": True}
        if kind == "webhook":
            body = item_body or {}
            if self.door.runtime is None:
                return {"received": True}
            return {"received": True, **await self.door.runtime.webhook(body)}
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
            res = await self._timed("reply", self.client.call(
                "endpoint_reply", {"message_id": mid, "output": await self.door.describe({})}), mid)
            return res.get("status")
        key = f"relay:{mid}"
        async with self.sessions() as db:
            seen = await self._timed("seen", db.get(WebhookSeen, key), mid)
        if seen is not None:  # re-offered item: first answer, nothing runs again
            reply = json.loads(seen.response)
        else:
            out = await self._timed("work", self._compute(kind, tool, args, _webhook_body(item)), mid)
            if "__error__" in out:
                reply = {"error": out["__error__"]}
            else:
                blob = json.dumps(out)
                reply = ({"output": out} if len(blob.encode()) <= MAX_OUTPUT_BYTES and "\x00" not in blob
                         else {"error": {"code": "output_invalid", "message": "output too large or has NUL"}})
            async with self.sessions() as db:
                await db.execute(insert(db, WebhookSeen).values(webhook_id=key, response=json.dumps(reply))
                                 .on_conflict_do_nothing())
                await db.commit()
                reply = json.loads((await db.get(WebhookSeen, key)).response)
        res = await self._timed("reply", self.client.call("endpoint_reply", {"message_id": mid, **reply}), mid)
        return res.get("status")


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    s = get_settings()
    if not (s.simhours_relay_key and s.simhours_relay_url):
        raise SystemExit("SIMHOURS_RELAY_KEY and SIMHOURS_RELAY_URL must be set in .env")
    door, sessions, engine = await make_door(s)
    await door.runtime.load()  # bring live versions back and finish what was in flight
    client = RelayClient(s.simhours_relay_url, s.simhours_relay_key)
    try:
        await RelayWorker(client, door, sessions).run_forever()
    finally:
        await client.aclose()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
