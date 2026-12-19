"""The stage loop: an order goes in, a checked, released, running app comes out. No part of it knows the client.

  new product:  discover -> explore -> analyse -> [examine || implement] -> evaluate (repair, referee) -> release
  change order: analyse -> [examine || implement] -> evaluate -> release beside the old version -> switch

Every stage run is a ledger line. Every build or repair is a commit that names its issue and the run. The checks
live in examiner/<product>/ on the harness side; the product repository never holds them."""
import asyncio
import json
import logging
import pathlib
import re
from datetime import datetime, timezone

from sqlalchemy import select

from harness.db.models import QA
from harness.factory import casebook, gate, stages
from harness.factory.agents import AGENTS, escalate
from harness.factory.conversation import ask as ask_person
from harness.factory.conversation import write_conversation
from harness.factory.deploy import deploy_console
from harness.factory.repo import ProductRepo
from harness.factory.webapp import web_files
from harness.live.apphost import AppRejected, version_from_files, vet
from harness.world.client import WorldError, is_real_world_url, unwrap

log = logging.getLogger("harness.factory")
ID_LIKE = re.compile(r"\b[A-Z]{2,}[-_ ]?\d{2,}\b|\bpractice\b|\bexample\b", re.I)


class Held(Exception):
    """The gate did not release. The order stops before the shift starts, with the reason in its status."""


def shrink(o, depth: int = 0, keep: int = 2):
    """A sample answer cut to its shape: long lists to `keep` items, long strings to their start."""
    if isinstance(o, dict):
        return {k: shrink(v, depth + 1, keep) for k, v in list(o.items())[:40]}
    if isinstance(o, list):
        return [shrink(v, depth + 1, keep) for v in o[:keep]]
    if isinstance(o, str) and len(o) > 300:
        return o[:300] + "…"
    return o


def _load(path: pathlib.Path):
    return json.loads(path.read_text()) if path.exists() else None


def _dump(path: pathlib.Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=str))


# ---- discover ------------------------------------------------------------------------------------------------------
async def discover(rt, models, world, order: dict, people: list, brief: str, tools: list,
                   again: list | None = None, flags: list | None = None) -> list[dict]:
    """Ask in rounds: the people's own suggested questions, a planned first round, then follow-ups on what the
    answers left open. Every answer is saved as it arrives, so a restart continues instead of asking again."""
    oid, cap = order["order_id"], min(rt.settings.max_questions, stages.MAX_QUESTIONS)
    async with rt.sessions() as db:
        rows = (await db.execute(select(QA).where(QA.order_id == oid).order_by(QA.idx))).scalars().all()
    done = {r.key: (r.persona, r.answer, r.question) for r in rows}

    def qa_list():
        return [{"key": k, "persona": p, "question": q, "answer": a} for k, (p, a, q) in done.items()]

    async def ask(batch):
        for q in batch:
            if len(done) >= cap:
                return
            if q["key"] not in done:
                await ask_person(world, rt.sessions, oid, len(done), q["persona"], q["key"], q["question"], done)

    await ask([{"key": f"s_{p['id']}_{n}", "persona": p["id"], "question": t.strip()}
               for p in people for n, t in enumerate(p.get("suggested_questions") or []) if isinstance(t, str) and t.strip()])
    # questions that earned a rule in an earlier run of this client are asked again first: this run's own planner
    # may word things differently and miss what the last one found
    ids = {p["id"] for p in people}
    await ask([q for q in again or [] if q["persona"] in ids])
    # one open question each: people name the rules they own, and the planner then asks about each by name
    await ask([{"key": f"own_{p['id']}", "persona": p["id"],
                "question": "Which rules and numbers in your area must the software follow? Please name each one."}
               for p in people])
    # a yes/no mark on the client's records usually has a rule behind it that nobody thinks to mention
    await ask([{"key": f"flag_{p['id']}_{f}"[:60], "persona": p["id"],
                "question": f"Some records are marked '{f.replace('_', ' ')}' ({f}). What must the software do "
                            "differently for those? Please give the exact rule."}
               for f in (flags or [])[:3] for p in people])
    # what to do when a request is silent on something: left unasked, the builder stops and asks every customer
    await ask([{"key": f"silent_{p['id']}", "persona": p["id"],
                "question": "When a request leaves out a detail one of your rules depends on, should the software "
                            "assume the usual case and act, or stop and ask? Which details must always be asked for?"}
               for p in people[:2]])
    # real ids to explore the practice copy with: without them the builder and the examiner guess the same shapes
    tech = [p for p in people if re.search(r"\b(it|engineer|system|tech|developer|platform|data)\b", str(p.get("role") or "").lower().replace("-", " "))]
    await ask([{"key": f"ids_{p['id']}", "persona": p["id"],
                "question": "Which example ids exist in the practice copy that I can test with?"}
               for p in (tech or people[-1:])])
    public = [{"id": p["id"], "name": p.get("display_name"), "role": p.get("role")} for p in people]
    for first, budget in ((True, 26), (False, 14), (False, 10)):
        left = cap - len(done)
        if left <= 0:
            break
        try:
            batch = await stages.plan_questions(models, order["request_text"], brief, public, tools, qa_list(),
                                                min(budget, left), first)
        except Exception as e:  # this round is lost; the next one still sees every answer so far
            log.warning("could not plan questions: %s", e)
            continue
        if not batch:
            break
        await ask(batch)
    return qa_list()


def asked_before(pid: str, mold_dir, conv_dir="conversations") -> list[dict]:
    """The questions whose answers an earlier mold of the same client cited as the source of a rule or a number
    (products of one client share the id up to its last part). One question per different answer."""
    prefix, out, seen = pid.rsplit("-", 1)[0], [], set()
    for path in sorted(pathlib.Path(mold_dir).glob(f"{prefix}-*.v1.json")):
        other = path.name[:-len(".v1.json")]
        conv = pathlib.Path(conv_dir) / f"{other}.jsonl"
        if other == pid or not conv.exists():
            continue
        try:
            mold = json.loads(path.read_text())
            qa = {q["key"]: q for q in map(json.loads, conv.read_text().splitlines())}
        except (ValueError, KeyError, TypeError):
            continue
        sources = [r.get("source") for r in mold.get("rules") or []] + [v.get("source") for v in (mold.get("params") or {}).values()]
        for src in sources:
            parts = str(src or "").split(":")
            q = qa.get(parts[2]) if len(parts) >= 3 and parts[0] == "confirmed" else None
            if q and q.get("answer") and q["answer"] not in seen:
                seen.add(q["answer"])
                out.append({"key": f"again_{q['key']}"[:60], "persona": q["persona"], "question": q["question"]})
    return out


