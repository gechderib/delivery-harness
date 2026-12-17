"""Why did the gate hold (or release) a build? Reads the examiner's records; makes no model call.

    uv run python -m harness.ops.gate_report                 every product under examiner/
    uv run python -m harness.ops.gate_report <product-id>    one product
    uv run python -m harness.ops.gate_report --dir workdir/local-trial/examiner

For each check that failed in the last round: the rule, the case in words, what the examiner expected and how
it worked that out, and what the app did. These records stay on the harness side: a builder agent never reads them."""
import json
import pathlib
import sys


def report(folder: pathlib.Path) -> str:
    out = [f"# {folder.name}"]
    for gate_file in sorted(folder.glob("gate.*.json")):
        version = gate_file.name[len("gate."):-len(".json")]
        log = json.loads(gate_file.read_text())
        rounds = [e for e in log if "results" in e]
        checks = {}
        for f in sorted(folder.glob("checks.v*.json")):
            if "in-force" not in f.name:
                checks.update({c["id"]: c for c in json.loads(f.read_text())})
        verdict = next((e for e in log if "released" in e), None)
        out.append(f"\n## version {version}: " + ("RELEASED" if verdict and verdict["released"] else
                                                  "HELD" if verdict else "not finished"))
        out.append("rounds: " + ", ".join(f"{e['total'] - e['failed']}/{e['total']}" for e in rounds))
        for e in log:
            for d in (e.get("withdrawn") if isinstance(e.get("withdrawn"), list) else []):
                out.append(f"- withdrawn by the referee: {d['id']} ({d['rule']}): {d['why']}")
            if "escalated" in e:
                out.append(f"- round {e['round']}: {e['escalated']} moved from {e['from']} to {e['to']} ({e['why']})")
        for r in (rounds[-1]["results"] if rounds else []):
            if r["passed"]:
                continue
            c = checks.get(r["id"], {})
            out += [f"\n### FAILED {r['id']} (rule {r['rule']}): {c.get('title', '')}",
                    f"- examiner's working: {c.get('working', '')}",
                    f"- expected: {json.dumps(c.get('expect', {}))}",
                    f"- the app {r['miss']}",
                    f"- what the app did: {r.get('did') or r.get('detail') or 'not recorded'}"]
    return "\n".join(out)


def main() -> None:
    args = sys.argv[1:]
    base = pathlib.Path(args[args.index("--dir") + 1]) if "--dir" in args else pathlib.Path("examiner")
    names = [a for a in args if not a.startswith("--") and a != str(base)]
    folders = [base / n for n in names] if names else sorted(p for p in base.glob("*") if p.is_dir())
    print("\n\n".join(report(f) for f in folders) if folders else f"no records under {base}/")


if __name__ == "__main__":
    main()
