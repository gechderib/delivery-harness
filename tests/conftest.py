"""Tests run against their own database, `harness_test`, never the dev one (the pipeline tests reset it freely)."""
import asyncio
import os
import tempfile

import asyncpg
import pytest

from harness.config import get_settings


def _test_url() -> tuple[str, dict]:
    base = get_settings().database_url
    return base.rsplit("/", 1)[0] + "/harness_test", {}


async def _ensure_db() -> None:
    url = get_settings().database_url.replace("postgresql+asyncpg://", "postgresql://")
    admin = url.rsplit("/", 1)[0] + "/postgres"
    try:
        conn = await asyncpg.connect(admin)
    except Exception:
        return  # no database: integration tests will say so themselves
    try:
        if not await conn.fetchval("SELECT 1 FROM pg_database WHERE datname='harness_test'"):
            await conn.execute("CREATE DATABASE harness_test")
    finally:
        await conn.close()


_URL = _test_url()[0]
asyncio.run(_ensure_db())
os.environ["DATABASE_URL"] = _URL  # before any Settings is built
os.environ["DELIVERIES_DIR"] = tempfile.mkdtemp(prefix="deliveries-")  # never the project's real deliveries/
get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _no_background_pipeline(monkeypatch):
    """Front-door and relay tests only check the contract; pipeline tests build their own Runtime."""
    monkeypatch.setenv("PIPELINE_ENABLED", "false")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
