"""Shared setup for the integration tests: a fake Halden Trail world, a runtime on it, and small helpers."""
import time

from harness.config import Settings, get_settings
from harness.door.front_door import FrontDoor
from harness.db.models import Base
from harness.live.runtime import Runtime
from harness.world.client import WorldClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from tests.fakes.fake_world import FACTORY, FakeWorld

DEC14 = "2026-12-14T09:00:00-05:00"
CHANGE = ("Our holiday returns policy starts now. Orders delivered from November 15 to December 31 get 45 days for "
          "a full refund; other orders keep 30. Store credit for late returns gets a 10% bonus on the credit amount, "
          "after the label fee. And finance wants to see more of the refunds: the approval limit drops to $150. "
          "Everything else stays the same.")


class Env:
    pass


async def make_env(tmp_path, monkeypatch, fake=None):
    db_url = get_settings().database_url      # read .env BEFORE leaving the project folder
    monkeypatch.chdir(tmp_path)               # molds/, conversations/ and records/ go to a scratch folder
    s = Settings(pipeline_enabled=True, app_env="test", database_url=db_url, approval_poll_s=0, deliveries_dir="deliveries", practice_tickets="T1,T4,T7,T9,NOPE", build_mode="hand_desk")
    eng = create_async_engine(s.database_url, pool_size=20, max_overflow=30)
    async with eng.begin() as c:  # a clean slate: other tests' leftover orders must not be resumed by load()
        await c.run_sync(Base.metadata.drop_all)
        await c.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(eng, expire_on_commit=False)
    fake = fake or FakeWorld()

    def factory(url, token, tag):
        return WorldClient(url, token, transport=fake.transport(), backoff=0, retries=4)

    def make_runtime():
        rt = Runtime(s, sessions, factory, mold_dir="molds")
        return rt, FrontDoor(s, sessions, rt)

    rt, door = make_runtime()
    e = Env()
    e.fake, e.rt, e.door, e.sessions, e.make_runtime, e.uid = fake, rt, door, sessions, make_runtime, time.time_ns()
    e.world = {"mcp_url": fake.url, "factory_token": FACTORY, "app_token": "ATOKEN"}
    e.engine = eng
    return e


def order_args(e, kind="new_product", suffix="", product_id=None, text="We sell outdoor gear..."):
    a = {"order_id": f"o{e.uid}{suffix}", "run_id": "run-1", "kind": kind, "client_name": "Halden Trail",
         "request_text": text, "virtual_now": "2026-12-13T18:00:00-05:00", "world": e.world}
    if product_id:
        a["product_id"] = product_id
    return a


async def go_live(e):
    out = await e.door.submit_order(order_args(e))
    await e.rt.idle()
    return out["product_id"]


async def deliver(e, pid, tid, rid=None, now=DEC14, oid=None):
    oid = oid if oid is not None else e.fake.live["tickets"][tid]["order_id"]
    return await e.door.deliver({"product_id": pid, "request_id": rid or f"r-{tid}-{time.time_ns()}",
                                 "kind": "ticket.created", "virtual_now": now,
                                 "payload": {"ticket_id": tid, "order_id": oid}})
