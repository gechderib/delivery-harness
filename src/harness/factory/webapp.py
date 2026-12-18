"""The web side of every product: a small dockerized backend and frontend, written from templates.

The product's WORK is done by app/handler.py, which the harness runs and feeds through its own front door. This
module adds what a client's staff can open in a browser: the product's console. It shows what the software was
built to do (the rules, the numbers, the decisions taken where nobody answered), every release and its gate
result, and the known gaps.

  backend/    FastAPI. Serves the mold and the release history as JSON under /api.
  frontend/   React + Tailwind (Vite). Reads the backend; when the backend is asleep (free hosting sleeps) it
              falls back to the snapshot the harness wrote at release, so the page never comes up empty.
  docker-compose.yml   both, locally: `docker compose up --build`
  render.yaml          the backend on Render (a blueprint)
  netlify.toml         the frontend on Netlify

Nothing here is written by a model: the files are the same for every product, and only product.json differs.
That keeps the builder agent's job small (one file that the gate can judge) and the web side dependable."""
import json

ACTIVITY_TABLE = '''CREATE TABLE IF NOT EXISTS activity (
    id BIGSERIAL PRIMARY KEY, at TIMESTAMPTZ NOT NULL DEFAULT now(), request_id TEXT UNIQUE, kind TEXT, subject TEXT,
    status TEXT, summary TEXT, version TEXT, virtual_now TEXT, seconds DOUBLE PRECISION);'''

SCHEMA_SQL = '''-- The product's own database. Created by the backend when it starts; safe to run again.
CREATE TABLE IF NOT EXISTS product (id TEXT PRIMARY KEY, client TEXT, summary TEXT, mold_version INT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS rules (id TEXT PRIMARY KEY, text TEXT NOT NULL, source TEXT, position INT NOT NULL);
CREATE TABLE IF NOT EXISTS params (name TEXT PRIMARY KEY, value JSONB, position INT NOT NULL);
CREATE TABLE IF NOT EXISTS decisions (id TEXT PRIMARY KEY, decision TEXT, reason TEXT, position INT NOT NULL);
CREATE TABLE IF NOT EXISTS kinds (kind TEXT PRIMARY KEY, work TEXT, position INT NOT NULL);
CREATE TABLE IF NOT EXISTS releases (version TEXT PRIMARY KEY, mold_version INT, checks_passed INT, checks_total INT,
    bugs_caught INT, bugs_planted INT, commit_sha TEXT, run_id TEXT, known_gaps JSONB, position INT NOT NULL);
-- Every piece of work the software handled. Written by the harness as the work is done.
''' + ACTIVITY_TABLE + '''
'''