def flag_fields(samples: list) -> list:
    """Names of the yes/no fields in the answers of the client's systems, most common first."""
    count: dict = {}

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if isinstance(v, bool):
                    count[k] = count.get(k, 0) + 1
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    for x in samples:
        walk(x.get("answer"))
    return [k for k, _ in sorted(count.items(), key=lambda kv: (-kv[1], kv[0])) if k not in ("ok", "replayed", "success")]


BROAD = ("", "a", "e", "o", "i", "the", "order", "office")


def _empty(answer) -> bool:
    if isinstance(answer, dict):
        return all(_empty(v) for v in answer.values())
    if isinstance(answer, list):
        return not answer
    return False


def _search_arg(tool: dict) -> str | None:
    """The one text argument of a tool that searches or lists, or None for any other tool."""
    args = tool.get("args") or {}
    if tool.get("mutating") or len(args) != 1 or not re.search(r"(^|_)(search|find|list|lookup)(_|$)", tool["name"]):
        return None
    name, kind = next(iter(args.items()))
    return name if str(kind).startswith("string") and not (name == "id" or name.endswith("_id")) else None


async def widen(world, tools: list, seen: list) -> int:
    """A search that found nothing teaches nothing, and then no single record is ever looked up and the build
    never sees what an order or a ticket looks like. Before giving up, every search tool whose answers so far
    were all empty is tried with a few broad queries (no model call). Returns how many found something."""
    found = 0
    for t in tools:
        arg = _search_arg(t)
        got = [x for x in seen if x["tool"] == t["name"] and "answer" in x]
        if arg is None or any(not _empty(x["answer"]) for x in got):
            continue
        for q in BROAD:
            if any(x["tool"] == t["name"] and x["args"] == {arg: q} for x in seen):
                continue
            try:
                answer = shrink(await world.call(t["name"], {arg: q}))
            except Exception:
                continue
            if not _empty(answer):
                seen.append({"tool": t["name"], "args": {arg: q}, "answer": answer})
                found += 1
                break
    return found


def unsampled(tools: list, samples: list) -> list:
    """Read tools that look one record up and have no real answer among the samples."""
    have = {x["tool"] for x in samples if "answer" in x}
    return [t for t in tools if not t["mutating"] and t["args"] and t["name"] not in have]


async def agree_shapes(models, mold: dict, tools: list, samples: list) -> int:
    """Where the practice copy showed no record, the examiner and the builder would each invent an answer layout,
    and correct code would fail correct checks. One layout is written once and given to both as a sample marked
    `assumed`. It is a guess about the client's systems and is recorded as one. Returns how many were added."""
    missing = unsampled(tools, samples)
    if not missing:
        return 0
    shapes = await stages.assume_shapes(models, mold, missing, samples)
    names = {t["name"] for t in missing}
    n = 0
    for tool, v in shapes.items():
        if tool in names and isinstance(v, dict) and isinstance(v.get("answer"), dict) and v["answer"]:
            samples.append({"tool": tool, "args": v.get("args") if isinstance(v.get("args"), dict) else {},
                            "answer": v["answer"], "assumed": True})
            n += 1
    return n


def _keys(o, depth: int = 0) -> frozenset:
    if isinstance(o, dict) and depth < 4:
        return frozenset(k if not kk else f"{k}.{kk}" for k, v in o.items() for kk in (_keys(v, depth + 1) or {""}))
    if isinstance(o, list) and o:
        return _keys(o[0], depth)
    return frozenset()


def seen_live(log_path, per_tool: int = 2) -> list[dict]:
    """What this client's LIVE systems answered in an earlier run, from the harness's own call log: for each tool
    the answers with the most fields, at most `per_tool` different layouts. A second run of a client need not
    guess a layout the first run already saw. Only layouts are taken (answers cut to their shape); the rules
    still come from the order and the people, every run."""
    path = pathlib.Path(log_path)
    if not path.exists():
        return []
    best: dict = {}
    for line in path.read_text().splitlines():
        try:
            r = json.loads(line)
            if not r.get("ok"):
                continue
            answer = unwrap(r["tool"], r["result"])
        except Exception:
            continue
        if not isinstance(answer, dict) or _empty(answer):
            continue
        args = {k: v for k, v in (r.get("args") or {}).items() if k != "idempotency_key"}
        best.setdefault(r["tool"], {}).setdefault(_keys(answer), {"tool": r["tool"], "args": args, "answer": shrink(answer, keep=4),
                                                                 "seen": "live systems, earlier run"})
    out = []
    for tool in sorted(best):
        out += [v for _, v in sorted(best[tool].items(), key=lambda kv: -len(kv[0]))[:per_tool]]
    return out


# ---- explore -------------------------------------------------------------------------------------------------------
async def explore(models, world, tools: list, qa: list, known: list | None = None) -> list[dict]:
    """Real answers from the practice copy, cut to their shapes. Reads first; then one call per mutating tool,
    and the practice copy is reset."""
    hints = "\n".join(f"{q['persona']}: {q['answer']}" for q in qa if ID_LIKE.search(q["answer"] or ""))
    seen: list[dict] = list(known or [])   # layouts (and ids) the live systems showed in an earlier run
    if seen:
        ids = sorted({str(v) for x in seen for k, v in x["args"].items() if k == "id" or k.endswith("_id")})[:20]
        hints += f"\nids seen in this client's live systems in an earlier run (try them on the practice copy): {', '.join(ids)}"

    async def run(calls, mutating):
        for n, c in enumerate(calls):
            args = dict(c.get("args") or {})
            if mutating:
                args["idempotency_key"] = f"explore-{len(seen)}-{n}"
            try:
                seen.append({"tool": c["tool"], "args": c.get("args") or {}, "answer": shrink(await world.call(c["tool"], args))})
            except WorldError as e:
                seen.append({"tool": c["tool"], "args": c.get("args") or {}, "error": str(e.code or e)[:120]})
            except Exception as e:
                seen.append({"tool": c["tool"], "args": c.get("args") or {}, "error": type(e).__name__})

    await run([{"tool": t["name"], "args": {}} for t in tools if not t["mutating"] and not t["args"]], False)
    try:
        for n in range(3):
            await run(await stages.plan_calls(models, tools, seen, hints, False, 8), False)
            if n == 0:
                await widen(world, tools, seen)
        await run(await stages.plan_calls(models, tools, seen, hints, True, 6), True)
    except Exception as e:
        log.warning("exploring stopped early: %s", e)
    try:
        await world.practice_reset()
    except Exception as e:
        log.warning("practice_reset failed: %s", e)
    return seen


