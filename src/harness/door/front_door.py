"""The four Factory contract v1 tools. Business logic only; protocol lives in mcp.py."""
import hashlib
import json
import logging
import pathlib
import re
import shutil
import time
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from harness import __version__
from harness.config import Settings
from harness.db.engine import insert
from harness.db.models import QA, Delivery, Order
from harness.factory.llm import parse_routes

log = logging.getLogger("harness.front_door")


class ToolError(Exception):
    pass


class World(BaseModel):
    # Sim Hours also sends webhook URLs and secrets here; keep every field it sends.
    model_config = ConfigDict(extra="allow")
    mcp_url: str
    factory_token: str
    app_token: str
    expires_at: str | None = None


class SubmitOrderIn(BaseModel):
    order_id: str
    run_id: str
    kind: str  # new_product | change
    product_id: str | None = None
    client_name: str
    request_text: str
    world: World
    virtual_now: str | None = None
    model_gateway: dict | None = None


class OrderRef(BaseModel):
    order_id: str


class DeliverIn(BaseModel):
    product_id: str
    request_id: str
    kind: str
    virtual_now: str | None = None
    payload: dict = {}


def product_id_for(client_name: str, order_id: str, run_id: str = "") -> str:
    """One product per order PER RUN. Sim Hours reuses order ids from one run to the next (seen: check-order-1
    twice), and a product carries its decisions and deliveries, so two runs must never share one."""
    slug = re.sub(r"[^a-z0-9]+", "-", client_name.lower()).strip("-") or "product"
    return f"{slug}-{hashlib.sha1(f'{run_id}:{order_id}'.encode()).hexdigest()[:8]}"


def _clean(d: dict) -> dict:
    """Optional output fields are left out when empty: the contract schemas want a string or nothing, never null."""
    return {k: v for k, v in d.items() if v is not None and v != ""}


def _parse(model, args: dict):
    try:
        return model.model_validate(args)
    except ValidationError as e:
        raise ToolError("invalid input: " + "; ".join(
            f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()))