BACKEND_DB = '''\"\"\"The product's own database (Postgres): what it was built to do, its releases, and the work it has handled.

DATABASE_URL names it. On start the backend creates its tables and loads this release's product.json into them,
so the database always matches the code that is running. The activity table is written by the harness while the
software works, and is never touched here. Without DATABASE_URL the backend serves product.json itself.\"\"\"
import json
import os
import pathlib

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

HERE = pathlib.Path(__file__).parent


def url() -> str:
    return os.environ.get("DATABASE_URL", "")


def schema() -> str:
    """This product's own schema. One Postgres instance can hold several products, each in its schema."""
    name = os.environ.get("DB_SCHEMA", "public")
    if not name.replace("_", "").isalnum():
        raise ValueError("DB_SCHEMA may hold letters, digits and underscores only")
    return name


def connect():
    db = psycopg.connect(url(), row_factory=dict_row, connect_timeout=10)
    db.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema()}"')
    db.execute(f'SET search_path TO "{schema()}"')
    return db


def add_activity(rows: list) -> int:
    """Rows reported by the harness. A request id already stored is skipped, so a report can be sent again."""
    n = 0
    with connect() as db:
        for r in rows[:500]:
            n += db.execute(
                "INSERT INTO activity (request_id, kind, subject, status, summary, version, virtual_now, seconds) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (request_id) DO NOTHING",
                (r.get("request_id"), r.get("kind"), r.get("subject"), r.get("status"), str(r.get("summary") or "")[:500],
                 r.get("version"), r.get("virtual_now"), r.get("seconds"))).rowcount
    return n


def load_release(doc: dict) -> None:
    \"\"\"Create the tables and replace what describes the product with this release's product.json.\"\"\"
    with connect() as db:
        db.execute((HERE / "schema.sql").read_text())
        for table in ("product", "rules", "params", "decisions", "kinds", "releases"):
            db.execute(f"DELETE FROM {table}")
        db.execute("INSERT INTO product (id, client, summary, mold_version) VALUES (%s, %s, %s, %s)",
                   (doc["product_id"], doc.get("client"), doc.get("summary"), doc.get("mold_version")))
        for n, r in enumerate(doc.get("rules", [])):
            db.execute("INSERT INTO rules VALUES (%s, %s, %s, %s) ON CONFLICT (id) DO NOTHING",
                       (r["id"], r.get("text", ""), r.get("source"), n))
        for n, (k, v) in enumerate(doc.get("params", {}).items()):
            db.execute("INSERT INTO params VALUES (%s, %s, %s)", (k, Jsonb(v), n))
        for n, d in enumerate(doc.get("defaults", [])):
            db.execute("INSERT INTO decisions VALUES (%s, %s, %s, %s) ON CONFLICT (id) DO NOTHING",
                       (str(d.get("id") or n), d.get("decision"), d.get("reason"), n))
        for n, k in enumerate(doc.get("kinds", [])):
            db.execute("INSERT INTO kinds VALUES (%s, %s, %s) ON CONFLICT (kind) DO NOTHING", (k.get("kind"), k.get("work"), n))
        for n, r in enumerate(doc.get("releases", [])):
            db.execute("INSERT INTO releases VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                       (r["version"], r.get("mold_version"), r.get("checks_passed"), r.get("checks_total"),
                        r.get("bugs_caught"), r.get("bugs_planted"), r.get("commit"), r.get("run_id"),
                        Jsonb(r.get("known_gaps") or []), n))


def product() -> dict:
    with connect() as db:
        p = db.execute("SELECT * FROM product LIMIT 1").fetchone()
        rows = lambda q: db.execute(q).fetchall()  # noqa: E731
        return {
            "product_id": p["id"], "client": p["client"], "summary": p["summary"], "mold_version": p["mold_version"],
            "rules": rows("SELECT id, text, source FROM rules ORDER BY position"),
            "params": {r["name"]: r["value"] for r in rows("SELECT name, value FROM params ORDER BY position")},
            "defaults": rows("SELECT id, decision, reason FROM decisions ORDER BY position"),
            "kinds": rows("SELECT kind, work FROM kinds ORDER BY position"),
            "releases": [{**r, "commit": r.pop("commit_sha")} for r in rows(
                "SELECT version, mold_version, checks_passed, checks_total, bugs_caught, bugs_planted, commit_sha, "
                "run_id, known_gaps FROM releases ORDER BY position")],
            "activity": activity(db), "storage": "database"}


def activity(db=None, limit: int = 50) -> dict:
    own = db is None
    db = db or connect()
    try:
        by = {r["status"] or "unknown": r["n"] for r in
              db.execute("SELECT status, count(*) AS n FROM activity GROUP BY status").fetchall()}
        recent = db.execute("SELECT at, kind, subject, status, summary, version, seconds FROM activity "
                            "ORDER BY id DESC LIMIT %s", (limit,)).fetchall()
        return {"total": sum(by.values()), "by_status": by,
                "recent": [{**r, "at": r["at"].isoformat(timespec="seconds")} for r in recent]}
    finally:
        if own:
            db.close()
'''

