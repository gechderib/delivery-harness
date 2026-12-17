"""Where is the run? Prints each order's stage, the live version, and what happened to every delivery.

    uv run python -m harness.ops.status            (the latest run)
    uv run python -m harness.ops.status <run_id>   (a run id, or its first characters)

Reads the harness's own database only; it never calls Sim Hours.
"""
import asyncio
import sys
from collections import Counter

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from harness.config import get_settings
from harness.db.models import QA, Delivery, DeskTicket, Order, Product

STAGES = ["queued", "discovering", "building", "testing", "deploying", "live"]


def _bar(state: str) -> str:
    if state == "failed":
        return "FAILED"
    done = STAGES.index(state) if state in STAGES else -1
    return " > ".join(f"[{s}]" if i == done else s for i, s in enumerate(STAGES))


async def main(prefix: str = "") -> None:
    engine = create_async_engine(get_settings().database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as db:
        orders = (await db.execute(select(Order).order_by(Order.updated_at))).scalars().all()
        orders = [o for o in orders if str(o.world.get("mcp_url", "")).startswith("https://")]
        if not orders:
            print("No orders from a real run yet.")
            return
        run = next((o.run_id for o in reversed(orders) if o.run_id.startswith(prefix)), None) if prefix \
            else orders[-1].run_id
        if run is None:
            print(f"No run starting with {prefix!r}.")
            return
        print(f"Run {run}\n")
        for o in [o for o in orders if o.run_id == run]:
            print(f"ORDER {o.order_id} ({o.kind}), product {o.product_id}")
            print(f"  stage   {_bar(o.state)}")
            print(f"  note    {o.note}")
            print(f"  updated {o.updated_at:%H:%M:%S} UTC")
            if o.kind == "new_product":
                qa = (await db.execute(select(QA).where(QA.order_id == o.order_id))).scalars().all()
                print(f"  asked   {len(qa)} questions, {sum(1 for q in qa if q.answer.strip())} answered")
            print()
        for pid in dict.fromkeys(o.product_id for o in orders if o.run_id == run):
            p = await db.get(Product, pid)
            if p is None:
                print(f"PRODUCT {pid}: not live yet (no version was installed)\n")
                continue
            print(f"PRODUCT {pid}: live version {p.live_version}, policy v{p.policy_version}")
            for h in p.history:
                print(f"  {h['at'][11:19]} UTC  version {h['version']} went live (order {h['order_id']})")
            ds = (await db.execute(select(Delivery).where(Delivery.product_id == pid)
                                   .order_by(Delivery.created_at))).scalars().all()
            by = Counter((d.result.get("status"), d.served_by_version) for d in ds)
            print(f"  deliveries: {len(ds)}  " + "  ".join(f"{s} by {v}: {n}" for (s, v), n in sorted(by.items(), key=str)))
            ts = (await db.execute(select(DeskTicket).where(DeskTicket.product_id == pid))).scalars().all()
            print(f"  tickets decided: {len(ts)}  " + "  ".join(f"{k}: {n}" for k, n in Counter(t.state for t in ts).items()))
            odd = [d for d in ds if d.result.get("status") != "handled"]
            if odd:
                print("  not handled:")
                for d in odd[:40]:
                    print(f"    {d.request_id:<28} {d.kind:<18} {d.result.get('status'):<9} {d.result.get('summary', '')[:90]}")
            print()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else ""))
