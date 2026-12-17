from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Order(Base):
    """One client order (new product or change). order_id is the idempotency key."""
    __tablename__ = "orders"
    order_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(128), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    product_id: Mapped[str] = mapped_column(String(128), index=True)
    client_name: Mapped[str] = mapped_column(String(256))
    request_text: Mapped[str] = mapped_column(Text)
    world: Mapped[dict] = mapped_column(JSON)  # holds tokens: never log or return this
    virtual_now: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model_gateway: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    state: Mapped[str] = mapped_column(String(16), default="queued")
    stage: Mapped[str] = mapped_column(String(64), default="received")
    note: Mapped[str] = mapped_column(Text, default="")
    release: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class Delivery(Base):
    """One served delivery. (product_id, request_id) is the idempotency key."""
    __tablename__ = "deliveries"
    product_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    request_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    kind: Mapped[str] = mapped_column(String(64))
    virtual_now: Mapped[str | None] = mapped_column(String(64), nullable=True)
    result: Mapped[dict] = mapped_column(JSON)
    served_by_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class WebhookSeen(Base):
    """First answer per webhook-id. A retry re-sends the same id with a new timestamp/signature."""
    __tablename__ = "webhook_seen"
    webhook_id: Mapped[str] = mapped_column(String(256), primary_key=True)
    response: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Product(Base):
    """A product the harness built and runs: which version is live, and the history of versions."""
    __tablename__ = "products"
    product_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(128))
    run_id: Mapped[str] = mapped_column(String(128))
    live_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    policy_version: Mapped[int] = mapped_column(Integer, default=1)
    history: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class QA(Base):
    """Every question asked to the client's people and the answer, in order. Kept so a restart never re-asks
    (the order has a budget of 60 questions) and so each mold can be traced back to its conversation."""
    __tablename__ = "qa"
    order_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    idx: Mapped[int] = mapped_column(Integer, primary_key=True)
    persona: Mapped[str] = mapped_column(String(64))
    key: Mapped[str] = mapped_column(String(64))
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)


class DeskTicket(Base):
    """The desk's one decision per ticket (plan, progress, result). The plan is saved before it is run."""
    __tablename__ = "desk_tickets"
    product_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    ticket_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    state: Mapped[str] = mapped_column(String(32))
    approval_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    record: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class AppSubject(Base):
    """A generated app's work on one subject (a ticket, a job, an event): what was delivered, every fact read,
    every action's journal entry, and the result. Running the handler again replays this record."""
    __tablename__ = "app_subjects"
    product_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    subject: Mapped[str] = mapped_column(String(256), primary_key=True)
    state: Mapped[str] = mapped_column(String(32), index=True)   # running | waiting | done | failed | blocked
    version: Mapped[str] = mapped_column(String(64))             # the version that started it, and finishes it
    record: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class AppWait(Base):
    """An id a subject is waiting on (an approval). An event carrying that id resumes the subject."""
    __tablename__ = "app_waits"
    product_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    wait_id: Mapped[str] = mapped_column(String(256), primary_key=True)
    subject: Mapped[str] = mapped_column(String(256))
