"""HTTP entrypoint: health, and the MCP front door (Factory contract v1) at / and /mcp."""
import json
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from . import __version__
from .config import Settings, get_settings
from .deps import check_postgres, check_redis
from .front_door import FrontDoor
from .mcp import handle_message
from .models import Base
from .security import AuthError, verify


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    engine = create_async_engine(s.database_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app.state.door = FrontDoor(s, async_sessionmaker(engine, expire_on_commit=False))
    yield
    await engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(title="Verified Delivery Harness", version=__version__, lifespan=lifespan)

    @app.get("/")
    async def root() -> dict:
        return {"name": get_settings().harness_name, "version": __version__,
                "front_door": "POST /mcp (MCP, Factory contract v1)", "health": "/health", "docs": "/docs"}

    @app.get("/health")
    async def health() -> dict:
        s: Settings = get_settings()
        pg = await check_postgres(s.database_url)
        rd = await check_redis(s.redis_url)
        return {"status": "ok" if pg and rd else "degraded", "version": __version__, "env": s.app_env,
                "test_mode_only": s.test_mode_only, "postgres": pg, "redis": rd}

    async def front_door(request: Request) -> Response:
        body = await request.body()
        try:
            verify(get_settings().simhours_registration_secret, request.headers.get("authorization"),
                   request.headers.get("x-simhours-signature"), body)
        except AuthError as e:
            return Response(json.dumps({"error": str(e)}), 401, media_type="application/json")
        try:
            payload = json.loads(body)
        except ValueError:
            return Response(json.dumps({"error": "invalid json"}), 400, media_type="application/json")
        door: FrontDoor = request.app.state.door
        if isinstance(payload, list):
            replies = [r for m in payload if (r := await handle_message(m, door)) is not None]
            out = replies or None
        else:
            out = await handle_message(payload, door)
        if out is None:
            return Response(status_code=202)
        return Response(json.dumps(out), media_type="application/json")

    app.add_api_route("/mcp", front_door, methods=["POST"])
    app.add_api_route("/", front_door, methods=["POST"], include_in_schema=False)
    return app


app = create_app()
