"""One place that knows which database we are on.

Postgres on our own machine (Docker Compose). SQLite in the sandbox run, where the harness is a single container
with no database server beside it: DATABASE_URL=sqlite+aiosqlite:///<file>. The two differ in how an
"insert unless it exists" is written, so every such insert goes through insert() below."""
from sqlalchemy import event
from sqlalchemy.dialects.postgresql import insert as _pg_insert
from sqlalchemy.dialects.sqlite import insert as _sqlite_insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine


def is_sqlite(url: str) -> bool:
    return url.startswith("sqlite")


def make_engine(url: str) -> AsyncEngine:
    if not is_sqlite(url):
        return create_async_engine(url, pool_size=20, max_overflow=30)
    engine = create_async_engine(url, connect_args={"timeout": 30})

    @event.listens_for(engine.sync_engine, "connect")
    def _pragmas(conn, _):  # readers do not block the writer, and a busy writer is waited for, not failed
        cur = conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=30000")
        cur.close()

    return engine


def insert(db: AsyncSession, model):
    """The dialect's INSERT, which carries on_conflict_do_nothing / on_conflict_do_update."""
    return (_sqlite_insert if db.bind.dialect.name == "sqlite" else _pg_insert)(model)
