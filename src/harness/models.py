from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, String, Text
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