BACKEND_MAIN = '''\"\"\"The product console's backend: what this software was built to do, its releases, and the work it handled.

With DATABASE_URL set it reads the product's own Postgres database (see db.py). Without one, or while the
database cannot be reached, it serves the product.json that ships with the release, so the console never goes dark.\"\"\"
import json
import logging
import os
import pathlib
from contextlib import asynccontextmanager

import hmac

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from . import db

log = logging.getLogger("console")
ROOT = pathlib.Path(os.environ.get("PRODUCT_ROOT") or pathlib.Path(__file__).resolve().parents[2])


def _file() -> dict:
    path = ROOT / "product.json"
    if not path.exists():
        raise HTTPException(404, "product.json is not in this release")
    return {**json.loads(path.read_text()), "activity": {"total": 0, "by_status": {}, "recent": []}, "storage": "files"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    if db.url():
        try:
            db.load_release(_file())
        except Exception as e:  # the console still works from the file
            log.warning("database not loaded: %s", e)
    yield


app = FastAPI(title="Product console", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("ALLOWED_ORIGINS", "*").split(","),
                   allow_methods=["GET"], allow_headers=["*"])


def _product() -> dict:
    if db.url():
        try:
            return db.product()
        except Exception as e:
            log.warning("database read failed, serving the file: %s", e)
    return _file()


@app.get("/api/health")
def health() -> dict:
    p = _product()
    return {"status": "ok", "product": p.get("product_id"), "storage": p["storage"]}


@app.get("/api/product")
def product() -> dict:
    \"\"\"Everything the console shows, in one document.\"\"\"
    return _product()


@app.get("/api/rules")
def rules() -> list:
    return _product().get("rules", [])


@app.get("/api/releases")
def releases() -> list:
    return _product().get("releases", [])


@app.get("/api/activity")
def activity() -> dict:
    \"\"\"The work the software has handled, newest first.\"\"\"
    return _product()["activity"]


@app.post("/api/activity")
def report_activity(rows: list[dict], authorization: str = Header(default="")) -> dict:
    \"\"\"The harness reports each piece of work it served. Needs the token set at deployment.\"\"\"
    token = os.environ.get("ACTIVITY_TOKEN", "")
    if not token or not hmac.compare_digest(authorization, f"Bearer {token}"):
        raise HTTPException(401, "not allowed")
    if not db.url():
        raise HTTPException(503, "this console has no database")
    return {"stored": db.add_activity(rows)}
'''

BACKEND_DOCKERFILE = '''# Build from the repository root:  docker build -f backend/Dockerfile .
FROM python:3.12-slim
WORKDIR /srv
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend backend
COPY mold mold
COPY product.json product.json
ENV PRODUCT_ROOT=/srv PORT=8000
EXPOSE 8000
CMD ["sh", "-c", "uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT}"]
'''

FRONTEND_PACKAGE = {
    "name": "product-console", "private": True, "version": "1.0.0", "type": "module",
    "scripts": {"dev": "vite", "build": "vite build", "preview": "vite preview"},
    "dependencies": {"react": "^18.3.1", "react-dom": "^18.3.1"},
    "devDependencies": {"@vitejs/plugin-react": "^4.3.4", "autoprefixer": "^10.4.20", "postcss": "^8.4.49",
                        "tailwindcss": "^3.4.17", "vite": "^5.4.11"},
}

FRONTEND_INDEX = '''<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>__TITLE__</title>
  </head>
  <body class="bg-slate-50 text-slate-900">
    <div id="root"></div>
    <script type="module" src="/src/main.jsx"></script>
  </body>
</html>
'''

FRONTEND_MAIN = '''import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import "./index.css";

createRoot(document.getElementById("root")).render(<App />);
'''

