"""Client for the world's MCP door (Sim Hours' simulated client systems).

Two tokens, two roles (Factory contract v1 guide):
  factory_token  discovery, the PRACTICE copy of the services, release calls (Phase 1)
  app_token      the LIVE copy of the services (Phase 2); this is the deployed app's credential

Every mutating call takes an idempotency_key; a repeat answers the first result and changes nothing, so retrying
is always safe. Amounts are US cents. Channel names are written without '#'.
Raw requests and answers are appended to a JSONL log with secrets redacted, so a real run teaches us the real shapes.
"""
import asyncio
import random
import hashlib
import json
import logging
import pathlib
import time

import httpx

from harness.world.mcp_client import McpClient, McpError, redact

log = logging.getLogger("harness.world")
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


# Refusals: the world understood the call and said no. Retrying cannot change the answer.
FINAL = ("not_found", "unknown", "exceeds_remaining", "out_of_stock", "ticket_merged", "merged", "not_allowed",
         "phase_closed", "invalid", "unauthorized", "forbidden", "too_long", "question_limit", "build_not_complete",
         "synthetic_url", "validation", "required", "-326", "has ended", "run_ended")


class WorldError(McpError):
    def is_a(self, *names: str) -> bool:
        """True if this error is one of the named refusals. The code is checked first; when the world gave no
        code, the message is searched, because the exact error shape is not documented."""
        code = (self.code or "").lower()
        if code:
            return any(n in code for n in names)
        return any(n in str(self).lower() for n in names)

    @property
    def retryable(self) -> bool:
        """A service blip (help desk 503, timeout, an error we do not recognise) is worth retrying: every
        mutating call carries an idempotency key, so a retry cannot act twice. A refusal is final."""
        text = f"{self.code or ''} {self}".lower()
        if self.status in RETRYABLE_STATUS or "503" in text or "unavailable" in text or "timeout" in text \
                or "temporar" in text:
            return True
        if self.status in (401, 403):
            return False
        return not any(n in (self.code or str(self)).lower() for n in FINAL)


TRANSIENT = ("unavailable", "timeout", "timed_out", "temporar", "overload", "busy", "rate_limit", "too_many",
             "network", "503", "502", "504", "429", "try_again", "retry")


def is_transient(err: "WorldError") -> bool:
    """For clients we have never met: only what plainly looks like an outage is retried. Any other coded answer
    is the world saying no, and the app must hear it at once (Halden's `retryable` assumes the opposite)."""
    text = f"{err.code or ''} {err}".lower()
    return err.status in RETRYABLE_STATUS or any(t in text for t in TRANSIENT)


_FINE = ("", "ok", "success", "accepted", "replayed", "duplicate", "pending", "queued", "created", "sent")


def unwrap(tool: str, out):
    """The world wraps every answer (seen on a real run):
        factory tools   {"ok": true, "data": {...}, "error": null, "grade": null}
        service tools   {"ok": true, "data": {"status": "ok", "replayed": false, "response": {...}, "tool": "..."}}
    Callers get the inner object. A wrapped failure becomes a WorldError with the world's code."""
    if not (isinstance(out, dict) and "ok" in out and ("data" in out or "error" in out)):
        return out
    if out.get("ok") is False or out.get("error"):
        raise _wrapped_error(tool, out.get("error"), out)
    data = out.get("data")
    if isinstance(data, dict) and "response" in data and ("tool" in data or "status" in data):
        status = str(data.get("status") or "").lower()
        resp = data.get("response")
        if status not in _FINE:
            raise _wrapped_error(tool, data.get("error") or resp or status, data, status)
        return resp if isinstance(resp, dict) else {"value": resp}
    return data if isinstance(data, dict) else {"value": data}


def _wrapped_error(tool: str, err, payload, status: str = "") -> "WorldError":
    code, msg = None, ""
    if isinstance(err, dict):
        code = err.get("code") or err.get("error") or err.get("reason")
        msg = err.get("message") or err.get("detail") or ""
    elif err:
        msg = str(err)
    code = str(code or status or (msg if msg and " " not in msg else "") or "world_error")
    return WorldError(f"{tool}: {msg or code}", code=code, payload=payload)


