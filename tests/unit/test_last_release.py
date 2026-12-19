"""An order the harness has already built for a client starts from that release."""
import json
import types

from harness.factory.pipeline import APP_FILE, last_release

APP = "async def handle(ctx, kind, payload):\n    return ctx.done('ok')\n"


def product(tmp, pid, order_id="o-1", at="2026-12-19T09:00:00+00:00", released=True, changed=False):
    for path, obj in ((tmp / "molds" / f"{pid}.v1.json", {"order_id": order_id, "rules": [{"id": "R1"}]}),
                      (tmp / "examiner" / pid / "checks.1.0.0.in-force.json", [{"id": "C1"}]),
                      (tmp / "work" / "build" / pid / "samples.json", [{"tool": "t"}])):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(obj))
    app = tmp / "work" / "products" / pid / APP_FILE
    app.parent.mkdir(parents=True, exist_ok=True)
    app.write_text(APP)
    (tmp / "ledger").mkdir(exist_ok=True)
    (tmp / "ledger" / f"{pid}.jsonl").write_text(json.dumps(
        {"stage": "release" if released else "evaluate", "version": "1.0.0", "at": at, "outcome": "ok"}) + "\n")
    if changed:
        (tmp / "molds" / f"{pid}.v2.json").write_text("{}")


def test_the_newest_release_of_the_same_order_is_the_starting_point(tmp_path, monkeypatch):
    monkeypatch.setattr("harness.factory.pipeline.vet", lambda source: [])
    s = types.SimpleNamespace(examiner_dir=str(tmp_path / "examiner"), workdir=str(tmp_path / "work"))
    find = lambda: last_release("shop-new", "o-1", s, tmp_path / "molds", tmp_path / "ledger")  # noqa: E731
    (tmp_path / "molds").mkdir()
    assert find() is None
    product(tmp_path, "shop-a", at="2026-12-18T10:00:00+00:00")
    product(tmp_path, "shop-b", at="2026-12-19T10:00:00+00:00")
    product(tmp_path, "shop-c", at="2026-12-19T11:00:00+00:00", released=False)     # held: never a starting point
    product(tmp_path, "shop-d", at="2026-12-19T12:00:00+00:00", order_id="o-2")     # another order
    product(tmp_path, "shop-e", at="2026-12-19T13:00:00+00:00", changed=True)       # its app carries a change order
    got = find()
    assert (got["product"], got["app"], got["checks"]) == ("shop-b", APP, [{"id": "C1"}])