FRONTEND_APP = '''import { useEffect, useMemo, useState } from "react";

// Where the backend is: config.json (written at deployment), or the address given at build time.
async function apiUrl() {
  try {
    const r = await fetch("/config.json");
    if (r.ok) { const c = await r.json(); if (c.api_url) return c.api_url; }
  } catch (e) { /* no config: use the build-time address */ }
  return import.meta.env.VITE_API_URL || "";
}

// The backend first; the snapshot written at release when the backend is asleep or not deployed.
async function load() {
  const API = await apiUrl();
  if (API) {
    try {
      const r = await fetch(`${API}/api/product`, { signal: AbortSignal.timeout(8000) });
      if (r.ok) return { data: await r.json(), source: "live" };
    } catch (e) { /* fall through to the snapshot */ }
  }
  const r = await fetch("/product.json");
  return { data: await r.json(), source: "snapshot" };
}

const TONES = {
  slate: "bg-slate-100 text-slate-700 ring-slate-200",
  green: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  amber: "bg-amber-50 text-amber-800 ring-amber-200",
  indigo: "bg-indigo-50 text-indigo-700 ring-indigo-200",
  white: "bg-white/15 text-white ring-white/30",
};

function Pill({ children, tone = "slate" }) {
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset ${TONES[tone]}`}>
      {children}
    </span>
  );
}

function Card({ title, hint, children, id }) {
  return (
    <section id={id} className="scroll-mt-20 rounded-2xl border border-slate-200 bg-white shadow-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-slate-100 px-6 py-4">
        <h2 className="text-base font-semibold text-slate-900">{title}</h2>
        {hint && <p className="text-xs text-slate-500">{hint}</p>}
      </div>
      <div className="px-6 py-5">{children}</div>
    </section>
  );
}

function Stat({ label, value, sub, tone = "text-slate-900" }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
      <p className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</p>
      <p className={`mt-2 text-3xl font-semibold tabular-nums ${tone}`}>{value}</p>
      {sub && <p className="mt-1 text-xs text-slate-500">{sub}</p>}
    </div>
  );
}

// Where a rule came from, in plain words.
function sourceOf(source = "") {
  if (source.startsWith("confirmed")) return { label: `confirmed by ${source.split(":")[1] || "the client"}`, tone: "green" };
  if (source.startsWith("change")) return { label: `change order ${source.split(":")[1] || ""}`, tone: "indigo" };
  if (source === "default") return { label: "decided by the harness", tone: "amber" };
  return { label: "from the order", tone: "slate" };
}

// A number of the mold: {value, unit, source}, or a bare value in older molds.
function figure(v) {
  const o = v && typeof v === "object" && !Array.isArray(v) && "value" in v ? v : { value: v };
  const raw = o.value;
  const unit = String(o.unit || "").toLowerCase();
  if (raw === null || raw === undefined || raw === "") return { text: "not set", note: "", source: o.source };
  if (unit === "cents" && typeof raw === "number") {
    return { text: (raw / 100).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }),
             note: `${raw.toLocaleString()} cents`, source: o.source };
  }
  if (typeof raw === "number") return { text: raw.toLocaleString(), note: unit === "count" ? "" : unit, source: o.source };
  if (typeof raw === "boolean") return { text: raw ? "yes" : "no", note: "", source: o.source };
  if (typeof raw === "object") return { text: Array.isArray(raw) ? raw.join(", ") : JSON.stringify(raw), note: "", source: o.source };
  return { text: String(raw), note: unit === "text" ? "" : unit, source: o.source };
}

// refund_approval_limit_cents -> "Refund approval limit"
function nameOf(key) {
  const words = String(key).replace(/_(cents|days|percent|count|text)$/, "").replace(/[_-]+/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export default function App() {
  const [state, setState] = useState({ data: null, source: "", error: "" });
  const [query, setQuery] = useState("");
  useEffect(() => {
    load().then((s) => { document.title = `${s.data.client}: product console`; setState({ ...s, error: "" }); })
      .catch((e) => setState({ data: null, source: "", error: String(e) }));
  }, []);
  const p = state.data;
  const rules = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (p?.rules || []).filter((r) => !q || `${r.id} ${r.text} ${r.source}`.toLowerCase().includes(q));
  }, [p, query]);

  if (state.error) {
    return <div className="grid min-h-screen place-items-center p-10 text-red-700">Could not load the product: {state.error}</div>;
  }
  if (!p) {
    return (
      <div className="grid min-h-screen place-items-center">
        <div className="h-8 w-8 animate-spin rounded-full border-4 border-slate-200 border-t-indigo-600" />
      </div>
    );
  }

  const releases = p.releases || [];
  const live = releases[releases.length - 1];
  const allPassed = live && live.checks_passed === live.checks_total;
  const confirmed = p.rules.filter((r) => (r.source || "").startsWith("confirmed")).length;
  const act = p.activity || { total: 0, by_status: {}, recent: [] };
  const nav = [["activity", "Work handled"], ["rules", "Rules"], ["work", "Work"], ["numbers", "Numbers"], ["decisions", "Decisions"], ["releases", "Releases"]];

  return (
    <div className="min-h-screen bg-slate-50 text-slate-800">
      <header className="bg-gradient-to-br from-slate-900 via-indigo-950 to-indigo-800 text-white">
        <div className="mx-auto max-w-6xl px-5 pb-12 pt-10">
          <div className="flex flex-wrap items-center gap-2">
            {live ? <Pill tone="white"><span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />live · v{live.version}</Pill>
                  : <Pill tone="white">not released yet</Pill>}
            <Pill tone="white">{state.source === "live" ? "data from the backend" : "data from the release snapshot"}</Pill>
          </div>
          <h1 className="mt-4 text-4xl font-bold tracking-tight sm:text-5xl">{p.client}</h1>
          <p className="mt-4 max-w-3xl text-base leading-relaxed text-indigo-100">{p.summary}</p>
          <p className="mt-5 font-mono text-xs text-indigo-300">{p.product_id} · mold v{p.mold_version}</p>
        </div>
      </header>

      <nav className="sticky top-0 z-10 border-b border-slate-200 bg-white/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl gap-1 overflow-x-auto px-5 py-2 text-sm">
          {nav.map(([id, label]) => (
            <a key={id} href={`#${id}`} className="rounded-lg px-3 py-1.5 font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900">{label}</a>
          ))}
        </div>
      </nav>

      <main className="mx-auto max-w-6xl space-y-6 px-5 py-8">
        <div className="-mt-0 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Stat label="Rules" value={p.rules.length} sub={`${confirmed} confirmed by the client's people`} />
          <Stat label="Checks passed" value={live ? `${live.checks_passed}/${live.checks_total}` : "–"}
                sub="written by an examiner the builder never sees" tone={allPassed ? "text-emerald-600" : "text-amber-600"} />
          <Stat label="Planted bugs caught" value={live?.bugs_planted ? `${live.bugs_caught}/${live.bugs_planted}` : "–"}
                sub="bugs put in on purpose to test the checks" />
          <Stat label="Work handled" value={act.total} sub={p.storage === "database" ? "recorded in the product's database" : "no database connected"} />
        </div>

        {live?.known_gaps?.length > 0 && (
          <div className="rounded-2xl border border-amber-200 bg-amber-50 px-6 py-5">
            <p className="text-sm font-semibold text-amber-900">Known gaps in v{live.version}</p>
            <p className="mt-1 text-xs text-amber-800">Released above the pass threshold with these checks failing. They are listed so nobody has to find them.</p>
            <ul className="mt-3 space-y-1 text-sm text-amber-900">
              {live.known_gaps.map((g, i) => (
                <li key={i} className="flex gap-2"><span className="font-mono font-semibold">{g.rule}</span><span>the app {g.miss}</span></li>
              ))}
            </ul>
          </div>
        )}

        <Card id="activity" title="Work handled" hint={p.storage === "database" ? "from the product's own database" : "no database connected"}>
          {act.total === 0 ? (
            <p className="text-sm text-slate-500">No work recorded yet. Each ticket or event the software handles appears here.</p>
          ) : (
            <>
              <div className="mb-4 flex flex-wrap gap-2">
                <Pill tone="indigo">{act.total} in total</Pill>
                {Object.entries(act.by_status).map(([k, n]) => (
                  <Pill key={k} tone={k === "handled" ? "green" : k === "deferred" ? "amber" : "slate"}>{n} {k}</Pill>
                ))}
              </div>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[40rem] text-left text-sm">
                  <thead className="text-xs uppercase tracking-wide text-slate-500">
                    <tr><th className="pb-3">When</th><th className="pb-3">Work</th><th className="pb-3">Outcome</th><th className="pb-3">What was done</th><th className="pb-3">Version</th></tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {act.recent.map((a, i) => (
                      <tr key={i} className="align-top">
                        <td className="whitespace-nowrap py-2.5 text-xs text-slate-500">{(a.at || "").replace("T", " ").slice(0, 19)}</td>
                        <td className="py-2.5"><span className="font-mono text-xs text-indigo-700">{a.kind}</span><br /><span className="text-xs text-slate-500">{a.subject}</span></td>
                        <td className="py-2.5"><Pill tone={a.status === "handled" ? "green" : a.status === "deferred" ? "amber" : "slate"}>{a.status}</Pill></td>
                        <td className="py-2.5 text-slate-700">{a.summary}</td>
                        <td className="py-2.5 text-xs text-slate-500">v{a.version}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </Card>

        <Card id="rules" title="Rules the software follows" hint={`${rules.length} of ${p.rules.length} shown`}>
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search the rules…"
                 className="mb-4 w-full rounded-xl border border-slate-200 bg-slate-50 px-4 py-2 text-sm outline-none focus:border-indigo-400 focus:bg-white focus:ring-2 focus:ring-indigo-100" />
          <ul className="divide-y divide-slate-100">
            {rules.map((r) => {
              const s = sourceOf(r.source);
              return (
                <li key={r.id} className="flex flex-col gap-2 py-4 sm:flex-row sm:gap-5">
                  <span className="h-fit w-12 shrink-0 rounded-lg bg-indigo-600 py-1 text-center font-mono text-xs font-semibold text-white">{r.id}</span>
                  <div className="min-w-0 flex-1">
                    <p className="text-sm leading-relaxed text-slate-800">{r.text}</p>
                    <div className="mt-2"><Pill tone={s.tone}>{s.label}</Pill></div>
                  </div>
                </li>
              );
            })}
            {rules.length === 0 && <li className="py-6 text-center text-sm text-slate-500">No rule matches “{query}”.</li>}
          </ul>
        </Card>

        {p.kinds?.length > 0 && (
          <Card id="work" title="Work that arrives" hint="what the software does with each kind">
            <ul className="space-y-4">
              {p.kinds.map((k) => (
                <li key={k.kind} className="rounded-xl bg-slate-50 p-4">
                  <p className="font-mono text-sm font-semibold text-indigo-700">{k.kind}</p>
                  <p className="mt-1 text-sm leading-relaxed text-slate-700">{k.work}</p>
                </li>
              ))}
            </ul>
          </Card>
        )}

        <div className="grid gap-6 lg:grid-cols-2">
          <Card id="numbers" title="Numbers" hint="every figure the rules use">
            <dl className="divide-y divide-slate-100">
              {Object.entries(p.params || {}).map(([k, v]) => {
                const f = figure(v);
                const s = f.source ? sourceOf(f.source) : null;
                return (
                  <div key={k} className="grid grid-cols-1 gap-x-4 gap-y-2 py-3.5 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-start">
                    <dt className="min-w-0">
                      <p className="text-sm font-medium leading-snug text-slate-900">{nameOf(k)}</p>
                      <p className="mt-0.5 break-all font-mono text-[11px] leading-snug text-slate-400">{k}</p>
                      {s && <div className="mt-1.5"><Pill tone={s.tone}>{s.label}</Pill></div>}
                    </dt>
                    <dd className="min-w-0 sm:max-w-[14rem] sm:text-right">
                      <p className="break-words text-base font-semibold tabular-nums leading-snug text-slate-900">{f.text}</p>
                      {f.note && <p className="mt-0.5 text-xs text-slate-500">{f.note}</p>}
                    </dd>
                  </div>
                );
              })}
              {Object.keys(p.params || {}).length === 0 && <p className="py-2 text-sm text-slate-500">The rules use no numbers.</p>}
            </dl>
          </Card>
          <Card id="decisions" title="Decisions where nobody answered" hint="taken by the harness and marked as such">
            <ul className="space-y-4 text-sm">
              {p.defaults.map((d) => (
                <li key={d.id} className="border-l-2 border-amber-300 pl-4">
                  <p className="leading-relaxed text-slate-800">{d.decision}</p>
                  {d.reason && <p className="mt-1 text-xs leading-relaxed text-slate-500">{d.reason}</p>}
                </li>
              ))}
              {p.defaults.length === 0 && <li className="text-slate-500">None: every rule was confirmed.</li>}
            </ul>
          </Card>
        </div>

        <Card id="releases" title="Releases" hint="a version goes live only through the gate">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[36rem] text-left text-sm">
              <thead className="text-xs uppercase tracking-wide text-slate-500">
                <tr><th className="pb-3">Version</th><th className="pb-3">Gate</th><th className="pb-3">Planted bugs</th><th className="pb-3">Commit</th><th className="pb-3">Run</th></tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {[...releases].reverse().map((r) => (
                  <tr key={r.version}>
                    <td className="py-3 font-semibold text-slate-900">v{r.version}{r === live && <span className="ml-2"><Pill tone="green">live</Pill></span>}</td>
                    <td><Pill tone={r.checks_passed === r.checks_total ? "green" : "amber"}>{r.checks_passed} of {r.checks_total} checks</Pill></td>
                    <td className="tabular-nums">{r.bugs_planted ? `${r.bugs_caught} of ${r.bugs_planted} caught` : "not run"}</td>
                    <td className="font-mono text-xs text-slate-600">{(r.commit || "").slice(0, 10)}</td>
                    <td className="text-xs text-slate-500">{r.run_id}</td>
                  </tr>
                ))}
                {releases.length === 0 && <tr><td colSpan={5} className="py-6 text-center text-slate-500">No release yet.</td></tr>}
              </tbody>
            </table>
          </div>
        </Card>
      </main>

      <footer className="border-t border-slate-200 bg-white">
        <div className="mx-auto max-w-6xl px-5 py-6 text-xs text-slate-500">
          Built, checked and released by the Verified Delivery Harness. The software's work runs inside the harness; this page shows what it was built to do.
        </div>
      </footer>
    </div>
  );
}
'''

