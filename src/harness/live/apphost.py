"""Runs generated apps: loads a version's code, and carries each delivery through it with the SDK's guarantees.

One record per SUBJECT (what the delivery is about), shared by every version of the product, so a request sent
again, an approval that arrives twice and a change-over in between all meet the same record and never act twice.
A subject is finished by the version that started it."""
import ast
import asyncio
import logging
import pathlib
import types
from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import select

from harness.db.engine import insert
from harness.db.models import AppSubject, AppWait
from harness.live import sdk
from harness.world.client import WorldError, is_transient

log = logging.getLogger("harness.apphost")
ALLOWED_IMPORTS = {"re", "math", "json", "datetime", "decimal", "typing", "dataclasses", "collections",
                   "itertools", "functools", "string"}
BANNED_NAMES = {"open", "exec", "eval", "compile", "__import__", "globals", "locals", "vars", "input",
                "breakpoint", "getattr", "setattr", "delattr", "exit", "quit"}
FINAL_STATES = ("done", "failed", "blocked")


class AppRejected(Exception):
    """Generated code that may not run (a banned import, no handler, a syntax error)."""


def vet(source: str) -> list[str]:
    """Static guiderail for generated code: pure-Python logic only. No files, network, processes or reflection;
    the world is reached through ctx, nothing else."""
    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        return [f"syntax error line {e.lineno}: {e.msg}"]
    bad = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            bad += [f"import {a.name} is not allowed" for a in node.names if a.name.split(".")[0] not in ALLOWED_IMPORTS]
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] not in ALLOWED_IMPORTS:
                bad.append(f"from {node.module} import ... is not allowed")
        elif isinstance(node, ast.Name) and node.id in BANNED_NAMES:
            bad.append(f"{node.id} is not allowed")
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            bad.append(f"attribute {node.attr} is not allowed")
    handlers = [n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "handle"]
    if not handlers:
        bad.append("the app must define `async def handle(ctx, kind, payload)`")
    return bad


def load_app(source: str, name: str = "generated_app") -> types.ModuleType:
    problems = vet(source)
    if problems:
        raise AppRejected("; ".join(problems[:8]))
    mod = types.ModuleType(name)
    mod.__dict__.update({"sdk": sdk, "Refused": sdk.Refused, "usd": sdk.usd, "round_half_up": sdk.round_half_up,
                         "days_between": sdk.days_between, "to_date": sdk.to_date, "text_has": sdk.text_has})
    try:
        exec(compile(source, f"<{name}>", "exec"), mod.__dict__)  # vetted above: pure logic, no I/O of its own
    except Exception as e:
        raise AppRejected(f"the app does not import: {type(e).__name__}: {e}")
    return mod


@dataclass
class AppVersion:
    version: str
    module: types.ModuleType
    params: dict
    guards: dict = field(default_factory=dict)
    mutating: set | None = None       # tools that take an idempotency key (from the world's tool list)
    tz: str | None = None
    source_path: str = ""
    mold_path: str = ""
    commit: str | None = None
    kinds: tuple = ()                 # the delivery kinds the mold names

    def known_kind(self, kind: str) -> str:
        """The name the app knows a scheduled job by. People describe a job ("every morning at 09:00") without
        giving the name it is delivered under, so the mold's name for it can differ from the real one, and the
        app would answer "unknown kind" to work it was built to do. A `schedule.` delivery the mold does not
        name is given to the mold's scheduled kind when exactly one fits: the only one there is, or the only
        one whose name starts the delivered name or is started by it. Other families are left alone: running
        "created" work for an "updated" event could act twice."""
        kind = str(kind)
        if kind in self.kinds or not kind.startswith("schedule."):
            return kind
        jobs = [k for k in self.kinds if k.startswith("schedule.")]
        if len(jobs) > 1:
            jobs = [k for k in jobs if kind.startswith(k) or k.startswith(kind)]
        return jobs[0] if len(jobs) == 1 else kind

    def subject(self, kind: str, payload: dict, now: str = "") -> str:
        return (self._subject(kind, payload) + self._firing(kind, now))[:250]

    def _subject(self, kind: str, payload: dict) -> str:
        fn = getattr(self.module, "subject", None)
        if callable(fn):
            try:
                s = fn(kind, payload)
                if isinstance(s, str) and s:
                    return s[:230]
            except Exception:
                log.exception("the app's subject() failed; using the default")
        return sdk.default_subject(kind, payload)[:230]

    def _firing(self, kind: str, now: str) -> str:
        """A scheduled job is due again and again, often with the same payload each time. Without this its
        second firing would look like a repeat of the first and be answered from the record, and the job would
        run once in the whole shift. The virtual day tells firings apart; a duplicate of one firing arrives on
        the same day and is still recognised as a repeat."""
        if not str(kind).startswith("schedule.") or not now:
            return ""
        try:
            return "@" + sdk.to_date(now, self.tz).isoformat()
        except (ValueError, KeyError):
            return ""


