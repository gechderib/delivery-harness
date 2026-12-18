"""Write the casebook of a finished run, for the next build of the same order to learn from.

    uv run python -m harness.ops.casebook <product id> [--debrief debrief.txt]

It reads only local records: deliveries/<product>.jsonl, the app's call log and, when given, the debrief text the
client showed after the run (its tables of missed cases). No model and no network call."""
import argparse
import json
import pathlib

from harness.factory import casebook


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("product")
    ap.add_argument("--debrief", default="")
    ap.add_argument("--molds", default="molds")
    a = ap.parse_args()
    order_id = json.loads((pathlib.Path(a.molds) / f"{a.product}.v1.json").read_text())["order_id"]
    graded = casebook.verdicts(pathlib.Path(a.debrief).read_text()) if a.debrief else {}
    cases = casebook.build(f"deliveries/{a.product}.jsonl", f"records/world_log/{order_id}-app.jsonl", graded)
    path = casebook.save(order_id, a.product, cases)
    picked = casebook.pick(cases)
    print(f"{path}: {len(cases)} cases, {sum(bool(c['client_verdict']) for c in cases)} with a verdict, "
          f"{sum(casebook._wrong(c) for c in cases)} marked wrong for what was done; {len(picked)} go to the next build")


if __name__ == "__main__":
    main()
