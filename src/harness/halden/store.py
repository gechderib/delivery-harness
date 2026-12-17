"""Postgres-backed DecisionStore: decisions survive a restart."""
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from harness.db.models import DeskTicket


class PgDecisionStore:
    def __init__(self, sessions, product_id: str):
        self.sessions, self.product_id = sessions, product_id

    async def get(self, ticket_id: str) -> dict | None:
        async with self.sessions() as db:
            row = await db.get(DeskTicket, (self.product_id, ticket_id))
            return None if row is None else dict(row.record)

    async def put(self, ticket_id: str, record: dict) -> None:
        async with self.sessions() as db:
            stmt = pg_insert(DeskTicket).values(
                product_id=self.product_id, ticket_id=ticket_id, state=record["state"],
                approval_id=record.get("approval_id"), record=record)
            await db.execute(stmt.on_conflict_do_update(
                index_elements=["product_id", "ticket_id"],
                set_={"state": record["state"], "approval_id": record.get("approval_id"), "record": record}))
            await db.commit()

    async def link_approval(self, approval_id: str, ticket_id: str) -> None:
        return None  # stored by put() with the record

    async def ticket_for_approval(self, approval_id: str) -> str | None:
        async with self.sessions() as db:
            r = await db.execute(select(DeskTicket.ticket_id).where(
                DeskTicket.product_id == self.product_id, DeskTicket.approval_id == approval_id))
            return r.scalar_one_or_none()

    async def unfinished(self, state: str = "planned") -> list[str]:
        """Tickets whose plan was saved but not finished (a crash): resumed at startup. With
        state='awaiting_approval': tickets still waiting for a person's decision."""
        async with self.sessions() as db:
            r = await db.execute(select(DeskTicket.ticket_id).where(
                DeskTicket.product_id == self.product_id, DeskTicket.state == state))
            return list(r.scalars())
