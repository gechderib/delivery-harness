"""Builds the shared pieces (DB engine, sessions, FrontDoor) for any process: HTTP server or relay worker."""
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from .config import Settings
from .front_door import FrontDoor
from .models import Base


async def make_door(settings: Settings):
    engine = create_async_engine(settings.database_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    return FrontDoor(settings, sessions), sessions, engine
