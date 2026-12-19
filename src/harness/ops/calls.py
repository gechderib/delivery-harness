"""A slim copy of the log of calls to a client's services, for the repository.

`records/world_log/` holds every call with its arguments and the service's answer, which carry the client's
customer data, so it stays out of git. This writes one line per call with only when it was sent, the tool, how
long it took, whether it worked and the error text: enough to count calls and failures in any stretch of a run.

    uv run python -m harness.ops.calls            # writes records/calls/<name>.jsonl for every log
"""
from __future__ import annotations

import datetime
import json
import pathlib
import sys


def slim(row: dict) -> dict:
    at = datetime.datetime.fromtimestamp(row["t"], datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = {"at": at, "tool": row.get("tool"), "ms": row.get("ms"), "ok": bool(row.get("ok"))}
    if not out["ok"]:
        out["code"] = row.get("code")
        out["error"] = str(row.get("error") or "")[:120]
    return out


def write(src: pathlib.Path, dst: pathlib.Path) -> int:
    rows = []
    for line in src.read_text().splitlines():
        try:
            rows.append(slim(json.loads(line)))
        except (ValueError, KeyError, TypeError):
            continue  # a line cut off by a stop mid-write
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return len(rows)


def main(argv: list[str]) -> int:
    logs = pathlib.Path(argv[0] if argv else "records/world_log")
    out = pathlib.Path(argv[1] if len(argv) > 1 else "records/calls")
    for src in sorted(logs.glob("*.jsonl")):
        print(f"{write(src, out / src.name)} calls -> {out / src.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
