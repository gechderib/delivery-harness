"""The stage loop end to end with a scripted model: order -> mold -> checks -> app -> gate -> release -> live,
then a change order shipped beside the old version. What the model says is scripted; everything the harness does
with it is real (database, git repository, gate, runtime, fake world)."""
import json
import pathlib
import subprocess

from harness.db.models import Order
from tests.fakes.fake_model import NO_FEE_APP, FakeModel
from tests.integration.helpers import DEC14, order_args


async def build(env, model=None):
    env.model = model or FakeModel()
    s = env.rt.settings
    s.build_mode, s.gemini_api_key, s.gate_rounds = "generated", "test-key", 2
    env.rt.model_transport = env.model.transport()
    out = await env.door.submit_order(order_args(env))
    await env.rt.idle()
    return out["product_id"]


async def send(env, pid, rid, tid, oid, kind="ticket.created", payload=None):
    return await env.door.deliver({"product_id": pid, "request_id": rid, "kind": kind, "virtual_now": DEC14,
                                   "payload": payload or {"ticket_id": tid, "order_id": oid}})


def rows(pid):
    return [json.loads(line) for line in pathlib.Path(f"ledger/{pid}.jsonl").read_text().splitlines()]


def git(pid, *args):
    return subprocess.run(["git", *args], cwd=f"workdir/products/{pid}", capture_output=True, text=True).stdout


async def test_an_order_becomes_a_released_app_with_every_record(env):
    pid = await build(env)
    st = await env.door.order_status({"order_id": order_args(env)["order_id"]})
    assert st["state"] == "live" and st["release"] == "1.0.0", st
    # the release Sim Hours was told about is the commit at the head of the product repository
    head = git(pid, "rev-parse", "HEAD").strip()
    assert env.fake.release["commit_sha"] == head and env.fake.release["version"] == "1.0.0"
    log = git(pid, "log", "--format=%s")
    assert "(#1)" in log and "[run run-1]" in log                     # every commit names its issue and its run
    assert pathlib.Path(f"workdir/products/{pid}/issues").is_dir()
    # the ledger: every stage ran, with a model, tokens and time; the release line carries the commit
    stages = [r["stage"] for r in rows(pid)]
    for stage in ("discover", "explore", "analyse", "examine", "implement", "evaluate", "mutate", "release"):
        assert stage in stages, stages
    assert [r for r in rows(pid) if r["stage"] == "release"][0]["commit"] == head
    assert all(r["tokens_in"] > 0 for r in rows(pid) if r["stage"] in ("analyse", "examine", "implement"))
    # the mold: sources checked against the conversation, defaults marked
    mold = json.loads(pathlib.Path(f"molds/{pid}.v1.json").read_text())
    assert {r["id"]: r["source"] for r in mold["rules"]}["R1"] == "confirmed:ivy:own_ivy"
    assert mold["defaults"] and pathlib.Path(mold["conversation"]).exists()
    # planted bugs were run against the checks
    files = git(pid, "ls-files")
    for web in ("backend/app/main.py", "backend/Dockerfile", "frontend/src/App.jsx", "frontend/Dockerfile",
                "docker-compose.yml", "render.yaml", "netlify.toml", "product.json"):
        assert web in files                                               # the web side is in every release
    doc = json.loads(pathlib.Path(f"workdir/products/{pid}/product.json").read_text())
    assert doc["rules"] and doc["releases"][-1]["version"] == "1.0.0" and doc["releases"][-1]["checks_total"] > 0
    bugs = json.loads(pathlib.Path(f"examiner/{pid}/planted-bugs.1.0.0.json").read_text())
    assert bugs["planted"] > 0 and bugs["caught"] > 0


async def test_the_builder_never_sees_a_check(env):
    pid = await build(env, FakeModel(app=NO_FEE_APP, repaired=NO_FEE_APP))
    checks = json.loads(pathlib.Path(f"examiner/{pid}/checks.v1.json").read_text())
    assert checks and env.model.builder_prompts
    told = "\n".join(env.model.builder_prompts)
    for c in checks:
        assert c["title"] not in told and json.dumps(c["world"]) not in told and c["id"] not in told
    assert "4200" not in told and "9200" not in told                  # no expected amount reaches the builder
    files = git(pid, "ls-files")
    assert "check" not in files.lower() and "handler.py" in files         # and the product repository holds none