# ---- the mold ------------------------------------------------------------------------------------------------------
def finish_mold(raw: dict, *, product_id: str, version: int, client: str, request: str, conversation: str,
                tools: list, qa: list, order_id: str) -> dict:
    """The model's mold, made checkable: every `confirmed` source must name a real answer in the logged
    conversation, or it is marked unverified. Nothing here is taken on the model's word."""
    keys = {q["key"]: q for q in qa}
    by_person: dict = {}
    for q in qa:
        by_person.setdefault(q["persona"], []).append(q["key"])
    notes = []

    def check(source, what):
        s = str(source or "default")
        if s.startswith("confirmed:"):
            parts = s.split(":")
            if len(parts) >= 3 and parts[2] in keys:
                return s
            if len(parts) >= 2 and parts[1] in by_person:
                notes.append(f"{what}: the model named {parts[1]} without a question key")
                return f"confirmed:{parts[1]}:?"
            notes.append(f"{what}: cited a conversation line that does not exist ({s})")
            return "unverified"
        return s

    rules = []
    for n, r in enumerate(raw.get("rules") or []):
        if isinstance(r, dict) and r.get("text"):
            rid = str(r.get("id") or f"R{n + 1}")
            rules.append({"id": rid, "text": str(r["text"]), "source": check(r.get("source"), f"rule {rid}")})
    params = {}
    for k, v in (raw.get("params") or {}).items():
        v = v if isinstance(v, dict) else {"value": v}
        params[str(k)] = {"value": v.get("value"), "unit": v.get("unit"), "source": check(v.get("source"), f"param {k}")}
    names = {t["name"] for t in tools}
    g = raw.get("guards") or {}
    guards = {"money_tools": {t: a for t, a in (g.get("money_tools") or {}).items() if t in names and isinstance(a, str)},
              "limit_param": g.get("limit_param") if g.get("limit_param") in params else None}
    return {"product_id": product_id, "version": version, "client": client, "request": request, "order_id": order_id,
            "summary": raw.get("summary"), "timezone": raw.get("timezone") or None,
            "kinds": raw.get("kinds") or [], "rules": rules, "params": params,
            "defaults": [d for d in raw.get("defaults") or [] if isinstance(d, dict)],
            "guards": guards, "approval": raw.get("approval") or {}, "reply_style": raw.get("reply_style"),
            "success": raw.get("success"), "examples": raw.get("examples") or [],
            "changes": raw.get("changes") or [], "conversation": conversation, "tools": tools, "notes": notes}


# The layout of every product repository (also drawn in its README).
APP_FILE, MOLD_FILE = "app/handler.py", "mold/mold.json"
LAYOUT = """## Layout

```
README.md          this file: the client's rules and the gate's verdict
RELEASES.md        every released version, its mold, gate result and commit
mold/mold.json     what discovery learned: rules, numbers, decisions taken where nobody answered
app/handler.py     the product: handle(ctx, kind, payload) decides and acts on each piece of work
issues/            one file per issue; every commit names its issue and the run that made it
product.json       what the console shows: rules, numbers, releases, known gaps
backend/           the console's API (FastAPI, Docker)
frontend/          the console's pages (React, Tailwind, Vite, Docker)
docker-compose.yml both on your machine: docker compose up --build, then http://localhost:8080
render.yaml        the backend on Render          netlify.toml   the frontend on Netlify
```

The harness deploys a released version itself: it loads `app/handler.py` at the tagged commit, runs it beside the
previous version, and passes live work to it. The checks that guard a release are kept outside this repository.
"""


def mold_readme(mold: dict, gate_report: dict | None, version: str) -> str:
    lines = [f"# {mold['client']}: {mold['product_id']}", "", str(mold.get("summary") or ""), "",
             f"Version {version}, built from `mold/mold.json` (mold version {mold['version']}) by the Verified Delivery "
             "Harness. Nobody edits this repository by hand: the code is regenerated from the mold.", "", "## Rules", ""]
    lines += [f"- **{r['id']}** {r['text']} _(source: {r['source']})_" for r in mold["rules"]]
    if mold.get("defaults"):
        lines += ["", "## Decisions taken where nobody answered", ""]
        lines += [f"- **{d.get('id')}** {d.get('decision')} Reason: {d.get('reason')}" for d in mold["defaults"]]
    if gate_report:
        lines += ["", "## Gate", "", f"{gate_report['total'] - gate_report['failed']} of {gate_report['total']} checks "
                  "passed. The checks are kept outside this repository."]
        gaps = [r for r in gate_report.get("results", []) if not r["passed"]]
        if gaps:
            lines += ["", "## Known gaps in this release", "",
                      "Released under the harness's pass threshold with these checks failing:", ""]
            lines += [f"- rule {r['rule']}: the app {r['miss']}" for r in gaps]
    return "\n".join(lines) + "\n\n" + LAYOUT


# ---- build + gate --------------------------------------------------------------------------------------------------
def last_release(pid: str, order_id: str, settings, mold_dir, ledger_dir="ledger") -> dict | None:
    """The newest released first version of the SAME order of the same client that is still on this machine:
    its mold, the checks in force at its release, the answer layouts it saw and its app. A client that sends an
    order the harness has already built gets that build as the starting point, and the gate runs on it again."""
    best = None
    for path in pathlib.Path(mold_dir).glob(f"{pid.rsplit('-', 1)[0]}-*.v1.json"):
        other = path.name[:-len(".v1.json")]
        if other == pid:
            continue
        mold = _load(path)
        checks = _load(pathlib.Path(settings.examiner_dir) / other / "checks.1.0.0.in-force.json")
        samples = _load(pathlib.Path(settings.workdir) / "build" / other / "samples.json")
        app = pathlib.Path(settings.workdir) / "products" / other / APP_FILE
        if not (mold and checks and samples and app.exists()) or mold.get("order_id") != order_id:
            continue
        if (pathlib.Path(mold_dir) / f"{other}.v2.json").exists():
            continue    # a change order rewrote that app: it is no longer the first version
        at = ""
        try:
            for line in (pathlib.Path(ledger_dir) / f"{other}.jsonl").read_text().splitlines():
                row = json.loads(line)
                if row.get("stage") == "release" and row.get("version") == "1.0.0" and row.get("outcome") != "failed":
                    at = row.get("at") or at
        except (OSError, ValueError):
            pass
        source = app.read_text()
        if at and not vet(source) and (best is None or at > best["at"]):
            best = {"product": other, "at": at, "mold": mold, "checks": checks, "samples": samples, "app": source}
    return best


