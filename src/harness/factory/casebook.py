"""The casebook: what a client's live desk sent in an earlier run of the same order, what the app did about it,
and how the client graded it. It is built from the harness's own records (the delivery log and the log of the
app's calls) plus the grading the client hands back after a run, and it knows nothing about any one client.

The next build of the same order reads it as evidence: real requests to cover, and outcomes the client marked
wrong. The rules still come from the order and the people; a case never becomes a rule by itself.

    uv run python -m harness.ops.casebook <product id> [--debrief debrief.txt]
"""
import json
import pathlib
import re
from datetime import datetime

from harness.world.client import unwrap

DIR = "records/casebook"
LATE = ("no answer", "endpoint timeout", "inconsistent")   # the reply was late or cut off: says nothing about a rule


def verdicts(text: str) -> dict:
    """{case id: ["axis: why", ...]} from a debrief's tables (axis, case, delivery, why; tab separated)."""
    out: dict = {}
    for line in str(text or "").splitlines():
        parts = [p.strip() for p in line.split("\t")]
        if len(parts) == 4 and re.fullmatch(r"[a-z_]+", parts[0]) and parts[1] and parts[3] and parts[1] != "Case":
            why = f"{parts[0]}: {parts[3]}"
            if why not in out.setdefault(parts[1], []):
                out[parts[1]].append(why)
    return out


def _cut(o, depth: int = 0):
    if isinstance(o, dict):
        return {k: _cut(v, depth + 1) for k, v in list(o.items())[:20] if k != "idempotency_key"} if depth < 5 else "..."
    if isinstance(o, list):
        return [_cut(v, depth + 1) for v in o[:6]]
    return o[:240] if isinstance(o, str) else o


def _strings(o):
    if isinstance(o, dict):
        for v in o.values():
            yield from _strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from _strings(v)
    elif isinstance(o, str) and 1 < len(o) <= 40:
        yield o


def _log(path, since: float) -> list:
    rows = []
    p = pathlib.Path(path)
    if not p.exists():
        return rows
    for line in p.read_text().splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and r.get("tool") and float(r.get("t") or 0) >= since:
            rows.append(r)
    return rows


def _answer(r: dict):
    """(answer, None) or (None, error code) of one logged call."""
    if not r.get("ok"):
        return None, str(r.get("error") or "failed")[:80]
    try:
        answer = unwrap(r["tool"], r["result"])
    except Exception as e:
        return None, str(getattr(e, "code", "") or e)[:80]
    if isinstance(answer, dict) and answer.get("error") and len(answer) == 1:   # a refusal sent as an answer
        return None, f"{r['tool']}: {answer['error']}"[:80]
    return answer, None


def build(deliveries_path, log_path, graded: dict | None = None) -> list[dict]:
    """One case per subject the desk delivered: the request as the systems showed it, the records it led to, what
    the app changed (and what the systems refused), how it ended, and the client's verdict when there is one."""
    graded = graded or {}
    last: dict = {}
    first_at = None
    for line in pathlib.Path(deliveries_path).read_text().splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        sid = d.get("ticket_id") or d.get("request_id")
        if sid:
            first_at = first_at or d.get("at")
            last[str(sid)] = d
    since = datetime.fromisoformat(first_at).timestamp() - 120 if first_at else 0.0
    rows = _log(log_path, since)
    used = {v for r in rows for k, v in (r.get("args") or {}).items() if isinstance(v, str) and k != "idempotency_key"}
    families = {m.group(0) for c, why in graded.items() if any(w.startswith("outcome") for w in why)
                for m in [re.match(r"[A-Za-z]+", c)] if m}
    cases = []
    for sid, d in last.items():
        def about(r, ids):
            return any(v in ids for k, v in (r.get("args") or {}).items() if k != "idempotency_key")

        request, linked = {}, set()
        for r in rows:
            if "idempotency_key" in (r.get("args") or {}) or not about(r, {sid}):
                continue
            answer, _ = _answer(r)
            if answer is not None:
                request[r["tool"]] = _cut(answer)
                linked |= {s for s in _strings(answer) if s in used and s != sid}
        records, did = {}, {}
        for r in rows:
            args = {k: v for k, v in (r.get("args") or {}).items() if k != "idempotency_key"}
            if "idempotency_key" in (r.get("args") or {}):
                if about(r, {sid} | linked):
                    answer, error = _answer(r)
                    e = did.setdefault(json.dumps([r["tool"], args], sort_keys=True, default=str),
                                       {"tool": r["tool"], "args": _cut(args), "done": 0, "refused": None})
                    if error is None:
                        e["done"] += 1
                    elif not e["done"]:
                        e["refused"] = error
            elif about(r, linked) and not about(r, {sid}):
                answer, _ = _answer(r)
                if answer is not None:
                    records[f"{r['tool']} {json.dumps(args, default=str)}"] = _cut(answer)
        acts = [{"tool": e["tool"], "args": e["args"],
                 **({"done": e["done"], "note": "carried out more than once"} if e["done"] > 1 else
                    {"done": 1} if e["done"] else {"refused": e["refused"] or "failed"})} for e in did.values()]
        m = re.match(r"[A-Za-z]+", sid)
        verdict = graded.get(sid) or (["graded, not marked wrong"] if m and m.group(0) in families else [])
        cases.append({"case": sid, "kind": d.get("kind"), "request": request, "records": records,
                      "earlier_app_did": acts, "ended": f"{d.get('status')}: {d.get('summary')}", "client_verdict": verdict})
    return cases


def _wrong(c: dict) -> bool:
    """Marked wrong for what was done under the first rules. A case graded against a change order that arrived
    mid-run says nothing about them, and neither does a late reply."""
    if any(w.startswith("change:") for w in c["client_verdict"]):
        return False
    return any(not w.endswith(LATE) and "not marked wrong" not in w for w in c["client_verdict"])


def pick(cases: list, limit: int = 26) -> list[dict]:
    """The cases worth a model's attention: every one the client marked wrong for what was done, then one of each
    different request (ids and numbers aside): first those graded and not marked wrong, then the rest. Cases the
    app never read are left out."""
    def sig(c):
        return re.sub(r"\d+", "N", json.dumps([c["kind"], c["request"]], sort_keys=True, default=str))

    def rank(c):
        return 0 if _wrong(c) else 1 if any("not marked wrong" in w for w in c["client_verdict"]) else 2

    out, seen = [], set()
    for c in sorted((c for c in cases if c["request"]), key=rank):
        s = sig(c)
        if _wrong(c) or s not in seen:
            out.append(c)
        seen.add(s)
    return out[:limit]


def save(order_id: str, product_id: str, cases: list, directory: str = DIR) -> pathlib.Path:
    d = pathlib.Path(directory)
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{order_id}.json"
    path.write_text(json.dumps({"order_id": order_id, "from_product": product_id, "cases": cases}, indent=1, default=str))
    return path


def load(order_id: str, directory: str = DIR) -> list[dict]:
    """The picked cases of an earlier run of this order, or [] when there was none."""
    path = pathlib.Path(directory) / f"{order_id}.json"
    try:
        return pick(json.loads(path.read_text()).get("cases") or [])
    except (OSError, ValueError):
        return []