FRONTEND_DOCKERFILE = '''# Build from the repository root:  docker build -f frontend/Dockerfile .
FROM node:22-alpine AS build
WORKDIR /web
COPY frontend/package.json ./
RUN npm install --no-audit --no-fund
COPY frontend ./
ARG VITE_API_URL=""
ENV VITE_API_URL=$VITE_API_URL
RUN npm run build

FROM nginx:1.27-alpine
COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 80
'''

NGINX = '''server {
  listen 80;
  root /usr/share/nginx/html;
  location / { try_files $uri /index.html; }
}
'''

COMPOSE = '''# The product console on your own machine:  docker compose up --build
#   frontend  http://localhost:8080      backend  http://localhost:8000/api/product
services:
  db:
    image: postgres:16
    environment: {POSTGRES_USER: product, POSTGRES_PASSWORD: product, POSTGRES_DB: product}
    volumes: [dbdata:/var/lib/postgresql/data]
    healthcheck: {test: ["CMD-SHELL", "pg_isready -U product"], interval: 3s, retries: 20}
  backend:
    build: {context: ., dockerfile: backend/Dockerfile}
    environment: {DATABASE_URL: "postgresql://product:product@db:5432/product", ACTIVITY_TOKEN: "local-only"}
    ports: ["8000:8000"]
    depends_on:
      db: {condition: service_healthy}
  frontend:
    build:
      context: .
      dockerfile: frontend/Dockerfile
      args: {VITE_API_URL: "http://localhost:8000"}
    ports: ["8080:80"]
    depends_on: [backend]
volumes:
  dbdata:
'''

