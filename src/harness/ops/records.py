"""Writes RELEASES.md and RESULTS.md from the record files, so every figure in them has a file behind it.

    uv run python -m harness.ops.records            # rewrite both files
    uv run python -m harness.ops.records --check    # exit 1 if a file on disk differs from what the records give

Sources, and nothing else: ledger/<product>.jsonl (one row per stage run), deliveries/<product>.jsonl (one row per
delivery served), the product repositories under workdir/ (to confirm a commit exists), and two hand-written
notes, docs/releases_notes.md and docs/routing.md, which are appended as they are. No model is called."""
import json
import pathlib
import statistics
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timedelta

ROOT = pathlib.Path(".")
REPO_DIRS = ("workdir/products", "workdir/local-trial/workdir/products")


def rows(folder: str) -> dict[str, list[dict]]:
    out = {}
    for f in sorted((ROOT / folder).glob("*.jsonl")):
        out[f.stem] = [json.loads(line) for line in f.read_text().splitlines() if line.strip()]
    return out


def in_repo(product: str, commit: str | None) -> str:
    """Whether the product's repository on this machine holds the commit."""
    if not commit:
        return "no commit"
    for d in REPO_DIRS:
        repo = ROOT / d / product
        if (repo / ".git").exists():
            r = subprocess.run(["git", "-c", "safe.directory=*", "-C", str(repo), "cat-file", "-e", commit + "^{commit}"],
                               capture_output=True)
            return "yes" if r.returncode == 0 else "NO"
    return "repository not on this machine"


def table(head: list[str], body: list[list]) -> str:
    line = lambda cells: "| " + " | ".join(str(c) for c in cells) + " |"   # noqa: E731
    return "\n".join([line(head), line(["---"] * len(head)), *map(line, body)])


def n(x) -> str:
    return f"{x:,}"


def orders_of(ledger_rows: list[dict]) -> list[tuple[tuple, list[dict]]]:
    """The ledger's rows grouped by (run, order), in the order they happened."""
    groups: dict[tuple, list] = defaultdict(list)
    for r in ledger_rows:
        groups[(r["run_id"], r["order_id"])].append(r)
    return sorted(groups.items(), key=lambda kv: kv[1][0]["at"])


def last(rs: list[dict], stage: str) -> dict:
    return next((r for r in reversed(rs) if r["stage"] == stage), {})


def started(rs: list[dict]) -> datetime:
    """When the order's first stage began: its row is written when the stage ends."""
    first = rs[0]
    return datetime.fromisoformat(first["at"]) - timedelta(seconds=first["seconds"])


def releases_md(ledger: dict, deliveries: dict) -> str:
    out = ["# Releases", "",
           "Every release of every product, from the `release` rows of `ledger/<product>.jsonl`. "
           "Written by `python -m harness.ops.records`; do not edit by hand.", "",
           "- **Commit**: the release commit in the product's repository. \"In repository\" is checked against the "
           "repository on the machine that wrote this file.",
           "- **Run**: the Sim Hours run id that came with the order. `local-trial-1` is a run against a local copy "
           "of the Halden Trail world, not a Sim Hours run.",
           "- **Gate**: checks passed of checks in force at release, and planted bugs caught, from the last "
           "`evaluate` and `mutate` rows before the release.", ""]
    for product, lr in ledger.items():
        body = []
        for (run, order), rs in orders_of(lr):
            rel = last(rs, "release")
            if not rel:
                continue
            body.append([rel["version"], f"`{rel['commit']}`" if rel.get("commit") else "none", rel["at"], f"`{run}`", order,
                         (last(rs, "evaluate").get("note") or "not recorded").replace("/", " of "),
                         (last(rs, "mutate").get("note") or "not recorded").replace("/", " of "),
                         rel.get("note") or "", in_repo(product, rel.get("commit"))])
        out += [f"## {product}", "",
                table(["Version", "Commit", "Released (UTC)", "Run", "Order", "Gate", "Planted bugs", "Push", "In repository"],
                      body) if body else "No release: no order for this product reached the release stage.", ""]
    legacy = [p for p in deliveries if p not in ledger]
    if legacy:
        body = []
        for p in legacy:
            ds = deliveries[p]
            body.append([p, ", ".join(sorted({str(d.get("served_by_version")) for d in ds})), len(ds), ds[0]["at"], ds[-1]["at"]])
        out += ["## Products with deliveries and no ledger", "",
                "These were served before the stage loop and its ledger existed (see the notes below). They have no "
                "product repository and no release commit.", "",
                table(["Product", "Versions served", "Deliveries", "First delivery (UTC)", "Last delivery (UTC)"], body), ""]
    notes = ROOT / "docs/releases_notes.md"
    if notes.exists():
        out += [notes.read_text().strip(), ""]
    return "\n".join(out)