async def test_a_wrong_build_is_held_by_the_gate_and_the_shift_does_not_start(env):
    await build(env, FakeModel(app=NO_FEE_APP, repaired=NO_FEE_APP))
    st = await env.door.order_status({"order_id": order_args(env)["order_id"]})
    assert st["state"] == "testing" and "HELD" in st["note"], st
    assert env.fake.release is None and env.fake.phase == "order"


async def test_a_wrong_build_is_repaired_from_the_gates_feedback(env):
    pid = await build(env, FakeModel(app=NO_FEE_APP))                 # the repair is the good app
    st = await env.door.order_status({"order_id": order_args(env)["order_id"]})
    assert st["state"] == "live"
    assert [r["outcome"] for r in rows(pid) if r["stage"] == "evaluate"] == ["fail", "pass"]
    assert "repair after gate round 1" in git(pid, "log", "--format=%s")


async def test_the_app_serves_and_a_change_order_goes_live_beside_it(env):
    pid = await build(env)
    one = await send(env, pid, "r1", "T1", "O1")
    assert one["status"] == "handled" and "$172.00" in one["summary"] and one["served_by_version"] == "1.0.0"
    two = await send(env, pid, "r2", "T2", "O2")                      # $412: waits under 1.0.0
    assert two["status"] == "deferred"

    change = order_args(env, kind="change", suffix="-c", product_id=pid, text="The approval limit drops to $150.")
    await env.door.submit_order(change)
    await env.rt.idle()
    st = await env.door.order_status({"order_id": change["order_id"]})
    assert st["state"] == "live" and st["release"] == "1.1.0", st
    assert env.fake.changes[-1]["version"] == "1.1.0"
    assert env.fake.changes[-1]["commit_sha"] == git(pid, "rev-parse", "HEAD").strip()
    assert "v1.0.0" in git(pid, "tag") and "v1.1.0" in git(pid, "tag")
    assert json.loads(pathlib.Path(f"molds/{pid}.v2.json").read_text())["params"]["approval_limit"]["value"] == 15000

    ten = await send(env, pid, "r10", "T10", "O10")                   # $27 after the fee: still no approval
    assert ten["served_by_version"] == "1.1.0" and ten["status"] == "handled"
    seven = await send(env, pid, "r7", "T7", "O7")                    # $82: fine under both
    assert seven["status"] == "handled"
    again = await send(env, pid, "again-T1", "T1", "O1")              # decided under 1.0.0: stays decided
    assert again["summary"] == one["summary"]
    # a $172 refund now needs approval: O1's twin is not in the fake, so check the new rule through the gate record
    gate_log = json.loads(pathlib.Path(f"examiner/{pid}/gate.1.1.0.json").read_text())
    assert gate_log[-1]["released"] is True
    # the ticket that waited under 1.0.0 is finished by 1.0.0 when its approval arrives
    aid = next(a for a, v in env.fake.live["approvals"].items() if v["subject"] == "T2")
    env.fake.decide(aid)
    done = await send(env, pid, "ev1", None, None, "approval.decided", env.fake.webhooks[-1]["data"])
    assert done["status"] == "handled" and env.fake.live["tickets"]["T2"]["status"] == "solved"
    async with env.sessions() as db:
        assert (await db.get(Order, change["order_id"])).state == "live"


async def test_a_release_puts_the_console_online_in_the_background(env):
    import asyncio

    from tests.unit.test_deploy import services
    env.rt.deploy_transport, seen = services(existing=False)
    env.rt.settings.netlify_auth_token = "n"            # no Render key and no remote in tests: the pages still go up
    pid = await build(env)
    await asyncio.gather(*list(env.rt.background))
    row = [r for r in rows(pid) if r["stage"] == "deploy"][0]
    assert row["outcome"] == "partial" and "frontend https://web.example" in row["note"] and "backend not deployed" in row["note"]
    assert (await env.door.order_status({"order_id": order_args(env)["order_id"]}))["state"] == "live"