def version_from_files(version: str, source_path: str, mold: dict, mold_path: str = "", commit=None) -> AppVersion:
    module = load_app(pathlib.Path(source_path).read_text(), f"app_{version.replace('.', '_')}")
    params = {k: (v.get("value") if isinstance(v, dict) else v) for k, v in (mold.get("params") or {}).items()}
    tools = mold.get("tools") or []
    mutating = {t["name"] for t in tools if t.get("mutating")} if tools else None
    kinds = tuple(str(k.get("kind")) for k in (mold.get("kinds") or []) if isinstance(k, dict) and k.get("kind"))
    return AppVersion(version, module, params, mold.get("guards") or {}, mutating, mold.get("timezone"),
                      str(source_path), str(mold_path), commit, kinds)


class AppHost:
    def __init__(self, sessions, settings):
        self.sessions, self.settings = sessions, settings
        self._locks: dict = defaultdict(asyncio.Lock)
        self.issues: list[dict] = []  # what went wrong while serving: the next build's to-do list

    # ---- records -------------------------------------------------------------------------------------------
    async def _get(self, pid: str, subject: str) -> dict | None:
        async with self.sessions() as db:
            row = await db.get(AppSubject, (pid, subject))
            return None if row is None else dict(row.record)

    async def _put(self, pid: str, subject: str, rec: dict) -> None:
        async with self.sessions() as db:
            await db.execute(insert(db, AppSubject).values(
                product_id=pid, subject=subject, state=rec["state"], version=rec["version"], record=rec,
            ).on_conflict_do_update(index_elements=["product_id", "subject"],
                                    set_={"state": rec["state"], "record": rec}))
            for wid in rec.get("waits", {}):
                await db.execute(insert(db, AppWait).values(product_id=pid, wait_id=wid, subject=subject)
                                 .on_conflict_do_nothing())
            await db.commit()

    async def waiting_for(self, pid: str, payload) -> tuple[str, str] | None:
        """(wait id, subject) if this payload carries an id some subject is waiting on."""
        ids = [s for s in set(sdk.strings_in(payload)) if len(s) <= 250]
        if not ids:
            return None
        async with self.sessions() as db:
            row = (await db.execute(select(AppWait).where(AppWait.product_id == pid, AppWait.wait_id.in_(ids)))
                   ).scalars().first()
        return None if row is None else (row.wait_id, row.subject)

    async def undecided(self, pid: str, payload) -> bool:
        """True if this payload's id is one a subject of this product is still waiting on: not yet decided and
        not finished. Two runs of one client hand out the same ids (ap_1, ap_2), so a product left loaded from
        an earlier run knows the id too; the event belongs to the product that is still waiting."""
        wait = await self.waiting_for(pid, payload)
        if wait is None:
            return False
        rec = await self._get(pid, wait[1])
        return rec is not None and not rec["approvals"].get(wait[0]) and rec["state"] not in FINAL_STATES

    async def subjects(self, pid: str, *states: str) -> list[str]:
        async with self.sessions() as db:
            r = await db.execute(select(AppSubject.subject).where(AppSubject.product_id == pid,
                                                                  AppSubject.state.in_(states)))
            return list(r.scalars())

    # ---- one delivery --------------------------------------------------------------------------------------
    async def deliver(self, pid: str, live: AppVersion, versions: dict, world_for, kind: str, now: str,
                      payload: dict, models=None, usage: list | None = None) -> dict:
        """`versions` holds every loaded version of the product; `world_for(version)` gives its world client."""
        wait = await self.waiting_for(pid, payload)
        if wait is not None:
            return await self._event(pid, wait, live, versions, world_for, payload, models, usage)
        known = live.known_kind(kind)
        if known != kind:
            log.info("delivery kind %s given to the app as %s", kind, known)
            kind = known
        subject = live.subject(kind, payload, now)
        return await self._run(pid, subject, live, versions, world_for, models, usage,
                               fresh=sdk.new_record(kind, payload, now, live.version))

    async def _event(self, pid, wait, live, versions, world_for, payload, models, usage) -> dict:
        wid, subject = wait
        decision = sdk.decision_of(payload)
        if decision is None:
            return {"status": "handled", "summary": f"event for {wid} carried no decision; nothing changed"}
        async with self._locks[(pid, subject)]:
            rec = await self._get(pid, subject)
            if rec is None:
                return {"status": "handled", "summary": f"event for {wid}: nothing is waiting on it"}
            if rec["approvals"].get(wid) or rec["state"] in FINAL_STATES:
                return {"status": "handled", "summary": f"{wid} was already decided; nothing changed"}
            rec["approvals"][wid] = decision
            await self._put(pid, subject, rec)
        r = await self._run(pid, subject, live, versions, world_for, models, usage)
        return {"status": "handled", "summary": f"{wid} {decision}: {r.get('summary', '')}"[:2000]}

    async def _run(self, pid, subject, live, versions, world_for, models, usage, fresh: dict | None = None) -> dict:
        async with self._locks[(pid, subject)]:
            rec = await self._get(pid, subject)
            if rec is None:
                if fresh is None:
                    return {"status": "handled", "summary": "nothing to resume"}
                rec = fresh
            elif rec["state"] in FINAL_STATES:
                return dict(rec["result"])  # sent again: the first decision, and nothing new happens
            av = versions.get(rec["version"]) or live

            async def save(r):
                await self._put(pid, subject, r)

            for attempt in range(8):
                ctx = sdk.Ctx(world=world_for(av.version), record=rec, subject=subject, params=av.params,
                              guards=av.guards, mutating=av.mutating, save=save, models=models, tz=av.tz,
                              on_model=(usage.append if usage is not None else None))
                try:
                    out = await av.module.handle(ctx, rec["kind"], rec["payload"])
                    if not (isinstance(out, dict) and out.get("status") in ("handled", "deferred", "rejected")):
                        raise TypeError(f"handle returned {out!r}, not ctx.done(...) or ctx.defer(...)")
                    result = {"status": out["status"], "summary": str(out.get("summary") or "")[:2000]}
                    rec["state"] = "waiting" if result["status"] == "deferred" else "done"
                except WorldError as e:  # an outage outlasted the client's own retries: wait and run again
                    if is_transient(e) and attempt < 7:
                        await asyncio.sleep(0 if self.settings.app_env == "test" else min(2 ** attempt, 8))
                        continue
                    result = {"status": "deferred", "summary": f"services unavailable; not finished ({e.code})"}
                    rec["state"] = "running"   # picked up again at the next delivery of it or at a restart
                except sdk.GuardError as e:
                    result, rec["state"] = {"status": "deferred", "summary": f"stopped by the harness: {e}"[:2000]}, "blocked"
                    self._issue(pid, subject, av.version, "guard", str(e))
                except Exception as e:  # the generated code failed: no further action, and the fault is recorded
                    log.exception("app %s %s failed on %s", pid, av.version, subject)
                    result, rec["state"] = {"status": "deferred", "summary": "internal error; left for a person"}, "failed"
                    self._issue(pid, subject, av.version, type(e).__name__, str(e)[:300])
                rec["result"] = result
                await self._put(pid, subject, rec)
                return dict(result)

    def _issue(self, pid, subject, version, kind, text) -> None:
        self.issues.append({"product": pid, "subject": subject, "version": version, "kind": kind, "text": text})
