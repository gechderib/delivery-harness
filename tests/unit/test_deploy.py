"""The product console's deployment: the calls made to Render and Netlify, and that a refusal is only a note."""
import io
import json
import zipfile

import httpx

from harness.config import Settings
from harness.factory.deploy import console_zip, deploy_console, site_name

DOC = {"product_id": "larkspur-pantry-1a2b", "client": "Larkspur Pantry", "rules": [], "params": {}, "defaults": [], "releases": []}


def services(existing: bool, netlify_403_first: bool = False):
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append((req.method, str(req.url), req.content))
        u = str(req.url)
        if u.startswith("https://api.render.com/v1/owners"):
            return httpx.Response(200, json=[{"owner": {"id": "own1", "name": "x"}}])
        if u.startswith("https://api.render.com/v1/postgres?"):
            return httpx.Response(200, json=[{"postgres": {"id": "pg1", "name": "delivery-harness-products",
                                                           "status": "available", "region": "frankfurt"}}] if existing else [])
        if u == "https://api.render.com/v1/postgres":
            return httpx.Response(201, json={"id": "pg1", "name": "delivery-harness-products", "status": "creating", "region": "oregon"})
        if u == "https://api.render.com/v1/postgres/pg1":
            return httpx.Response(200, json={"id": "pg1", "name": "delivery-harness-products", "status": "available", "region": "oregon"})
        if u.endswith("/postgres/pg1/connection-info"):
            return httpx.Response(200, json={"internalConnectionString": "postgresql://u:pw@int-host/main",
                                             "externalConnectionString": "postgresql://u:pw@ext-host.render.com/main"})
        if "/env-vars/" in u:
            return httpx.Response(200, json={"key": "DATABASE_URL"})
        if u.startswith("https://api.render.com/v1/services") and req.method == "GET":
            return httpx.Response(200, json=[{"service": {"id": "srv1", "name": "larkspur-pantry-1a2b-api",
                                                          "serviceDetails": {"url": "https://api.example"}}}] if existing else [])
        if u == "https://api.render.com/v1/services":
            return httpx.Response(201, json={"service": {"id": "srv1", "serviceDetails": {"url": "https://api.example"}}})
        if u.endswith("/services/srv1/deploys"):
            return httpx.Response(201, json={"id": "dep1"})
        if u.endswith("/sites/larkspur-pantry-1a2b.netlify.app"):
            return httpx.Response(200 if existing else 404, json={"id": "site1", "ssl_url": "https://web.example"})
        if u == "https://api.netlify.com/api/v1/sites":
            return httpx.Response(403, json={"message": "This team can't create new projects"}) if netlify_403_first \
                else httpx.Response(201, json={"id": "site1", "ssl_url": "https://web.example"})
        if u.endswith("/api/v1/accounts"):
            return httpx.Response(200, json=[{"slug": "team-a"}])
        if u.endswith("/team-a/sites"):
            return httpx.Response(201, json={"id": "site1", "ssl_url": "https://web.example"})
        if u.endswith("/sites/site1/deploys"):
            return httpx.Response(200, json={"id": "ndep1", "state": "uploaded"})
        return httpx.Response(500, text="unexpected " + u)
    return httpx.MockTransport(handler), seen


def settings(**kw):
    return Settings(_env_file=None, render_api_key="r", netlify_auth_token="n", **kw)


async def test_first_release_creates_both_sides(tmp_path):
    t, seen = services(existing=False)
    out = await deploy_console(settings(workdir=str(tmp_path)), DOC["product_id"],
                               "https://github.com/org/larkspur-pantry-1a2b.git", DOC, t)
    assert out["notes"] == [] and out["backend"] == {"url": "https://api.example", "service_id": "srv1", "created": True}
    # the product's own schema in the one instance; the harness keeps the backend's address and token, not the database's
    assert out["database"] == {"instance": "delivery-harness-products", "schema": "p_larkspur_pantry_1a2b"}
    from harness.factory.deploy import console_of
    kept = console_of(settings(workdir=str(tmp_path)), DOC["product_id"])
    assert kept["url"] == "https://api.example" and len(kept["token"]) > 20
    assert "pw" not in json.dumps(out) and kept["token"] not in json.dumps(out)           # no secret in the ledger
    body = json.loads(next(c for m, u, c in seen if m == "POST" and u.endswith("/v1/services")))
    assert body["repo"] == "https://github.com/org/larkspur-pantry-1a2b" and body["serviceDetails"]["plan"] == "free"
    assert body["serviceDetails"]["envSpecificDetails"]["dockerfilePath"] == "./backend/Dockerfile"
    env = {e["key"]: e["value"] for e in body["envVars"]}
    assert env["DATABASE_URL"] == "postgresql://u:pw@int-host/main" and env["DB_SCHEMA"] == "p_larkspur_pantry_1a2b"
    assert env["ACTIVITY_TOKEN"] == kept["token"]
    assert not any(m == "PATCH" for m, _, _ in seen)                                       # the instance is not opened up
    z = zipfile.ZipFile(io.BytesIO(next(c for m, u, c in seen if u.endswith("/sites/site1/deploys"))))
    assert {"index.html", "product.json", "config.json", "_redirects"} <= set(z.namelist())
    assert json.loads(z.read("config.json")) == {"api_url": "https://api.example"}        # the page knows its backend


async def test_a_later_release_redeploys_the_same_service_and_site(tmp_path):
    t, seen = services(existing=True)
    out = await deploy_console(settings(workdir=str(tmp_path)), DOC["product_id"], "https://github.com/org/larkspur-pantry-1a2b", DOC, t)
    assert any("/env-vars/DATABASE_URL" in u for _, u, _ in seen)                          # the same service learns its database
    assert not out["backend"]["created"] and not out["frontend"]["created"]
    assert not any(m == "POST" and u.endswith("/v1/services") for m, u, _ in seen)        # no second service


async def test_a_team_that_cannot_create_sites_falls_back_to_another(tmp_path):
    t, _ = services(existing=False, netlify_403_first=True)
    out = await deploy_console(settings(workdir=str(tmp_path)), DOC["product_id"], "https://github.com/org/x", DOC, t)
    assert out["frontend"]["url"] == "https://web.example"


async def test_missing_keys_or_repository_are_notes_not_errors():
    t, seen = services(existing=False)
    out = await deploy_console(Settings(_env_file=None, render_api_key="", netlify_auth_token=""), "p", None, DOC, t)
    assert out["backend"] is None and out["frontend"] is None and len(out["notes"]) == 2 and not seen
    out = await deploy_console(settings(), "p", None, DOC, t)
    assert "no GitHub repository" in out["notes"][0] and out["frontend"]                   # the pages still go up


def test_the_zip_holds_the_built_pages():
    names = zipfile.ZipFile(io.BytesIO(console_zip(DOC, ""))).namelist()
    assert any(n.startswith("assets/") and n.endswith(".js") for n in names)
    assert site_name("Larkspur Pantry_1A2B") == "larkspur-pantry-1a2b"