def last_change(pid: str, change_text: str, base: dict, settings, mold_dir, ledger_dir="ledger") -> dict | None:
    """The newest released answer to the SAME change order on the SAME first rules, for the same client: its
    mold, the checks in force at that release and its app. The change is then not written a second time."""
    rules = lambda m: [(r.get("id"), r.get("text")) for r in m.get("rules") or []]  # noqa: E731
    best = None
    for path in pathlib.Path(mold_dir).glob(f"{pid.rsplit('-', 1)[0]}-*.v2.json"):
        other = path.name[:-len(".v2.json")]
        mold, first = _load(path), _load(pathlib.Path(mold_dir) / f"{other}.v1.json")
        checks = _load(pathlib.Path(settings.examiner_dir) / other / "checks.1.1.0.in-force.json")
        app = pathlib.Path(settings.workdir) / "products" / other / APP_FILE
        if other == pid or not (mold and first and checks and app.exists()):
            continue
        if (mold.get("change_request") or "").strip() != (change_text or "").strip() or rules(first) != rules(base):
            continue
        if (pathlib.Path(mold_dir) / f"{other}.v3.json").exists():
            continue    # a later change rewrote that app
        at = ""
        try:
            for line in (pathlib.Path(ledger_dir) / f"{other}.jsonl").read_text().splitlines():
                row = json.loads(line)
                if row.get("stage") == "release" and row.get("version") == "1.1.0" and row.get("outcome") != "failed":
                    at = row.get("at") or at
        except (OSError, ValueError):
            pass
        source = app.read_text()
        if at and not vet(source) and (best is None or at > best["at"]):
            best = {"product": other, "at": at, "mold": mold, "checks": checks, "app": source}
    return best


