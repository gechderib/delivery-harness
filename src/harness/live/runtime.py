"""The running harness: which version of each product is live, the traffic channel that feeds it, and the
background pipeline that builds it. Shared by the HTTP front door and the relay worker."""
import asyncio

import httpx
import json
import logging
import pathlib
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from harness.config import Settings
from harness.db.engine import make_engine
from harness.db.models import Base, Order, Product
from harness.door.front_door import FrontDoor
from harness.factory import pipeline as factory
from harness.factory.ledger import Ledger
from harness.factory.llm import Models, parse_prices, parse_routes, provider_from, second_from
from harness.factory.repo import ProductRepo
from harness.halden import pipeline
from harness.halden.executor import Desk
from harness.halden.policy import Policy, policy_from_dict, policy_to_dict
from harness.halden.store import PgDecisionStore
from harness.live.activity import ActivityLog
from harness.live.apphost import AppHost, AppVersion, version_from_files
from harness.world.client import WorldClient, WorldError, is_real_world_url

log = logging.getLogger("harness.runtime")
OPEN_STATES = ("queued", "discovering", "building", "testing", "deploying")


@dataclass
class LiveVersion:
    version: str
    policy: Policy | None
    desk: Desk | None
    world: WorldClient
    app: AppVersion | None = None   # set for a version the stage loop built; then policy and desk are None


def default_world_factory(url: str, token: str, tag: str) -> WorldClient:
    # the live app needs patience for the help desk's short outages: ~30 s of retries
    return WorldClient(url, token, retries=6, backoff=0.5, log_path=f"records/world_log/{tag}.jsonl")


def _expired(world: dict) -> bool:
    try:
        return datetime.fromisoformat(str(world.get("expires_at"))) < datetime.now(timezone.utc)
    except (TypeError, ValueError):
        return False  # no expiry given: assume it is still open


