"""Put a released product's console on the internet: the backend on Render, the frontend on Netlify.

This is the WEB side only. The product's work (app/handler.py) is deployed by the harness itself and fed through
its front door; nothing here is on that path. So this runs in the background after a release, and whatever goes
wrong here is written to the ledger and never stops a release, a shift or a change order.

  Render    a free Docker web service built from the product's public GitHub repository (backend/Dockerfile).
            Created once per product; a later release triggers a new deploy of the same service.
  Netlify   a site per product. The pages are the same for every product (built once, kept in web_dist/), so a
            deploy is one zip: those pages + product.json + config.json (where the backend is) + _redirects.

Keys: RENDER_API_KEY and NETLIFY_AUTH_TOKEN in .env. With neither, nothing is deployed and the ledger says so.
The calls follow the two services' public API references as read on 2026-12-17."""
import io
import json
import logging
import pathlib
import re
import zipfile

import httpx

log = logging.getLogger("harness.deploy")
RENDER, NETLIFY = "https://api.render.com/v1", "https://api.netlify.com/api/v1"
WEB_DIST = pathlib.Path(__file__).parent / "web_dist"
AGENT = {"User-Agent": "delivery-harness"}


def site_name(product_id: str) -> str:
    """A name both services accept: lower case letters, digits and dashes."""
    return re.sub(r"[^a-z0-9-]+", "-", product_id.lower()).strip("-")[:55]


def console_zip(product_doc: dict, api_url: str) -> bytes:
    """The frontend as Netlify takes it: the built pages plus this product's data."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(WEB_DIST.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(WEB_DIST).as_posix())
        z.writestr("product.json", json.dumps(product_doc, ensure_ascii=False))
        z.writestr("config.json", json.dumps({"api_url": api_url}))
        z.writestr("_redirects", "/*  /index.html  200\n")
    return buf.getvalue()


async def deploy_backend(http: httpx.AsyncClient, key: str, product_id: str, repo_url: str, region: str = "oregon") -> dict:
    """-> {"url", "service_id", "created"}. Raises on a refusal, with the service's own message."""
    h = {"Authorization": f"Bearer {key}", "Accept": "application/json", **AGENT}
    name = f"{site_name(product_id)}-api"[:60]
    r = await http.get(f"{RENDER}/owners", headers=h, params={"limit": 20})
    r.raise_for_status()
    owner = r.json()[0]["owner"]["id"]
    r = await http.get(f"{RENDER}/services", headers=h, params={"name": name, "ownerId": owner, "limit": 20})
    r.raise_for_status()
    found = next((i["service"] for i in r.json() if i["service"].get("name") == name), None)
    if found:  # a later release of the same product: build the new commit on the same address
        d = await http.post(f"{RENDER}/services/{found['id']}/deploys", headers=h, json={"clearCache": "do_not_clear"})
        if d.status_code >= 300:
            raise RuntimeError(f"Render deploy refused ({d.status_code}): {d.text[:200]}")
        return {"url": (found.get("serviceDetails") or {}).get("url"), "service_id": found["id"], "created": False}
    body = {"type": "web_service", "name": name, "ownerId": owner, "repo": repo_url.removesuffix(".git"),
            "branch": "main", "autoDeployTrigger": "commit",
            "serviceDetails": {"runtime": "docker", "plan": "free", "region": region, "healthCheckPath": "/api/health",
                               "envSpecificDetails": {"dockerfilePath": "./backend/Dockerfile", "dockerContext": "."}}}
    r = await http.post(f"{RENDER}/services", headers=h, json=body)
    if r.status_code >= 300:
        raise RuntimeError(f"Render refused the service ({r.status_code}): {r.text[:300]}")
    svc = r.json()["service"]
    return {"url": (svc.get("serviceDetails") or {}).get("url"), "service_id": svc["id"], "created": True}


async def deploy_frontend(http: httpx.AsyncClient, token: str, product_id: str, product_doc: dict, api_url: str) -> dict:
    """-> {"url", "site_id", "deploy_id", "created"}."""
    h = {"Authorization": f"Bearer {token}", **AGENT}
    name = site_name(product_id)
    r = await http.get(f"{NETLIFY}/sites/{name}.netlify.app", headers=h)
    created = r.status_code != 200
    if created:
        r = await http.post(f"{NETLIFY}/sites", headers=h, json={"name": name})
        if r.status_code == 403:  # the token's default team may not create sites: try each team it belongs to
            teams = await http.get(f"{NETLIFY}/accounts", headers=h)
            for team in (teams.json() if teams.status_code == 200 else []):
                r = await http.post(f"{NETLIFY}/{team['slug']}/sites", headers=h, json={"name": name})
                if r.status_code < 300:
                    break
        if r.status_code >= 300:
            raise RuntimeError(f"Netlify refused the site ({r.status_code}): {r.text[:300]}")
    site = r.json()
    d = await http.post(f"{NETLIFY}/sites/{site['id']}/deploys", headers={**h, "Content-Type": "application/zip"},
                        content=console_zip(product_doc, api_url))
    if d.status_code >= 300:
        raise RuntimeError(f"Netlify refused the deploy ({d.status_code}): {d.text[:300]}")
    return {"url": site.get("ssl_url") or site.get("url"), "site_id": site["id"], "deploy_id": d.json().get("id"),
            "created": created}


async def deploy_console(settings, product_id: str, repo_url: str | None, product_doc: dict,
                         transport: httpx.AsyncBaseTransport | None = None) -> dict:
    """Both sides. Each is tried on its own; the result says what happened to each, in words fit for the ledger."""
    out: dict = {"backend": None, "frontend": None, "notes": []}
    async with httpx.AsyncClient(timeout=60, transport=transport) as http:
        if not settings.render_api_key:
            out["notes"].append("backend not deployed: no RENDER_API_KEY")
        elif not repo_url or "github.com" not in repo_url:
            out["notes"].append("backend not deployed: the product has no GitHub repository for Render to build")
        else:
            try:
                out["backend"] = await deploy_backend(http, settings.render_api_key, product_id, repo_url,
                                                      settings.render_region)
            except Exception as e:
                out["notes"].append(f"backend not deployed: {str(e)[:240]}")
        if not settings.netlify_auth_token:
            out["notes"].append("frontend not deployed: no NETLIFY_AUTH_TOKEN")
        else:
            try:
                out["frontend"] = await deploy_frontend(http, settings.netlify_auth_token, product_id, product_doc,
                                                        (out["backend"] or {}).get("url") or "")
            except Exception as e:
                out["notes"].append(f"frontend not deployed: {str(e)[:240]}")
    return out