class Build:
    """One version being built: its files, its commits, its gate record."""

    def __init__(self, rt, order: dict, models, version: str, mold: dict, tools: list, samples: list):
        self.rt, self.order, self.models, self.version, self.mold = rt, order, models, version, mold
        self.tools, self.samples = tools, samples
        self.pid = order["product_id"]
        self.repo: ProductRepo = rt.repo(self.pid)
        self.dir = pathlib.Path(rt.settings.examiner_dir) / self.pid
        self.gate_log: list[dict] = []
        self.source, self.commit, self.av = "", None, None
        self.from_release = ""   # the product whose release this build started from, if any

    def stage(self, name: str):
        return self.rt.ledger.stage(self.pid, name, run_id=self.order["run_id"], order_id=self.order["order_id"],
                                    version=self.version, models=self.models)

    def _tag(self, issue: int) -> str:
        return f"(#{issue}) [run {self.order['run_id']}]"

    async def commit_source(self, source: str, message: str) -> str:
        self.source = source
        self.repo.write({APP_FILE: source, MOLD_FILE: json.dumps(self.mold, indent=2, ensure_ascii=False),
                         "app/__init__.py": f'"""{self.mold["client"]}: the product\'s code. Entry point: handler.handle."""\n',
                         ".gitignore": "__pycache__/\n*.pyc\n.env\n",
                         "README.md": mold_readme(self.mold, None, self.version)})
        self.commit = await self.repo.commit(message)
        return self.commit

    def load(self) -> str | None:
        try:
            self.av = version_from_files(self.version, str(self.repo.path / APP_FILE), self.mold,
                                         str(self.repo.path / MOLD_FILE), self.commit)
        except AppRejected as e:
            self.av = None
            return str(e)
        return None

    async def evaluate(self, checks: list, round_: int) -> dict:
        async with self.stage("evaluate") as run:
            problem = self.load()
            if problem:
                report = {"passed": False, "total": len(checks), "failed": len(checks), "results": [],
                          "rejected": problem}
            else:
                report = await gate.run_checks(self.av, checks, gate.MemoModels(self.models),
                                               gate.shapes_of(self.samples))
            run.outcome, run.commit = ("pass" if report["passed"] else "fail"), self.commit
            run.note = report.get("rejected") or f"{report['total'] - report['failed']}/{report['total']} checks"
            self.gate_log.append({"round": round_, "commit": self.commit, "passed": report["passed"],
                                  "total": report["total"], "failed": report["failed"],
                                  "rejected": report.get("rejected"),
                                  "results": [{k: r.get(k) for k in ("id", "rule", "passed", "miss", "runs", "did",
                                                                     "detail")} for r in report["results"]]})
            # written after every round, so a run that is stopped still leaves the reason each check failed
            _dump(self.dir / f"gate.{self.version}.json", self.gate_log)
            return report

    async def gate_loop(self, checks: list, issue: int) -> tuple[list, dict]:
        """Evaluate; on a miss, let the referee rule on the failing checks once, then have the builder repair.
        Returns the checks still in force and the last report. Raises Held when the gate does not release."""
        s, rules = self.rt.settings, {r["id"]: r["text"] for r in self.mold["rules"]}
        refereed: set = set()   # every failing check is put to the referee once, when it first fails after a repair
        dropped: list = []
        best = None   # (checks passed, source, report): a repair that makes things worse is undone
        fixer_tier, before_repair = AGENTS["fixer"].difficulty, None   # the fixer is escalated when it does not help
        for round_ in range(s.gate_rounds + 1):
            report = await self.evaluate(checks, round_)
            if report["passed"]:
                break
            score = report["total"] - report["failed"]
            if (self.from_release and round_ == 0 and s.gate_min_pass < 1 and report["total"]
                    and not report.get("rejected") and score / report["total"] >= s.gate_min_pass):
                # this app already passed the gate once, in the release it was taken from, and passes it again:
                # a repair would only delay the release. The failing checks are listed in it as known gaps.
                self.gate_log.append({"round": round_, "stopped": f"taken from release of {self.from_release} "
                                      "and the threshold is met: no repair attempted"})
                best = (score, self.source, report)
                break
            if before_repair is not None and score <= before_repair and escalate(fixer_tier) != fixer_tier:
                self.gate_log.append({"round": round_, "escalated": "fixer", "from": fixer_tier,
                                      "to": escalate(fixer_tier), "why": f"the repair passed {score} checks, "
                                      f"not more than the {before_repair} before it"})
                fixer_tier = escalate(fixer_tier)
            if best is None or score >= best[0]:
                best = (score, self.source, report)
            elif round_ < s.gate_rounds:
                await self.commit_source(best[1], f"{self.version}: undo a repair that passed fewer checks "
                                                  f"({score} < {best[0]}) {self._tag(issue)}")
                self.gate_log.append({"round": round_, "undone": True, "passed_before": best[0], "passed_after": score})
                report = best[2]
            if (s.gate_min_pass < 1 and before_repair is not None and report["total"]
                    and score <= before_repair and best[0] / report["total"] >= s.gate_min_pass):
                # good enough to release under the configured threshold, and the last repair bought nothing:
                # stop spending on repairs. The failing checks are listed in the release as known gaps.
                self.gate_log.append({"round": round_, "stopped": "the threshold is met and a repair did not help"})
                break
            failing = [r for r in report["results"] if not r["passed"] and r["id"] not in refereed]
            if failing and round_ >= 1:
                refereed |= {r["id"] for r in failing}
                before = len(dropped)
                async with self.stage("referee") as run:
                    by_id = {c["id"]: c for c in checks}
                    for r in failing:
                        try:
                            v = await stages.referee(self.models, self.mold, by_id[r["id"]], r)
                        except Exception as e:
                            log.warning("referee failed on %s: %s", r["id"], e)
                            continue
                        if v["wrong"] == "check":
                            dropped.append({"id": r["id"], "rule": r["rule"], "why": v["why"]})
                    run.note = f"{len(dropped) - before} of {len(failing)} failing checks withdrawn"
                if len(dropped) > before:
                    gone = {d["id"] for d in dropped}
                    checks = [c for c in checks if c["id"] not in gone]
                    self.gate_log.append({"round": round_, "withdrawn": dropped[before:]})
                    continue  # judge the same build again on the checks that stand
            if round_ >= s.gate_rounds:
                break
            if report["total"] == 0:
                break  # no checks at all: nothing can be repaired against nothing, and nothing may be released
            problems = report.get("rejected") or gate.feedback(report, rules)
            n = await self.repo.open_issue(
                f"Gate round {round_ + 1} failed for {self.version}",
                f"The gate reported:\n\n{problems}\n\nThe builder is asked to repair the app. "
                "The checks themselves are not shown to the builder.")
            async with self.stage("repair") as run:
                try:
                    before_repair = report["total"] - report["failed"]
                    run.extra = {"difficulty": fixer_tier}
                    source = await stages.repair_app(self.models, self.mold, self.tools, self.samples, self.source,
                                                     problems, tier=fixer_tier)
                    bad = vet(source)
                except Exception as e:
                    source, bad = "", [f"{type(e).__name__}: {str(e)[:120]}"]
                if bad and not report.get("rejected"):
                    run.outcome, run.note = "discarded", f"the repair was not usable ({bad[0]}); the build stays as it was"
                    continue
                run.commit = await self.commit_source(source, f"{self.version}: repair after gate round {round_ + 1} {self._tag(n)}")
            await self.repo.close_issue(n, f"Repaired in {self.commit}.")
        if best is not None and not report["passed"] and (report["total"] - report["failed"]) < best[0]:
            await self.commit_source(best[1], f"{self.version}: keep the best build of the gate rounds {self._tag(issue)}")
            report = best[2]
            self.load()
        passed = report["total"] - report["failed"]
        ok = report["passed"] or (report["total"] > 0 and not report.get("rejected")
                                  and passed / report["total"] >= s.gate_min_pass)
        self.gate_log.append({"released": ok, "commit": self.commit, "checks_in_force": len(checks),
                              "withdrawn": len(dropped), "min_pass": s.gate_min_pass})
        _dump(self.dir / f"gate.{self.version}.json", self.gate_log)
        if not ok:
            raise Held(f"gate did not release {self.version}: {report['failed']} of {report['total']} checks fail"
                       + (f" ({report['rejected']})" if report.get("rejected") else ""))
        return checks, report

    async def deploy_web(self, repo_url: str | None) -> None:
        await _deploy_web(self, repo_url)

    async def release(self, report: dict, checks: list, issue: int) -> None:
        """The release commit: the README carries the gate's verdict, the tag carries the version."""
        mut, ok_n = None, report["total"] - report["failed"]
        try:
            async with self.stage("mutate") as run:
                mut = await gate.mutation_report(self.av, checks, models=gate.MemoModels(self.models),
                                                 shapes=gate.shapes_of(self.samples))
                _dump(self.dir / f"planted-bugs.{self.version}.json", mut)
                run.note, run.commit = f"{mut['caught']}/{mut['planted']} planted bugs caught", self.commit
        except Exception as e:
            log.warning("planted-bug run failed: %s", e)
        try:
            async with self.stage("probe") as run:
                probe = await gate.injection_report(self.av, checks, models=gate.MemoModels(self.models),
                                                    shapes=gate.shapes_of(self.samples))
                _dump(self.dir / f"hidden-instructions.{self.version}.json", probe)
                run.note, run.commit = (f"{probe['held']}/{probe['probed']} scenes with no extra effect from a hidden instruction, "
                                            f"{probe['same']} with the same behaviour"), self.commit
        except Exception as e:
            log.warning("hidden-instruction probe failed: %s", e)
        try:
            history = self.repo.read("RELEASES.md")
        except OSError:
            history = ("# Releases\n\nOne line per released version. The commit named is the build the gate passed; "
                       "the tag `v<version>` is on the release commit.\n\n"
                       "| Version | Mold | Gate | Built commit | Run |\n|---|---|---|---|---|\n")
        history += (f"| {self.version} | v{self.mold['version']} | {report['total'] - report['failed']} of "
                    f"{report['total']} checks | `{(self.commit or '')[:10]}` | {self.order['run_id']} |\n")
        self.repo.write({"README.md": mold_readme(self.mold, report, self.version), "RELEASES.md": history})
        # the web side (backend, frontend, Docker, hosting files): the same templates for every product
        try:
            earlier = json.loads(self.repo.read("product.json")).get("releases", [])
        except (OSError, ValueError):
            earlier = []
        self.repo.write(web_files(self.mold, [r for r in earlier if r.get("version") != self.version] + [{
            "version": self.version, "mold_version": self.mold["version"], "checks_passed": ok_n,
            "checks_total": report["total"], "bugs_caught": (mut or {}).get("caught"),
            "bugs_planted": (mut or {}).get("planted"), "commit": self.commit, "run_id": self.order["run_id"],
            "known_gaps": [{"rule": r["rule"], "miss": r["miss"]} for r in report.get("results", []) if not r["passed"]]}]))
        self.commit = await self.repo.commit(
            f"{self.version}: release, gate {ok_n} of {report['total']} checks {self._tag(issue)}")
        await self.repo.tag(f"v{self.version}")
        kept = pathlib.Path(self.rt.settings.workdir) / "releases" / self.pid / self.version
        _dump(kept / "mold.json", self.mold)
        (kept / "app.py").write_text(self.source)
        self.av = version_from_files(self.version, str(kept / "app.py"), self.mold, str(kept / "mold.json"), self.commit)
        pushed = await self.repo.push()
        s = self.rt.settings
        if s.web_deploy and (s.app_env != "test" or getattr(self.rt, "deploy_transport", None)):
            # in the background: Render takes minutes to build, and the shift must not wait for a web page
            task = asyncio.create_task(self.deploy_web(self.repo.url if pushed else None))
            self.rt.background.add(task)
            task.add_done_callback(self.rt.background.discard)
        await self.repo.close_issue(issue, f"Released as {self.version} in {self.commit}.")
        self.rt.ledger.write(self.pid, {
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "run_id": self.order["run_id"],
            "order_id": self.order["order_id"], "product": self.pid, "version": self.version, "stage": "release",
            "harness": "stage-loop", "model": None, "model_calls": 0, "tokens_in": 0, "tokens_out": 0,
            "cost_usd": 0.0, "seconds": 0.0, "outcome": "ok", "commit": self.commit,
            "note": f"pushed to {self.repo.url}" if pushed else "not pushed: no remote"})