RENDER = '''# Render blueprint: the backend as a free web service, built from backend/Dockerfile.
services:
  - type: web
    name: __NAME__-api
    runtime: docker
    plan: free
    dockerfilePath: ./backend/Dockerfile
    dockerContext: .
    healthCheckPath: /api/health
    autoDeploy: true
    # DATABASE_URL, DB_SCHEMA and ACTIVITY_TOKEN are set by the harness when it deploys: this product's own
    # schema inside the workspace's Postgres instance, reached over Render's internal network only. Add REDIS_URL the same way (a Render Key Value instance) if a later
    # version needs a cache or a queue; this version does not.
'''

NETLIFY = '''# Netlify: the frontend. Set VITE_API_URL to the backend's address in the site's environment.
[build]
  base = "frontend"
  command = "npm install --no-audit --no-fund && npm run build"
  publish = "dist"

[[redirects]]
  from = "/*"
  to = "/index.html"
  status = 200
'''


def product_doc(mold: dict, releases: list) -> dict:
    """What the console shows. `releases` is the product's history, oldest first."""
    return {"product_id": mold["product_id"], "client": mold.get("client"), "summary": mold.get("summary") or "",
            "mold_version": mold.get("version"), "rules": mold.get("rules") or [], "params": mold.get("params") or {},
            "defaults": [{"id": d.get("id"), "decision": d.get("decision"), "reason": d.get("reason")}
                         for d in mold.get("defaults") or []],
            "kinds": [{"kind": k.get("kind"), "work": k.get("work")} for k in mold.get("kinds") or []
                      if isinstance(k, dict)],
            "releases": releases}


