"""The ledger: one line per stage run, for every product. ledger/<product>.jsonl

A row says what ran (product, version, stage), who ran it (harness, model), what it used (tokens, cost, seconds)
and how it ended (outcome, commit). RESULTS.md is computed from these files and from deliveries/, never typed in."""
import json
import pathlib
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

HARNESS = "stage-loop"  # our own coding harness: a fixed loop of stages, each one or more direct model calls


class StageRun:
    def __init__(self):
        self.outcome, self.commit, self.note, self.extra = "ok", None, "", {}


class Ledger:
    def __init__(self, directory: str = "ledger"):
        self.dir = pathlib.Path(directory)
        self._open: list[str] = []          # stages running now
        self._open_sets: list[set] = []     # for each of them, the stages that ran beside it

    def path(self, product_id: str) -> pathlib.Path:
        return self.dir / f"{product_id}.jsonl"

    def write(self, product_id: str, row: dict) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        with self.path(product_id).open("a") as f:
            f.write(json.dumps(row) + "\n")

    def rows(self, product_id: str) -> list[dict]:
        p = self.path(product_id)
        return [json.loads(line) for line in p.read_text().splitlines() if line.strip()] if p.exists() else []

    def set_commit(self, product_id: str, version: str, commit: str) -> None:
        """A release's commit exists only after its stages ran: stamp it on that version's rows that have none."""
        rows = self.rows(product_id)
        for r in rows:
            if r.get("version") == version and not r.get("commit"):
                r["commit"] = commit
        self.path(product_id).write_text("".join(json.dumps(r) + "\n" for r in rows))

    @asynccontextmanager
    async def stage(self, product_id: str, stage: str, *, run_id: str, order_id: str, version: str, models=None):
        """Wrap a stage. Model use is the slice of the model log made while the stage ran, so the figures are the
        provider's own token counts. A stage that raises is recorded as failed and the error goes on."""
        run, start, t0 = StageRun(), len(models.log) if models else 0, time.monotonic()
        # Stages can run side by side (examine and implement). A call belongs to the stage its agent works in;
        # calls of a stage that was open at the same time are left to that stage's own row.
        beside = set(self._open)
        for other in self._open_sets:
            other.add(stage)
        self._open.append(stage)
        self._open_sets.append(beside)
        try:
            yield run
        except BaseException as e:
            run.outcome, run.note = "failed", run.note or f"{type(e).__name__}: {str(e)[:200]}"
            raise
        finally:
            self._open.remove(stage)
            self._open_sets.remove(beside)
            used = [u for u in (models.log[start:] if models else [])
                    if u.get("stage") == stage or u.get("stage") not in (beside - {stage})]
            self.write(product_id, {
                "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "run_id": run_id,
                "order_id": order_id, "product": product_id, "version": version, "stage": stage,
                "harness": ",".join(sorted({u.get("harness", HARNESS) for u in used})) or HARNESS, "model": ",".join(sorted({u["model"] for u in used})) or None,
                "agent": ",".join(sorted({u["agent"] for u in used if u.get("agent")})) or None,
                "difficulty": ",".join(sorted({u["tier"] for u in used if u.get("tier")})) or None,
                "model_calls": len(used), "tokens_in": sum(u["tokens_in"] for u in used),
                "tokens_out": sum(u["tokens_out"] for u in used),
                "cost_usd": round(sum(u["cost_usd"] for u in used), 6),
                "seconds": round(time.monotonic() - t0, 3), "outcome": run.outcome, "commit": run.commit,
                "note": run.note, **run.extra})