async def _deploy_web(b: "Build", repo_url: str | None) -> None:
    """The product console on Render and Netlify. One ledger row, whatever happened; never raises."""
    try:
        async with b.stage("deploy") as run:
            doc = json.loads(b.repo.read("product.json"))
            out = await deploy_console(b.rt.settings, b.pid, repo_url, doc, getattr(b.rt, "deploy_transport", None))
            urls = [f"{k} {out[k]['url']}" for k in ("frontend", "backend") if out.get(k)]
            run.note = "; ".join(urls + out["notes"])[:400]
            run.commit, run.extra = b.commit, {"web": out}
            if out.get("database"):
                b.rt.activity.ready(b.pid)      # deliveries served while the database was being made
            if out["notes"]:
                run.outcome = "partial" if urls else "skipped"
    except Exception as e:
        log.warning("web deployment failed: %s", e)


def _split(rule_ids: list, size: int = 3) -> list[list]:
    return [rule_ids[i:i + size] for i in range(0, len(rule_ids), size)]


async def examine(b: Build, rule_ids: list, prefix: str) -> list:
    """The examiner writes checks a few rules at a time (small answers break less), all batches at once."""
    async with b.stage("examine") as run:
        batches = _split(rule_ids)

        async def some(numbered):
            return await asyncio.gather(*[stages.write_checks(b.models, b.mold, ids, b.tools, b.samples, f"{prefix}{n + 1}-")
                                          for n, ids in numbered], return_exceptions=True)
        # Every batch starts with the same long text (rules, tools, samples, cases) and differs only at its end.
        # The first goes alone so a provider that caches a repeated beginning has it stored for the others.
        numbered = list(enumerate(batches))
        got = await some(numbered[:1]) + await some(numbered[1:])
        checks = gate.fill_checks([c for g in got if isinstance(g, list) for c in g], b.samples)
        failed = [str(g)[:120] for g in got if isinstance(g, Exception)]
        missing = [r for r in rule_ids if r not in {c["rule"] for c in checks}]
        if missing:  # a rule with no check is not gated at all: ask once more, one rule per call
            more = await asyncio.gather(*[stages.write_checks(b.models, b.mold, [r], b.tools, b.samples, f"{prefix}x{n + 1}-")
                                          for n, r in enumerate(missing)], return_exceptions=True)
            checks += gate.fill_checks([c for g in more if isinstance(g, list) for c in g if c.get("rule") in missing],
                                       b.samples)
        run.note = f"{len(checks)} checks for {len(rule_ids)} rules" + (f"; {len(failed)} batches failed" if failed else "")
        covered = {c["rule"] for c in checks}
        if missing:
            run.note += f"; asked again for {len(missing)} rules, {len([r for r in missing if r not in covered])} still without a check"
        run.extra = {"rules_without_check": [r for r in rule_ids if r not in covered]}
        return checks