def web_files(mold: dict, releases: list) -> dict:
    """Every file of the web side, by its path in the product repository."""
    doc = json.dumps(product_doc(mold, releases), indent=2, ensure_ascii=False)
    name = str(mold["product_id"])
    return {
        "product.json": doc,
        "backend/app/__init__.py": "",
        "backend/app/main.py": BACKEND_MAIN,
        "backend/__init__.py": "",
        "backend/requirements.txt": "fastapi>=0.115\nuvicorn[standard]>=0.30\npsycopg[binary]>=3.2\n",
        "backend/app/db.py": BACKEND_DB,
        "backend/app/schema.sql": SCHEMA_SQL,
        "backend/Dockerfile": BACKEND_DOCKERFILE,
        "frontend/package.json": json.dumps(FRONTEND_PACKAGE, indent=2) + "\n",
        "frontend/index.html": FRONTEND_INDEX.replace("__TITLE__", f"{mold.get('client') or name}: product console"),
        "frontend/vite.config.js": 'import { defineConfig } from "vite";\nimport react from "@vitejs/plugin-react";\n\n'
                                   "export default defineConfig({ plugins: [react()] });\n",
        "frontend/tailwind.config.js": 'export default { content: ["./index.html", "./src/**/*.{js,jsx}"], '
                                       "theme: { extend: {} }, plugins: [] };\n",
        "frontend/postcss.config.js": "export default { plugins: { tailwindcss: {}, autoprefixer: {} } };\n",
        "frontend/src/main.jsx": FRONTEND_MAIN,
        "frontend/src/App.jsx": FRONTEND_APP,
        "frontend/src/index.css": "@tailwind base;\n@tailwind components;\n@tailwind utilities;\n",
        "frontend/public/product.json": doc,
        "frontend/public/_redirects": "/*  /index.html  200\n",
        "frontend/nginx.conf": NGINX,
        "frontend/Dockerfile": FRONTEND_DOCKERFILE,
        "frontend/.gitignore": "node_modules/\ndist/\n",
        "docker-compose.yml": COMPOSE,
        "render.yaml": RENDER.replace("__NAME__", name),
        "netlify.toml": NETLIFY,
    }
