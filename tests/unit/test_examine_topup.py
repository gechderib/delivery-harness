"""A rule the examiner left without a check is asked for once more, alone."""
import contextlib
import types

from harness.factory import pipeline, stages


async def test_a_rule_without_a_check_is_asked_for_again(monkeypatch):
    asked = []

    async def write_checks(models, mold, rule_ids, tools, samples, prefix):
        asked.append(list(rule_ids))
        if rule_ids == ["R2"]:                                   # the second, single-rule request
            return [{"id": prefix + "1", "rule": "R2"}, {"id": prefix + "2", "rule": "R9"}]
        return [{"id": prefix + "1", "rule": "R1"}]             # the batch answer skips R2
    monkeypatch.setattr(stages, "write_checks", write_checks)
    monkeypatch.setattr(pipeline.gate, "fill_checks", lambda checks, samples: checks)
    monkeypatch.setattr(pipeline, "_split", lambda ids: [ids])
    run = types.SimpleNamespace(note="", extra=None)

    @contextlib.asynccontextmanager
    async def stage(name):
        yield run
    b = types.SimpleNamespace(models=None, mold={}, tools=[], samples=[], stage=stage)
    checks = await pipeline.examine(b, ["R1", "R2"], "C")
    assert asked == [["R1", "R2"], ["R2"]]
    assert [c["rule"] for c in checks] == ["R1", "R2"]           # the stray R9 check is not taken
    assert run.extra == {"rules_without_check": []} and "asked again for 1 rules, 0 still" in run.note