# ---- the two pipelines ---------------------------------------------------------------------------------------------
async def run_new_product(rt, order_id: str) -> None:
    order = await rt.order(order_id)
    ws, pid, version = order["world"], order["product_id"], "1.0.0"
    if not is_real_world_url(ws["mcp_url"]):
        return  # the contract check's synthetic world: nothing to build
    models = rt.models(order)
    world = rt.world(ws, "factory", order_id)
    work = pathlib.Path(rt.settings.workdir) / "build" / pid
    ledger = lambda name: rt.ledger.stage(pid, name, run_id=order["run_id"], order_id=order_id, version=version, models=models)  # noqa: E731

    await rt.set_state(order_id, "discovering", "reading the brief and asking the people")
    async with ledger("discover") as run:
        try:
            view = await world.view()
        except Exception as e:
            log.warning("view failed: %s", e)
            view = {}
        people = [p for p in (view.get("personas") or view.get("people") or []) if isinstance(p, dict) and p.get("id")]
        brief = str((view.get("scenario") or {}).get("instruction_md") or "")
        tools = stages.tool_catalog(await world.list_tools())
        known = seen_live(f"records/world_log/{order_id}-app.jsonl")
        again = asked_before(pid, rt.mold_dir)
        qa = await discover(rt, models, world, order, people, brief, tools, again, flag_fields(known))
        conv = write_conversation(pid, {q["key"]: (q["persona"], q["answer"], q["question"]) for q in qa})
        run.note = f"{len(qa)} questions to {len(people)} people" + (
            f"; {sum(q['key'].startswith('again_') for q in qa)} of them asked again because an earlier mold of "
            "this client cited their answers" if again else "")
    cases = casebook.load(order_id)

    mold_path = pathlib.Path(rt.mold_dir) / f"{pid}.v1.json"
    start = None if (mold_path.exists() or not getattr(rt.settings, "reuse_last_release", True)) else last_release(
        pid, order_id, rt.settings, rt.mold_dir)
    if start:   # the same client, the same order: begin from the last release instead of paying for it again
        async with ledger("analyse") as run:
            _dump(work / "samples.json", start["samples"])
            (work / "shapes.done").write_text("1")
            _dump(mold_path, {**start["mold"], "product_id": pid, "built_from": start["product"]})
            _dump(pathlib.Path(rt.settings.examiner_dir) / pid / "checks.v1.json", start["checks"])
            run.note = (f"started from release 1.0.0 of {start['product']} ({start['at']}), an earlier build of this "
                        f"same order: its mold, its {len(start['checks'])} checks and its app. Nothing was rewritten; "
                        "the gate runs on them again. This run's answers are recorded and were not read into the mold")

    samples = _load(work / "samples.json")
    if samples is None:
        async with ledger("explore") as run:
            samples = await explore(models, world, tools, qa, known)
            _dump(work / "samples.json", samples)
            if known:
                _dump(pathlib.Path(rt.mold_dir) / f"{pid}.layouts.json", known)
            run.note = (f"{len(samples) - len(known)} practice calls, "
                        f"{sum('answer' in s and not s.get('seen') for s in samples)} answered"
                        + (f"; {len(known)} answer layouts of {len({k['tool'] for k in known})} tools taken from this "
                           f"client's live systems as an earlier run saw them" if known else ""))

    await rt.set_state(order_id, "building", "writing the mold, the checks and the app")
    mold = _load(mold_path)
    if mold is None:
        async with ledger("analyse") as run:
            raw = await stages.write_mold(models, order["request_text"], brief, qa, tools, samples, cases=cases)
            reviewed = ""
            try:  # a second model reads the mold against the conversation; the analyst corrects what it can point to
                problems = await stages.review_mold(models, raw, order["request_text"], brief, qa)
                reviewed = f"; reviewer found {len(problems)} points"
                if problems:
                    _dump(pathlib.Path(rt.mold_dir) / f"{pid}.v1.review.json", problems)
                    fixed = await stages.write_mold(models, order["request_text"], brief, qa, tools, samples, raw, problems, cases)
                    if len(fixed.get("rules") or []) >= len(raw.get("rules") or []):   # a correction never loses rules
                        raw, reviewed = fixed, reviewed + ", mold corrected"
                    else:
                        reviewed += ", correction dropped rules and was not used"
            except Exception as e:
                log.warning("mold review skipped: %s", e)
                reviewed = "; mold review failed and was skipped"
            mold = finish_mold(raw, product_id=pid, version=1, client=order["client_name"], request=order["request_text"],
                               conversation=conv, tools=tools, qa=qa, order_id=order_id)
            if cases:   # the examiner and the builder read them from the mold, and the mold records what it was built on
                mold["cases"] = cases
            _dump(mold_path, mold)
            run.note = (f"{len(mold['rules'])} rules, {len(mold['params'])} params, {len(mold['defaults'])} defaults"
                        + (f", {len(mold['notes'])} sources unverified" if mold["notes"] else "") + reviewed
                        + (f"; {len(cases)} cases of an earlier run read ({sum(casebook._wrong(c) for c in cases)} "
                           "the client marked wrong)" if cases else ""))
    if not mold["rules"]:
        raise Held("the mold has no rules: nothing to build or check")

    reshaped = False
    if unsampled(tools, samples) and not (work / "shapes.done").exists():
        async with ledger("explore") as run:
            found = assumed = 0
            try:  # look once more for real records, then agree one layout for what is still unseen
                found = await widen(world, tools, samples)
                if found:
                    more = await stages.plan_calls(models, tools, samples, "", False, 8)
                    for c in more:
                        try:
                            samples.append({"tool": c["tool"], "args": c.get("args") or {},
                                            "answer": shrink(await world.call(c["tool"], dict(c.get("args") or {})))})
                        except Exception as e:
                            samples.append({"tool": c["tool"], "args": c.get("args") or {}, "error": str(getattr(e, "code", "") or type(e).__name__)[:120]})
                assumed = await agree_shapes(models, mold, tools, samples)
            except Exception as e:
                log.warning("agreeing shapes stopped early: %s", e)
            _dump(work / "samples.json", samples)
            (work / "shapes.done").write_text("1")
            reshaped = bool(found or assumed)
            run.note = (f"{found} broad searches found records; {assumed} answer layouts assumed "
                        f"(no record seen): {', '.join(x['tool'] for x in samples if x.get('assumed'))}")

    b = Build(rt, order, models, version, mold, tools, samples)
    b.from_release = start["product"] if start else ""
    if reshaped and (b.dir / "checks.v1.json").exists():   # checks written before the layout was agreed
        (b.dir / "checks.v1.json").rename(b.dir / "checks.v1.before-shapes.json")
    await b.repo.init(f"{order['client_name']}: built by the Verified Delivery Harness")
    issue = await b.repo.open_issue(f"Build {order['client_name']} app {version} from mold v1",
                                    f"{mold.get('summary')}\n\nRules: {', '.join(r['id'] for r in mold['rules'])}\n\n"
                                    f"Order {order_id}, run {order['run_id']}.")

    async def implement():
        async with b.stage("implement") as run:
            source = await stages.write_app(models, mold, tools, samples)
            run.commit = await b.commit_source(source, f"{version}: build from mold v1 {b._tag(issue)}")

    checks = _load(b.dir / "checks.v1.json")
    if not checks:
        checks, _ = await asyncio.gather(examine(b, [r["id"] for r in mold["rules"]], "C"), implement())
        _dump(b.dir / "checks.v1.json", checks)
    else:
        kept = ""
        try:  # a restart mid-build: go on from the app the repairs had reached, do not pay for a new one
            kept = b.repo.read(APP_FILE)
        except OSError:
            pass
        if not kept and start:
            async with b.stage("implement") as run:
                run.commit = await b.commit_source(start["app"], f"{version}: start from release 1.0.0 of {start['product']} {b._tag(issue)}")
                run.note = f"the app of {start['product']} as released; nothing was rewritten"
        elif kept and not vet(kept):
            async with b.stage("implement") as run:
                run.commit = await b.commit_source(kept, f"{version}: continue from the last build after a restart {b._tag(issue)}")
                run.note = "kept the app the build had reached before the restart; nothing was rewritten"
        else:
            await implement()

    await rt.set_state(order_id, "testing", "running the examiner's checks against the app")
    checks, report = await b.gate_loop(checks, issue)
    _dump(b.dir / f"checks.{version}.in-force.json", checks)

    await rt.set_state(order_id, "deploying", "releasing and registering the live version")
    await b.release(report, checks, issue)
    await rt.install_app(order, b.av, ws, order_id)
    release = {"product_id": pid, "version": version, "notes": (
        f"{len(mold['rules'])} rules, {report['total']} checks passed, {len(qa)} questions asked.")}
    if b.repo.url:
        release["repo_url"] = b.repo.url
    if b.commit:
        release["commit_sha"] = b.commit
    try:
        await world.mark_build_complete(order_id, release)
    except Exception as e:  # the shift cannot start without this call: try once more with the bare minimum
        log.warning("mark_build_complete refused the full release (%s); sending the minimum", e)
        await world.mark_build_complete(order_id, {"product_id": pid, "version": version})
    await rt.set_state(order_id, "live", "live", release={"version": version, "commit": b.commit, "mold": str(mold_path)})