def results_md(ledger: dict, deliveries: dict) -> str:
    out = ["# Results", "",
           "Cost and time per stage, per accepted change and per delivery, from `ledger/` and `deliveries/`. "
           "Written by `python -m harness.ops.records`; do not edit by hand above the routing section.", "",
           "**Cost is reported in tokens.** The ledger's `cost_usd` column is 0 on every row because no prices are "
           "configured for the models used (`MODEL_PRICES` is empty), so this file states no dollar figure. "
           "Stage seconds are each stage's own running time; stages that run side by side overlap, so their sum "
           "is more than the time on the clock.", ""]
    out += ["## Per stage", ""]
    grand = defaultdict(int)
    for product, lr in ledger.items():
        by = defaultdict(lambda: defaultdict(float))
        models = defaultdict(set)
        for r in lr:
            s = by[r["stage"]]
            s["runs"] += 1
            for k in ("model_calls", "tokens_in", "tokens_out", "seconds", "cost_usd"):
                s[k] += r[k]
                grand[k] += r[k]
            grand["runs"] += 1
            if r.get("model"):
                models[r["stage"]].update(m.strip() for m in r["model"].split(","))
        body = [[st, int(s["runs"]), ", ".join(sorted(models[st])) or "none", int(s["model_calls"]), n(int(s["tokens_in"])),
                 n(int(s["tokens_out"])), f"{s['seconds']:.1f}", f"{s['cost_usd']:.2f}"] for st, s in by.items()]
        tot = {k: sum(s[k] for s in by.values()) for k in ("runs", "model_calls", "tokens_in", "tokens_out", "seconds", "cost_usd")}
        body.append(["**total**", int(tot["runs"]), "", int(tot["model_calls"]), n(int(tot["tokens_in"])),
                     n(int(tot["tokens_out"])), f"{tot['seconds']:.1f}", f"{tot['cost_usd']:.2f}"])
        out += [f"### {product}", "",
                table(["Stage", "Runs", "Models", "Model calls", "Tokens in", "Tokens out", "Seconds", "Cost USD"], body), ""]
    out += [f"All products: {int(grand['runs'])} stage runs, {int(grand['model_calls'])} model calls, "
            f"{n(int(grand['tokens_in']))} tokens in, {n(int(grand['tokens_out']))} tokens out.", ""]

    out += ["## Per order and per accepted change", "",
            "One line per order that reached a release. A change is an order after a product's first. \"Clock\" runs "
            "from the start of the order's first stage to its release row.", ""]
    body = []
    for product, lr in ledger.items():
        first = True
        for (run, order), rs in orders_of(lr):
            rel = last(rs, "release")
            if not rel:
                continue
            build = [r for r in rs if r["stage"] != "deploy"]
            clock = (datetime.fromisoformat(rel["at"]) - started(rs)).total_seconds()
            body.append([product, "first build" if first else "change", order, rel["version"],
                         sum(1 for r in rs if r["stage"] == "repair"), sum(r["model_calls"] for r in build),
                         n(sum(r["tokens_in"] for r in build)), n(sum(r["tokens_out"] for r in build)), f"{clock:.0f}"])
            first = False
    out += [table(["Product", "Kind", "Order", "Version", "Repairs", "Model calls", "Tokens in", "Tokens out", "Clock s"], body), ""]

    out += ["## Per delivery", "",
            "From `deliveries/<product>.jsonl`. Seconds is the time the harness took to answer. Files written before "
            "17 December have no model columns; those deliveries show \"not recorded\".", ""]
    body = []
    for product, ds in deliveries.items():
        secs = sorted(d.get("seconds") or 0 for d in ds)
        status = defaultdict(int)
        version = defaultdict(int)
        for d in ds:
            status[str(d["status"])] += 1
            version[str(d.get("served_by_version"))] += 1
        has = [d for d in ds if "model_calls" in d]
        per = (f"{sum(d['model_calls'] for d in has) / len(has):.2f} calls, "
               f"{sum(d['tokens_in'] + d['tokens_out'] for d in has) / len(has):.0f} tokens") if has else "not recorded"
        body.append([product, len(ds), ", ".join(f"{k} {v}" for k, v in sorted(status.items())),
                     ", ".join(f"{k}: {v}" for k, v in sorted(version.items())),
                     f"{statistics.median(secs):.2f}", f"{secs[-1]:.2f}", per])
    out += [table(["Product", "Deliveries", "Status", "Served by version", "Median s", "Slowest s", "Model use per delivery"], body), ""]
    routing = ROOT / "docs/routing.md"
    if routing.exists():
        out += [routing.read_text().strip(), ""]
    return "\n".join(out)


def main() -> int:
    ledger, deliveries = rows("ledger"), rows("deliveries")
    files = {"RELEASES.md": releases_md(ledger, deliveries), "RESULTS.md": results_md(ledger, deliveries)}
    if "--check" in sys.argv:
        stale = [f for f, text in files.items() if not (ROOT / f).exists() or (ROOT / f).read_text() != text]
        print("stale: " + ", ".join(stale) if stale else "RELEASES.md and RESULTS.md match the records")
        return 1 if stale else 0
    for f, text in files.items():
        (ROOT / f).write_text(text)
        print("wrote", f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