class FrontDoor:
    def __init__(self, settings: Settings, sessions: async_sessionmaker[AsyncSession], runtime=None):
        self.settings = settings
        self.sessions = sessions
        self.runtime = runtime  # builds products and routes live traffic; None = contract only

    async def describe(self, _args: dict) -> dict:
        s = self.settings
        models = sorted({m for route in parse_routes(s.model_routes).values() for m in route})
        return _clean({
            "contract_version": "1",
            "name": s.harness_name,
            "version": __version__,
            "repo_url": s.harness_repo_url,
            "harnesses": [s.coding_harness] + (["antigravity-cli"] if any(m.startswith("agy:") for m in models)
                                                and shutil.which("agy") else []),
            "models": [m for m in models if not m.startswith("agy:") or shutil.which("agy")] or [s.coding_model],
        })

    async def submit_order(self, args: dict) -> dict:
        o = _parse(SubmitOrderIn, args)
        if o.kind not in ("new_product", "change"):
            raise ToolError("kind must be new_product or change")
        if o.kind == "change" and not o.product_id:
            raise ToolError("product_id is required for a change order")
        product_id = o.product_id if o.kind == "change" else product_id_for(o.client_name, o.order_id, o.run_id)
        async with self.sessions() as db:
            # Same order_id twice is one order: insert-if-absent, then answer from the stored row.
            await db.execute(insert(db, Order).values(
                order_id=o.order_id, run_id=o.run_id, kind=o.kind, product_id=product_id,
                client_name=o.client_name, request_text=o.request_text,
                world=o.world.model_dump(), virtual_now=o.virtual_now,
                model_gateway=o.model_gateway, state="queued", stage="received",
                note="order received",
            ).on_conflict_do_nothing(index_elements=["order_id"]))
            await db.commit()
            row = await db.get(Order, o.order_id)
            if row.run_id != o.run_id:
                # The same order id in ANOTHER run is a new order, not a repeat: start again from nothing.
                # (Idempotency is on order_id within a run; nothing of the earlier run may answer for this one.)
                log.info("order %s seen again in a new run: starting fresh", o.order_id)
                row.run_id, row.kind, row.product_id, row.client_name = o.run_id, o.kind, product_id, o.client_name
                row.request_text, row.world, row.virtual_now = o.request_text, o.world.model_dump(), o.virtual_now
                row.model_gateway, row.state, row.stage, row.note, row.release = (
                    o.model_gateway, "queued", "received", "order received", None)
                await db.execute(delete(QA).where(QA.order_id == o.order_id))  # ask this run's people again
                await db.commit()
            first_time = row.state == "queued" and row.stage == "received"
            if first_time and self.runtime is not None:
                row.stage = "scheduled"
                await db.commit()
                self.runtime.start_order(row.order_id, row.kind)
            return {"accepted": True, "product_id": row.product_id,
                    "message": f"order {row.order_id} accepted ({row.state})"}

    async def order_status(self, args: dict) -> dict:
        ref = _parse(OrderRef, args)
        async with self.sessions() as db:
            row = await db.get(Order, ref.order_id)
        if row is None:
            raise ToolError(f"unknown order_id {ref.order_id}")
        release = row.release.get("version") if row.release else None  # contract wants a string like "1.0.0"
        return _clean({"state": row.state, "stage": row.stage, "note": row.note, "release": release})

    async def deliver(self, args: dict) -> dict:
        d = _parse(DeliverIn, args)
        # Never hold a database connection while the world is being called: a burst of slow deliveries would
        # drain the pool and later deliveries would time out. Short sessions only.
        async with self.sessions() as db:
            existing = await db.get(Delivery, (d.product_id, d.request_id))
        if existing is not None:  # repeat: first result, no new effect
            return _clean(existing.result)
        started = time.monotonic()
        if self.runtime is not None:
            result = await self.runtime.deliver(d.product_id, d.request_id, d.kind, d.virtual_now, d.payload)
        else:
            result = {"request_id": d.request_id, "status": "rejected", "summary": "no live version for this product"}
        async with self.sessions() as db:
            ins = await db.execute(insert(db, Delivery).values(
                product_id=d.product_id, request_id=d.request_id, kind=d.kind,
                virtual_now=d.virtual_now, result=result, served_by_version=result.get("served_by_version"),
            ).on_conflict_do_nothing())  # two copies of one request race here: the first stored answer wins
            await db.commit()
            stored = await db.get(Delivery, (d.product_id, d.request_id))
        usage = self.runtime.usage.pop((d.product_id, d.request_id), []) if self.runtime is not None else []
        if ins.rowcount:
            self._record_delivery(d, stored.result, time.monotonic() - started, usage)
        return _clean(stored.result)

    def _record_delivery(self, d: DeliverIn, result: dict, seconds: float, usage: list | None = None) -> None:
        """deliveries/<product>.jsonl: one line per delivery served (request id, version, status, time)."""
        try:
            folder = pathlib.Path(self.settings.deliveries_dir)
            folder.mkdir(parents=True, exist_ok=True)
            with (folder / f"{d.product_id}.jsonl").open("a") as f:
                f.write(json.dumps({
                    "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "request_id": d.request_id,
                    "kind": d.kind, "ticket_id": d.payload.get("ticket_id"), "virtual_now": d.virtual_now,
                    "served_by_version": result.get("served_by_version"), "status": result.get("status"),
                    "summary": result.get("summary"), "seconds": round(seconds, 3),
                    "model_calls": len(usage or []), "tokens_in": sum(u.tokens_in for u in usage or []),
                    "tokens_out": sum(u.tokens_out for u in usage or []),
                    "cost_usd": round(sum(u.cost_usd for u in usage or []), 6)}) + "\n")
        except OSError as e:  # a record that cannot be written must never cost a delivery
            log.warning("delivery record not written: %s", e)
        if self.runtime is not None:   # and into the product's own database, for its console (queued, never awaited)
            ident = next((f"{k.removesuffix('_id')}:{v}" for k, v in d.payload.items()
                          if k.endswith("_id") and isinstance(v, str) and v), d.kind)
            self.runtime.activity.add(d.product_id, request_id=d.request_id, kind=d.kind, subject=ident,
                                      status=str(result.get("status")), summary=str(result.get("summary") or ""),
                                      version=str(result.get("served_by_version") or ""),
                                      virtual_now=d.virtual_now or "", seconds=round(seconds, 3))

    def tools(self) -> dict:
        return {"describe": self.describe, "submit_order": self.submit_order,
                "order_status": self.order_status, "deliver": self.deliver}
