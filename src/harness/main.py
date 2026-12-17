"""HTTP entrypoint: health, and the MCP front door (Factory contract v1) at / and /mcp."""
import json
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from sqlalchemy.dialects.postgresql import insert as pg_insert

from harness import __version__
from harness.config import Settings, get_settings
from harness.db.deps import check_postgres, check_redis
from harness.db.models import WebhookSeen
from harness.door.front_door import FrontDoor
from harness.door.mcp_server import handle_message
from harness.door.security import AuthError, verify
from harness.live.runtime import make_door


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.door, _, engine = await make_door(get_settings())
    await app.state.door.runtime.load()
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
        h = request.headers
        wid = h.get("webhook-id")
        try:
            verify(get_settings().simhours_signing_secret, wid, h.get("webhook-timestamp"),
                   h.get("webhook-signature"), body)
        except AuthError as e:
            return Response(json.dumps({"error": str(e)}), 401, media_type="application/json")
        door: FrontDoor = request.app.state.door
        # A retry keeps the webhook-id but gets a new timestamp and signature: answer with the first result.
        async with door.sessions() as db:
            seen = await db.get(WebhookSeen, wid)
        if seen is not None:
            return Response(seen.response or None, 200 if seen.response else 202, media_type="application/json")
        try:
            payload = json.loads(body)
        except ValueError:
            return Response(json.dumps({"error": "invalid json"}), 400, media_type="application/json")
        if isinstance(payload, list):
            out = [r for m in payload if (r := await handle_message(m, door)) is not None] or None
        else:
            out = await handle_message(payload, door)
        text = json.dumps(out) if out is not None else ""
        async with door.sessions() as db:
            await db.execute(pg_insert(WebhookSeen).values(webhook_id=wid, response=text)
                             .on_conflict_do_nothing())
            await db.commit()
            first = await db.get(WebhookSeen, wid)
        text = first.response
        return Response(text or None, 200 if text else 202, media_type="application/json")

    app.add_api_route("/mcp", front_door, methods=["POST"])
    app.add_api_route("/", front_door, methods=["POST"], include_in_schema=False)
    return app


app = create_app()