class Runtime:
    def __init__(self, settings: Settings, sessions, world_factory=default_world_factory,
                 mold_dir: str = "molds"):
        self.settings, self.sessions, self._factory, self.mold_dir = settings, sessions, world_factory, mold_dir
        self.live: dict[str, LiveVersion] = {}
        self._stores: dict[str, PgDecisionStore] = {}
        self._locks: dict[str, dict] = {}  # per product: one lock table shared by every version of it
        self._tasks: set[asyncio.Task] = set()
        self._watching: set[tuple[str, str]] = set()
        self.host = AppHost(sessions, settings)
        self.ledger = Ledger(settings.ledger_dir)
        self.app_versions: dict[str, dict[str, AppVersion]] = {}  # every loaded version of each generated product
        self._models: dict[str, Models] = {}
        self._repos: dict[str, ProductRepo] = {}
        self.usage: dict[tuple, list] = {}       # model calls made while serving a delivery, for its record
        self.model_transport = None              # tests put a scripted model here
        self.deploy_transport = None      # tests: a stand-in for Render and Netlify
        self.activity = ActivityLog(settings)   # each handled delivery, into the product's own database
        self.background: set = set()      # tasks that outlive an order's pipeline (web deployment)

    # ---- helpers ---------------------------------------------------------------------------------------------
    def world(self, world: dict, role: str, tag: str) -> WorldClient:
        return self._factory(world["mcp_url"], world["factory_token" if role == "factory" else "app_token"], tag)

    async def order(self, order_id: str) -> dict:
        async with self.sessions() as db:
            o = await db.get(Order, order_id)
            return {"order_id": o.order_id, "run_id": o.run_id, "kind": o.kind, "product_id": o.product_id,
                    "client_name": o.client_name, "request_text": o.request_text, "world": dict(o.world),
                    "virtual_now": o.virtual_now, "model_gateway": o.model_gateway}

    def models(self, order: dict) -> Models:
        """One model client per product: its budget and its usage log cover the build and the shift."""
        pid, s = order["product_id"], self.settings
        if pid not in self._models:
            self._models[pid] = Models(provider_from(s, order.get("model_gateway")), parse_routes(s.model_routes),
                                       parse_prices(s.model_prices), s.run_budget_usd, self.model_transport,
                                       s.model_timeout_s, s.workdir, s.run_token_budget, second_from(s))
        return self._models[pid]

    def repo(self, product_id: str) -> ProductRepo:
        if product_id not in self._repos:
            self._repos[product_id] = ProductRepo(self.settings, product_id)
        return self._repos[product_id]

    async def set_state(self, order_id: str, state: str, stage: str, note: str = "", release: dict | None = None):
        async with self.sessions() as db:
            o = await db.get(Order, order_id)
            o.state, o.stage, o.note = state, stage, note or stage
            if release is not None:
                o.release = release
            await db.commit()

    async def history(self, product_id: str) -> list:
        async with self.sessions() as db:
            p = await db.get(Product, product_id)
            return list(p.history) if p else []

    # ---- building and switching versions ---------------------------------------------------------------------
    async def build(self, order: dict, policy: Policy, version: str, world: dict, tag: str) -> LiveVersion:
        pid = order["product_id"]
        store = self._stores.setdefault(pid, PgDecisionStore(self.sessions, pid))  # shared: decided stays decided
        app = self._factory(world["mcp_url"], world["app_token"], f"{tag}-app")
        locks = self._locks.setdefault(pid, defaultdict(asyncio.Lock))
        return LiveVersion(version, policy, Desk(app, store, policy, locks=locks), app)

    async def _save(self, order: dict, lv: LiveVersion, order_id: str) -> None:
        entry = {"version": lv.version, "policy_version": lv.policy.version, "policy": policy_to_dict(lv.policy),
                 "order_id": order_id, "at": datetime.now(timezone.utc).isoformat()}
        async with self.sessions() as db:
            p = await db.get(Product, order["product_id"])
            if p is None:
                p = Product(product_id=order["product_id"], order_id=order["order_id"], run_id=order["run_id"],
                            history=[])
                db.add(p)
            p.live_version, p.policy_version, p.history = lv.version, lv.policy.version, list(p.history or []) + [entry]
            await db.commit()

    async def install(self, order: dict, policy: Policy, version: str, world: dict, tag: str) -> LiveVersion:
        """First release: the version is registered live before mark_build_complete starts the shift."""
        lv = await self.build(order, policy, version, world, tag)
        self.live[order["product_id"]] = lv
        await self._save(order, lv, order["order_id"])
        return lv

    # ---- generated versions ------------------------------------------------------------------------------------
    def _app_world(self, world: dict, tag: str) -> WorldClient:
        w = self._factory(world["mcp_url"], world["app_token"], f"{tag}-app")
        w.transient_only = True  # an unknown client's refusals are answers, not outages
        return w

    async def _save_app(self, order: dict, av: AppVersion, order_id: str) -> None:
        entry = {"version": av.version, "kind": "generated", "source_path": av.source_path, "mold_path": av.mold_path,
                 "commit": av.commit, "order_id": order_id, "at": datetime.now(timezone.utc).isoformat()}
        async with self.sessions() as db:
            p = await db.get(Product, order["product_id"])
            if p is None:
                p = Product(product_id=order["product_id"], order_id=order["order_id"], run_id=order["run_id"], history=[])
                db.add(p)
            p.live_version, p.history = av.version, list(p.history or []) + [entry]
            await db.commit()

    async def install_app(self, order: dict, av: AppVersion, world: dict, tag: str) -> LiveVersion:
        pid = order["product_id"]
        self.app_versions.setdefault(pid, {})[av.version] = av
        lv = LiveVersion(av.version, None, None, self._app_world(world, tag), av)
        self.live[pid] = lv
        await self._save_app(order, av, order["order_id"])
        return lv

    async def switch_app(self, product_id: str, av: AppVersion, order_id: str) -> None:
        """Blue-green for a generated product: both versions stay loaded; one assignment moves new work."""
        order = await self.order(order_id)
        old = self.live[product_id]
        self.app_versions.setdefault(product_id, {})[av.version] = av
        self.live[product_id] = LiveVersion(av.version, None, None, old.world, av)
        await self._save_app({**order, "product_id": product_id}, av, order_id)

    async def switch(self, product_id: str, new: LiveVersion, order_id: str) -> None:
        """Blue-green: one assignment moves new traffic to the new version. A delivery already running keeps its
        version to the end; none waits for the switch."""
        order = await self.order(order_id)
        self.live[product_id] = new
        await self._save({**order, "product_id": product_id}, new, order_id)

    # ---- orders in the background ----------------------------------------------------------------------------
    def start_order(self, order_id: str, kind: str) -> None:
        if not self.settings.pipeline_enabled:
            return
        mod = factory if self.settings.build_mode == "generated" else pipeline
        run = mod.run_new_product if kind == "new_product" else mod.run_change
        t = asyncio.create_task(self._guard(run, order_id))
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)

    async def _guard(self, run, order_id: str) -> None:
        try:
            for attempt in range(6):
                try:
                    await run(self, order_id)
                    break
                except httpx.HTTPError as e:   # the network or the client's platform dropped out mid-build: the
                    if attempt == 5:           # stages keep what they finished, so the build is simply run again
                        raise
                    wait = 0 if self.settings.app_env == "test" else min(15 * 2 ** attempt, 120)
                    log.warning("order %s interrupted (%s); running it again in %ss", order_id, type(e).__name__, wait)
                    await asyncio.sleep(wait)
        except factory.Held as e:  # the gate said no: nothing is released, and the status says why
            log.error("order %s HELD: %s", order_id, e)
            await self.set_state(order_id, "testing", "held", f"HELD: {str(e)[:300]}")
        except Exception as e:  # the order fails visibly; a live version keeps serving
            log.exception("order %s failed", order_id)
            await self.set_state(order_id, "failed", "failed", f"{type(e).__name__}: {str(e)[:300]}")

    async def idle(self) -> None:
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)

    async def load(self) -> None:
        """After a restart: bring live versions back and finish what was in flight."""
        async with self.sessions() as db:
            products = (await db.execute(select(Product).where(Product.live_version.is_not(None)))).scalars().all()
            for p in products:
                latest = (await db.execute(select(Order).where(Order.product_id == p.product_id)
                                           .order_by(Order.created_at.desc()))).scalars().first()
                # A product of an earlier run has no order any more (its order id was reused by a later run),
                # or its tokens are dead: there is nothing to serve or resume. Startup must never fail on it.
                if latest is None or latest.run_id != p.run_id or not p.history \
                        or not is_real_world_url(latest.world.get("mcp_url", "")) or _expired(latest.world):
                    continue
                try:
                    order = {"product_id": p.product_id, "order_id": p.order_id, "run_id": p.run_id}
                    if p.history[-1].get("kind") == "generated":
                        self._models.pop(p.product_id, None)
                        self.models({**order, "model_gateway": latest.model_gateway})
                        for h in p.history:
                            self.app_versions.setdefault(p.product_id, {})[h["version"]] = version_from_files(
                                h["version"], h["source_path"], json.loads(pathlib.Path(h["mold_path"]).read_text()),
                                h["mold_path"], h.get("commit"))
                        self.live[p.product_id] = LiveVersion(
                            p.live_version, None, None, self._app_world(dict(latest.world), "restored"),
                            self.app_versions[p.product_id][p.live_version])
                        continue
                    self.live[p.product_id] = await self.build(order, policy_from_dict(p.history[-1]["policy"]),
                                                               p.live_version, dict(latest.world), "restored")
                except Exception:
                    log.exception("could not restore product %s; skipped", p.product_id)
            open_orders = (await db.execute(select(Order).where(Order.state.in_(OPEN_STATES)))).scalars().all()
            todo = [(o.order_id, o.kind) for o in open_orders
                    if is_real_world_url(o.world.get("mcp_url", "")) and not _expired(o.world)]
        for oid, kind in todo:
            self.start_order(oid, kind)
        for pid, lv in self.live.items():
            if lv.app is not None:
                for subject in await self.host.subjects(pid, "running"):
                    self._spawn(self.host._run(pid, subject, lv.app, self.app_versions[pid], lambda v, w=lv.world: w,
                                               self._models.get(pid), None))
                continue
            for tid in await self._stores[pid].unfinished():
                self._spawn(self._finish(lv, tid))
            for tid in await self._stores[pid].unfinished("awaiting_approval"):
                self.watch_approval(pid, tid)

    def _spawn(self, coro) -> asyncio.Task:
        t = asyncio.create_task(coro)
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)
        return t

    async def _finish(self, lv: LiveVersion, tid: str) -> None:
        try:
            await lv.desk.handle_ticket({"ticket_id": tid}, "")
        except Exception:
            log.exception("could not resume ticket %s", tid)

    # ---- the traffic channel ---------------------------------------------------------------------------------
    async def deliver(self, product_id: str, request_id: str, kind: str, virtual_now: str | None,
                      payload: dict) -> dict:
        lv = self.live.get(product_id)  # read once: this delivery stays on this version to the end
        if lv is None:
            return {"request_id": request_id, "status": "rejected", "summary": "no live version for this product"}
        out = {"request_id": request_id, "served_by_version": lv.version}
        if lv.app is not None:  # a generated app takes every kind: tickets, events, scheduled jobs
            return {**out, **await self._app_deliver(product_id, lv, request_id, kind, virtual_now or "", payload)}
        if kind == "ticket.created":
            if not payload.get("ticket_id"):
                return {**out, "status": "rejected", "summary": "ticket.created without a ticket_id"}
            r = await self._ticket(product_id, lv, payload, virtual_now or "")
            return {**out, **r}
        if kind in ("approval.decided", "refund.settled"):
            # The brief delivers these events through `deliver`; the contract guide sends them as webhooks.
            # Both paths end in the same handler, and a second copy of an event changes nothing.
            data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
            r = await self.webhook({"type": kind, "data": data})
            return {**out, "status": "handled", "summary": f"{kind}: {r.get('status')}"}
        if kind.startswith("schedule."):
            return {**out, "status": "handled", "summary": f"{kind}: this product has no scheduled work"}
        return {**out, "status": "rejected", "summary": f"unsupported delivery kind {kind}"}

    async def _app_deliver(self, pid: str, lv: LiveVersion, request_id: str, kind: str, now: str, payload: dict) -> dict:
        usage: list = []
        self.usage[(pid, request_id)] = usage
        task = self._spawn(self.host.deliver(pid, lv.app, self.app_versions[pid], lambda v: lv.world, kind, now,
                                             payload, self._models.get(pid), usage))  # runs on if we stop waiting
        try:
            return await asyncio.wait_for(asyncio.shield(task), self.settings.deliver_timeout_s)
        except asyncio.TimeoutError:
            return {"status": "deferred", "summary": "still processing"}

    async def _ticket(self, pid: str, lv: LiveVersion, payload: dict, virtual_now: str) -> dict:
        task = asyncio.create_task(self._process(pid, lv, payload, virtual_now))  # runs on even if we stop waiting
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        try:
            return await asyncio.wait_for(asyncio.shield(task), self.settings.deliver_timeout_s)
        except asyncio.TimeoutError:
            return {"status": "deferred", "summary": "still processing"}

    async def _process(self, pid: str, lv: LiveVersion, payload: dict, virtual_now: str) -> dict:
        for attempt in range(8):  # the help desk has short outages; the decision is saved, so retrying is safe
            try:
                r = await lv.desk.handle_ticket(payload, virtual_now)
                if r.get("status") == "deferred" and "approval" in r.get("summary", ""):
                    self.watch_approval(pid, payload["ticket_id"])
                return r
            except WorldError as e:
                if not e.retryable:
                    log.error("ticket %s: %s", payload.get("ticket_id"), e)
                    return {"status": "deferred", "summary": f"could not finish: {e.code or 'world error'}"}
                await asyncio.sleep(min(2 ** attempt, 8) * (0 if self.settings.app_env == "test" else 1))
            except Exception:
                log.exception("ticket %s failed", payload.get("ticket_id"))
                return {"status": "deferred", "summary": "internal error; decision not taken"}
        return {"status": "deferred", "summary": "services unavailable; not finished"}

    async def webhook(self, body: dict) -> dict:
        """world -> app events (over relay: kind=webhook). approval.decided can arrive twice."""
        kind, data = body.get("type"), body.get("data") or {}
        apps = [(pid, lv) for pid, lv in reversed(list(self.live.items())) if lv.app is not None]  # newest first
        # The product still waiting on this id gets the event. Only when none is (a decision sent twice) does a
        # product that already has its answer get it, and it changes nothing there.
        for test in (self.host.undecided, self.host.waiting_for):
            for pid, lv in apps:
                if await test(pid, data):
                    r = await self._app_deliver(pid, lv, f"webhook:{kind}:{time.time_ns()}", str(kind), "", data)
                    return {"status": r.get("status"), "summary": r.get("summary")}
        if kind == "approval.decided":
            for pid, lv in list(self.live.items()):
                try:
                    r = await lv.desk.handle_approval(data)
                except WorldError as e:  # e.g. the help desk is down: the watcher finishes it, nothing is lost
                    log.warning("approval %s could not be finished now (%s); the watcher will retry",
                                data.get("approval_id"), e)
                    return {"status": "retrying"}
                if r["status"] != "unknown_approval":
                    return r
            return {"status": "unknown_approval"}
        if kind == "refund.settled":
            return {"status": "recorded"}
        return {"status": "ignored", "type": kind}


    # ---- approvals: the safety net ---------------------------------------------------------------------------
    def watch_approval(self, product_id: str, ticket_id: str) -> None:
        """Poll the team chat for a waiting approval until it is decided. approval.decided normally gets there
        first; this covers an event that is lost, unreadable, or arrives while a service is down."""
        key = (product_id, ticket_id)
        if key in self._watching or self.settings.approval_poll_s <= 0:
            return
        self._watching.add(key)
        t = asyncio.create_task(self._watch(product_id, ticket_id))  # not in _tasks: idle() must not wait on it
        t.add_done_callback(lambda _t: self._watching.discard(key))

    async def _watch(self, product_id: str, ticket_id: str) -> None:
        deadline = asyncio.get_running_loop().time() + self.settings.approval_watch_s
        failures = 0
        while asyncio.get_running_loop().time() < deadline:
            await asyncio.sleep(self.settings.approval_poll_s)
            lv = self.live.get(product_id)
            if lv is None:
                return
            try:
                r = await lv.desk.check_approval(ticket_id)
            except WorldError as e:
                log.warning("approval check for %s failed: %s", ticket_id, e)
                failures += 1
                if not e.retryable or failures >= 5:
                    return  # the world refuses this lookup, or is gone (a closed run): only the event can finish it
                continue
            except Exception:
                log.exception("approval check for %s failed", ticket_id)
                return
            failures = 0
            if r["status"] != "pending":
                if r["status"] in ("executed", "rejected"):
                    log.info("approval for %s finished by the watcher: %s", ticket_id, r["status"])
                return

    async def check_approvals(self) -> dict:
        """One pass over every waiting approval (used by tests and by an operator)."""
        out = {}
        for pid, lv in list(self.live.items()):
            if lv.app is not None:
                continue
            for tid in await self._stores[pid].unfinished("awaiting_approval"):
                out[tid] = (await lv.desk.check_approval(tid))["status"]
        return out


async def make_door(settings: Settings, world_factory=default_world_factory):
    engine = make_engine(settings.database_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    runtime = Runtime(settings, sessions, world_factory)
    door = FrontDoor(settings, sessions, runtime)
    return door, sessions, engine