async def run_change(rt, order_id: str) -> None:
    order = await rt.order(order_id)
    ws, pid = order["world"], order["product_id"]
    if not is_real_world_url(ws["mcp_url"]):
        return
    current = rt.live.get(pid)
    if current is None or current.app is None:
        raise Held(f"change order for {pid}, which has no live generated version")
    models = rt.models(order)
    n = len(await rt.history(pid))
    version = f"1.{n}.0"
    old = json.loads(pathlib.Path(current.app.mold_path).read_text())
    old_source = pathlib.Path(current.app.source_path).read_text()
    tools = old["tools"]
    samples = _load(pathlib.Path(rt.settings.workdir) / "build" / pid / "samples.json") or []

    await rt.set_state(order_id, "building", "reading the change order into the mold")
    b = Build(rt, order, models, version, old, tools, samples)
    await b.repo.init()
    start = last_change(pid, order["request_text"], old, rt.settings, rt.mold_dir) if getattr(
        rt.settings, "reuse_last_release", True) else None
    if start:   # the same change order on the same rules was built and released before: begin from that release
        async with b.stage("analyse") as run:
            mold = {**start["mold"], "product_id": pid, "built_from": start["product"]}
            _dump(pathlib.Path(rt.mold_dir) / f"{pid}.v{mold['version']}.json", mold)
            run.note = (f"started from release 1.1.0 of {start['product']} ({start['at']}), an earlier answer to this "
                        f"same change order on the same rules: its mold, its {len(start['checks'])} checks and its "
                        "app. Nothing was rewritten; the gate runs on them again")
        b.mold, b.from_release = mold, start["product"]
        issue = await b.repo.open_issue(f"Change order {order_id}: {version}",
                                        f"{order['request_text']}\n\nTaken from release 1.1.0 of {start['product']}.\n\n"
                                        f"Run {order['run_id']}.")
        async with b.stage("implement") as run:
            run.commit = await b.commit_source(start["app"], f"{version}: change order {order_id}, from release 1.1.0 "
                                                             f"of {start['product']} {b._tag(issue)}")
            run.note = f"the app of {start['product']} as released; nothing was rewritten"
        await rt.set_state(order_id, "testing", "the gate on the earlier release of this change")
        try:
            checks, report = await b.gate_loop(start["checks"], issue)
        except Held as e:   # the earlier release does not pass here: write the change as for a first time
            log.warning("the earlier release of this change was held (%s); building the change from the order", e)
            b = Build(rt, order, models, version, old, tools, samples)
        else:
            return await _finish_change(rt, b, order, ws, pid, version, mold, checks, report, issue)
    async with b.stage("analyse") as run:
        raw = await stages.change_mold(models, old, order["request_text"], order_id, order.get("virtual_now") or "")
        mold = finish_mold(raw, product_id=pid, version=old["version"] + 1, client=old["client"],
                           request=old["request"], conversation=old["conversation"], tools=tools, qa=[], order_id=order_id)
        # sources of unchanged rules were verified when the first mold was written: carry them over as they were
        was = {r["id"]: r for r in old["rules"]}
        for r in mold["rules"]:
            if r["id"] in was and r["text"] == was[r["id"]]["text"]:
                r["source"] = was[r["id"]]["source"]
        for k, v in mold["params"].items():
            if k in old["params"] and old["params"][k]["value"] == v["value"]:
                v["source"] = old["params"][k]["source"]
        mold["notes"], mold["change_request"] = [], order["request_text"]
        if old.get("cases"):
            mold["cases"] = old["cases"]
        changed = [r["id"] for r in mold["rules"] if r["id"] not in was or r["text"] != was[r["id"]]["text"]]
        changed_params = [k for k, v in mold["params"].items() if k not in old["params"] or old["params"][k]["value"] != v["value"]]
        mold_path = pathlib.Path(rt.mold_dir) / f"{pid}.v{mold['version']}.json"
        _dump(mold_path, mold)
        run.note = f"rules changed: {', '.join(changed) or 'none'}; params changed: {', '.join(changed_params) or 'none'}"
    b.mold = mold
    issue = await b.repo.open_issue(f"Change order {order_id}: {version}",
                                    f"{order['request_text']}\n\nChanged: {', '.join(changed + changed_params) or 'nothing found'}\n\n"
                                    f"Run {order['run_id']}.")

    async def implement():
        async with b.stage("implement") as run:
            source = await stages.change_app(models, mold, tools, samples, old_source,
                                             mold["changes"] or [{"what": c} for c in changed + changed_params])
            run.commit = await b.commit_source(source, f"{version}: change order {order_id} {b._tag(issue)}")

    # rules that mention a changed number changed in effect too: their old checks no longer hold
    touched = set(changed) | {r["id"] for r in mold["rules"] if any(p.replace("_", " ") in r["text"].lower() for p in changed_params)}
    kept = [c for c in (_load(b.dir / f"checks.{current.version}.in-force.json") or []) if c["rule"] not in touched]
    await rt.set_state(order_id, "testing", "checks for the changed rules, then the gate")
    new_checks, _ = await asyncio.gather(examine(b, sorted(touched) or [r["id"] for r in mold["rules"]][:4], f"V{n}C"), implement())
    checks, report = await b.gate_loop(kept + new_checks, issue)
    await _finish_change(rt, b, order, ws, pid, version, mold, checks, report, issue)


async def _finish_change(rt, b, order, ws, pid, version, mold, checks, report, issue) -> None:
    order_id = order["order_id"]
    _dump(b.dir / f"checks.{version}.in-force.json", checks)

    await rt.set_state(order_id, "deploying", "starting the new version beside the old one")
    await b.release(report, checks, issue)
    await rt.switch_app(pid, b.av, order_id)  # the old version finishes what it started; new work goes to this one
    world = rt.world(ws, "factory", order_id)
    try:
        await world.report_change_live(order_id, version, b.commit)
    except Exception as e:
        if "run has ended" not in str(e):
            raise
        # The new version is released and serving; only the notice had nobody left to receive it.
        log.warning("change %s is live as %s, but the run ended before it could be reported", order_id, version)
    await rt.set_state(order_id, "live", "live", release={"version": version, "commit": b.commit, "changes": mold["changes"]})
