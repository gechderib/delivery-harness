"""The sandbox run has no database server: the same front door, runtime and app host must work on SQLite."""
import time

from sqlalchemy.ext.asyncio import async_sessionmaker

from harness.config import Settings
from harness.db.engine import make_engine
from harness.db.models import Base, Order
from harness.door.front_door import FrontDoor
from harness.live.runtime import Runtime
from harness.world.client import WorldClient
from tests.fakes.fake_world import FACTORY, FakeWorld
from tests.integration.helpers import DEC14
from tests.integration.test_generated_live import make_version


async def test_orders_deliveries_and_generated_apps_work_on_sqlite(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = Settings(_env_file=None, app_env="test", database_url=f"sqlite+aiosqlite:///{tmp_path}/harness.db",
                 pipeline_enabled=False, approval_poll_s=0)
    eng = make_engine(s.database_url)
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(eng, expire_on_commit=False)
    fake = FakeWorld()
    fake.phase = "acceptance"
    rt = Runtime(s, sessions, lambda url, token, tag: WorldClient(url, token, transport=fake.transport(), backoff=0))
    door = FrontDoor(s, sessions, rt)
    world = {"mcp_url": fake.url, "factory_token": FACTORY, "app_token": "ATOKEN"}
    args = {"order_id": "o1", "run_id": "r", "kind": "new_product", "client_name": "Pantry", "request_text": "x", "world": world}
    first = await door.submit_order(args)
    assert (await door.submit_order(args))["product_id"] == first["product_id"]          # the same order twice
    async with sessions() as db:
        assert (await db.get(Order, "o1")).state == "queued"
    pid = first["product_id"]
    await rt.install_app({"order_id": "o1", "run_id": "r", "product_id": pid}, make_version(tmp_path, "1.0.0"), world, "o1")

    async def send(rid, tid, oid, kind="ticket.created", payload=None):
        return await door.deliver({"product_id": pid, "request_id": rid, "kind": kind, "virtual_now": DEC14,
                                   "payload": payload or {"ticket_id": tid, "order_id": oid}})
    one = await send("r1", "T1", "O1")
    assert one["status"] == "handled" and await send("r1", "T1", "O1") == one
    assert (await send(f"again-{time.time_ns()}", "T1", "O1"))["summary"] == one["summary"]
    assert (await send("r2", "T2", "O2"))["status"] == "deferred"
    fake.decide(next(iter(fake.live["approvals"])))
    for rid in ("ev1", "ev2"):
        await send(rid, None, None, "approval.decided", fake.webhooks[-1]["data"])
    assert len([m for m in fake.money() if "refund" in str(m)]) == 2
    rt2 = Runtime(s, sessions, rt._factory)
    await rt2.load()
    assert rt2.live[pid].version == "1.0.0"
    await eng.dispose()
