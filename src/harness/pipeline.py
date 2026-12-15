"""An order's life: discover -> build -> test -> deploy -> live, and the change-order switch.

State names are the contract's: queued, discovering, building, testing, deploying, live, failed.
A failure leaves the previous live version serving; it never takes the product down."""
import logging
import os
import re
from datetime import date, datetime

from dataclasses import replace

from .desk.policy import Policy
from .desk.selftest import run as selftest
from .discovery import discover
from .world import is_real_world_url

log = logging.getLogger("harness.pipeline")
VERSION = "1.0.0"


class PipelineError(Exception):
    pass


MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
     "december"], 1)}


def parse_change(base: Policy, text: str, year: int) -> tuple[Policy, list[str]]:
    """Read a change order into a new policy version. Pattern-based: it understands the shapes it knows and
    refuses the rest (a change we cannot read is never guessed). Friday needs model-assisted reading, validated
    against the same Policy fields."""
    kw: dict = {}
    found: list[str] = []
    win = re.search(r"(\d+) days for a full refund", text)
    rng = re.search(r"delivered from ([A-Za-z]+) (\d{1,2}) to ([A-Za-z]+) (\d{1,2})", text)
    if win and rng and rng.group(1).lower() in MONTHS and rng.group(3).lower() in MONTHS:
        kw.update(holiday_window_days=int(win.group(1)),
                  holiday_from=date(year, MONTHS[rng.group(1).lower()], int(rng.group(2))),
                  holiday_to=date(year, MONTHS[rng.group(3).lower()], int(rng.group(4))))
        found.append(f"{win.group(1)}-day window for orders delivered {rng.group(1)} {rng.group(2)} to "
                     f"{rng.group(3)} {rng.group(4)}")
    bonus = re.search(r"(\d+)\s?% bonus", text)
    if bonus:
        kw["credit_bonus_pct"] = int(bonus.group(1))
        found.append(f"{bonus.group(1)}% bonus on store credit for late returns")
    lim = re.search(r"approval limit[^.$]{0,40}\$\s?(\d[\d,]*)", text, re.I)
    if lim:
        kw["approval_limit"] = int(lim.group(1).replace(",", "")) * 100
        found.append(f"approval limit ${lim.group(1)}")
    if not kw:
        raise PipelineError("change order not understood: no rule change could be read from it")
    return replace(base, version=base.version + 1, **kw), found


def _commit_sha() -> str | None:
    sha = os.environ.get("GIT_COMMIT", "")
    return sha if re.fullmatch(r"[0-9a-f]{7,64}", sha) else None  # never invent one


def _release(product_id: str, version: str, notes: str) -> dict:
    rel = {"product_id": product_id, "version": version, "notes": notes[:900]}
    if _commit_sha():
        rel["commit_sha"] = _commit_sha()
    return rel  # no repo_url / webhook_url / endpoints: relay transport, and no product repo yet


async def run_new_product(rt, order_id: str) -> None:
    order = await rt.order(order_id)
    ws, pid = order["world"], order["product_id"]
    if not is_real_world_url(ws["mcp_url"]):
        return  # the contract check's synthetic world: nothing to build
    await rt.set_state(order_id, "discovering", "reading the brief and asking the people")
    factory = rt.world(ws, "factory", order_id)
    mold = await discover(factory, rt.sessions, order, pid)

    await rt.set_state(order_id, "building", "composing the refund desk from the mold")
    policy = mold.policy(1)
    mold_path = mold.write(rt.mold_dir)

    await rt.set_state(order_id, "testing", "self-tests and a check of the practice services")
    failures = selftest(policy)
    if failures:
        raise PipelineError("self-test failed: " + "; ".join(failures))
    await factory.practice_reset()
    await factory.policy_list()

    await rt.set_state(order_id, "deploying", "starting the desk and registering the live version")
    await rt.install(order, policy, VERSION, ws, order_id)
    confirmed = [k for k, p in mold.params.items() if p.source.startswith("confirmed")]
    notes = (f"refund desk, policy v1. Confirmed by people: {', '.join(confirmed) or 'none'}. "
             f"{len(mold.defaults)} defaults marked in {mold_path}.")
    await factory.mark_build_complete(order_id, _release(pid, VERSION, notes))
    await rt.set_state(order_id, "live", "live", release={"version": VERSION, "mold": str(mold_path)})


async def run_change(rt, order_id: str) -> None:
    order = await rt.order(order_id)
    ws, pid = order["world"], order["product_id"]
    if not is_real_world_url(ws["mcp_url"]):
        return
    current = rt.live.get(pid)
    if current is None:
        raise PipelineError(f"change order for {pid}, which has no live version")
    await rt.set_state(order_id, "building", "reading the change order")
    year = datetime.fromisoformat(order["virtual_now"]).year if order.get("virtual_now") else date.today().year
    policy, found = parse_change(current.policy, order["request_text"], year)

    await rt.set_state(order_id, "testing", "self-tests on the new policy")
    failures = selftest(policy)
    if failures:
        raise PipelineError("self-test failed: " + "; ".join(failures))

    await rt.set_state(order_id, "deploying", "starting the new version beside the old one")
    version = f"1.{len(await rt.history(pid))}.0"
    new = await rt.build(order, policy, version, ws, order_id)
    await new.world.policy_list()  # health: the live services answer for the new version
    await rt.switch(pid, new, order_id)  # the old version keeps finishing what it started

    factory = rt.world(ws, "factory", order_id)
    args = {"commit_sha": _commit_sha()} if _commit_sha() else {}
    await factory.report_change_live(order_id, version, **args)
    await rt.set_state(order_id, "live", "live", release={"version": version, "changes": found})
