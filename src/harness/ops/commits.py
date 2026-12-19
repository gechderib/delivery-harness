"""The commits of every product repository, for the harness repository.

Each build or repair commit names its issue and its run in its message: "... (#2) [run <id>]". The ledger keeps
the commit and the run of a stage but not the issue number, and product repositories are not part of this one.
This reads the harness's local clone of each product repository and writes one line per commit, so a commit can
be traced to its issue and run from here.

    uv run python -m harness.ops.commits          # writes records/commits/<product>.jsonl
"""
from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys

TAG = re.compile(r"\(#(\d+)\) \[run ([^\]]+)\]")


def commits(repo: pathlib.Path) -> list[dict]:
    out = subprocess.run(["git", "-C", str(repo), "log", "--reverse", "--format=%H%x1f%an%x1f%aI%x1f%s"],
                         capture_output=True, text=True, check=True).stdout
    rows = []
    for line in out.splitlines():
        sha, author, at, subject = line.split("\x1f", 3)
        m = TAG.search(subject)
        rows.append({"commit": sha, "author": author, "at": at, "issue": int(m.group(1)) if m else None,
                     "run_id": m.group(2) if m else None, "message": subject})
    return rows


def issues(repo: pathlib.Path) -> dict:
    """Issue number -> title, from the copy of each issue the harness keeps in the product repository."""
    found = {}
    for f in sorted((repo / "issues").glob("*.md")):
        lines = f.read_text().splitlines()
        found[int(f.name.split("-", 1)[0])] = re.sub(r"^[#\s]*\d+[:.\s]+", "", lines[0]).strip() if lines else f.stem
    return found


def main(argv: list[str]) -> int:
    products = pathlib.Path(argv[0] if argv else "workdir/products")
    out = pathlib.Path(argv[1] if len(argv) > 1 else "records/commits")
    out.mkdir(parents=True, exist_ok=True)
    for repo in sorted(p for p in products.iterdir() if (p / ".git").exists()):
        titles = issues(repo)
        rows = [{**r, "issue_title": titles.get(r["issue"])} for r in commits(repo)]
        (out / f"{repo.name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        print(f"{len(rows)} commits -> {out / (repo.name + '.jsonl')}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