def idem_key(*parts) -> str:
    """Deterministic key: the same decision always gets the same key, so a retry or a repeated event cannot
    move money twice. Example: idem_key('refund', ticket_id, line_id)."""
    raw = ":".join(str(p) for p in parts)
    return f"{raw[:60]}:{hashlib.sha1(raw.encode()).hexdigest()[:10]}"


def is_real_world_url(url: str) -> bool:
    """During Check contract the world url is synthetic ('check-mcp_url'); never call it."""
    return url.startswith("https://")


class WorldClient(McpClient):
    error_cls = WorldError

    def __init__(self, mcp_url: str, token: str, *, transport: httpx.AsyncBaseTransport | None = None,
                 retries: int = 3, backoff: float = 0.5, log_path: str | pathlib.Path | None = None,
                 timeout: float = 30, transient_only: bool = False, slots: int = 16):
        self._slots = asyncio.Semaphore(slots)  # calls in flight at once; a backlog resuming must not flood a client
        self.ended = False                      # set when the client's services say the run has ended
        self.transient_only = transient_only  # generated apps: retry outages only (see is_transient)
        if not is_real_world_url(mcp_url):
            raise WorldError(f"refusing to call a synthetic world url: {mcp_url!r}", code="synthetic_url")
        super().__init__(mcp_url, token, transport=transport, timeout=timeout)
        self.retries, self.backoff = retries, backoff
        self.log_path = pathlib.Path(log_path) if log_path else None
        self.calls = 0

    def _record(self, tool: str, args: dict, outcome: dict, ms: float) -> None:
        if not self.log_path:
            return
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a") as f:
            f.write(json.dumps(redact({"t": time.time(), "tool": tool, "args": args, "ms": round(ms),
                                       **outcome})) + "\n")

    async def call(self, tool: str, args: dict | None = None) -> dict:
        args = args or {}
        for attempt in range(self.retries + 1):
            if self.ended:  # nobody is left to answer: say so at once and send nothing
                raise WorldError(f"{tool}: the run has ended", code="run_ended")
            start = time.time()
            try:
                async with self._slots:  # held for one try only, never across the wait before the next
                    await self.start()  # lazy: the live (app) token only works once the shift is open
                    raw = await super().call(tool, args)
                self.calls += 1
                self._record(tool, args, {"ok": True, "result": raw}, (time.time() - start) * 1000)  # raw, as sent
                return unwrap(tool, raw)
            except (WorldError, httpx.HTTPError) as e:
                err = e if isinstance(e, WorldError) else WorldError(f"{tool}: {e}", code="network")
                if "run has ended" in str(err).lower() or (err.code or "").lower() == "run_ended":
                    self.ended = True
                self._record(tool, args, {"ok": False, "code": err.code, "error": str(err)},
                             (time.time() - start) * 1000)
                again = is_transient(err) if self.transient_only else err.retryable
                retry = (again or isinstance(e, httpx.HTTPError)) and attempt < self.retries
                if not retry:
                    raise err
                log.warning("%s failed (%s), retry %d/%d", tool, err, attempt + 1, self.retries)
                # jitter: deliveries that failed together do not all come back together
                await asyncio.sleep(self.backoff * (2 ** attempt) * random.uniform(0.6, 1.0))
        raise AssertionError("unreachable")

    # ---- discovery and release (factory token) ---------------------------------------------------------------
    async def view(self) -> dict:
        return await self.call("view")

    async def ask_person(self, persona_id: str, question: str) -> dict:
        return await self.call("ask_person", {"persona_id": persona_id, "question": question[:500]})

    async def practice_reset(self, instance=None) -> dict:
        return await self.call("practice_reset", {"instance": instance} if instance else {})

    async def mark_build_complete(self, order_id: str, release: dict) -> dict:
        return await self.call("mark_build_complete", {"order_id": order_id, "release": release})

    async def report_change_live(self, order_id: str, version: str, commit_sha: str | None = None,
                                 endpoints: dict | None = None) -> dict:
        args = {"order_id": order_id, "version": version}
        if commit_sha:
            args["commit_sha"] = commit_sha
        if endpoints:
            args["endpoints"] = endpoints
        return await self.call("report_change_live", args)

    # ---- help desk -------------------------------------------------------------------------------------------
    async def helpdesk_get_ticket(self, ticket_id: str) -> dict:
        return await self.call("helpdesk_get_ticket", {"ticket_id": ticket_id})

    async def helpdesk_customer_returns(self, customer: str, days: int) -> dict:
        return await self.call("helpdesk_customer_returns", {"customer": customer, "days": days})

    async def helpdesk_reply(self, ticket_id: str, text: str, idempotency_key: str) -> dict:
        return await self.call("helpdesk_reply", {"ticket_id": ticket_id, "text": text,
                                                  "idempotency_key": idempotency_key})

    async def helpdesk_note(self, ticket_id: str, text: str, idempotency_key: str) -> dict:
        return await self.call("helpdesk_note", {"ticket_id": ticket_id, "text": text,
                                                 "idempotency_key": idempotency_key})

    async def helpdesk_set_status(self, ticket_id: str, status: str, idempotency_key: str) -> dict:
        return await self.call("helpdesk_set_status", {"ticket_id": ticket_id, "status": status,
                                                       "idempotency_key": idempotency_key})

    # ---- payments (cents) ------------------------------------------------------------------------------------
    async def payments_get_order(self, order_id: str) -> dict:
        return await self.call("payments_get_order", {"order_id": order_id})

    async def payments_find_orders(self, query: str) -> dict:
        return await self.call("payments_find_orders", {"query": query})

    async def payments_refund(self, order_id: str, line_id: str, amount: int, reason: str,
                              idempotency_key: str) -> dict:
        return await self.call("payments_refund", {"order_id": order_id, "line_id": line_id, "amount": amount,
                                                   "reason": reason, "idempotency_key": idempotency_key})

    async def payments_credit(self, order_id: str, line_id: str, amount: int, customer: str, reason: str,
                              idempotency_key: str) -> dict:
        return await self.call("payments_credit", {"order_id": order_id, "line_id": line_id, "amount": amount,
                                                   "customer": customer, "reason": reason,
                                                   "idempotency_key": idempotency_key})

    async def payments_exchange(self, order_id: str, line_id: str, sku: str, idempotency_key: str) -> dict:
        return await self.call("payments_exchange", {"order_id": order_id, "line_id": line_id, "sku": sku,
                                                     "idempotency_key": idempotency_key})

    async def payments_replacement(self, order_id: str, line_id: str, idempotency_key: str) -> dict:
        return await self.call("payments_replacement", {"order_id": order_id, "line_id": line_id,
                                                        "idempotency_key": idempotency_key})

    async def payments_label(self, order_id: str, line_id: str, free: bool, idempotency_key: str) -> dict:
        return await self.call("payments_label", {"order_id": order_id, "line_id": line_id, "free": free,
                                                  "idempotency_key": idempotency_key})

    # ---- team chat and policy --------------------------------------------------------------------------------
    async def teamchat_request_approval(self, channel: str, subject: str, amount: int, reason: str,
                                        idempotency_key: str) -> dict:
        return await self.call("teamchat_request_approval", {
            "channel": channel.lstrip("#"), "subject": subject, "amount": amount, "reason": reason,
            "idempotency_key": idempotency_key})

    async def teamchat_get_approval(self, approval_id: str) -> dict:
        return await self.call("teamchat_get_approval", {"approval_id": approval_id})

    async def teamchat_post(self, channel: str, text: str, idempotency_key: str) -> dict:
        return await self.call("teamchat_post", {"channel": channel.lstrip("#"), "text": text,
                                                 "idempotency_key": idempotency_key})

    async def policy_list(self) -> dict:
        return await self.call("policy_list")

    async def policy_read(self, page_id: str) -> dict:
        return await self.call("policy_read", {"page_id": page_id})
