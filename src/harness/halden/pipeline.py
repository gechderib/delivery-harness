"""An order's life: discover -> build -> test -> deploy -> live, and the change-order switch.

State names are the contract's: queued, discovering, building, testing, deploying, live, failed.
A failure leaves the previous live version serving; it never takes the product down."""
import asyncio
import logging
import os
import re
from dataclasses import replace
from datetime import date, datetime

from harness.halden.discovery import discover
from harness.halden.policy import Policy
from harness.halden.selftest import run as selftest
from harness.world.client import WorldError, is_real_world_url

log = logging.getLogger("harness.pipeline")
VERSION = "1.0.0"


class PipelineError(Exception):
    pass


MONTHS = {m: i for i, m in enumerate(  # by the first three letters, so "Nov" and "November" both read
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def parse_change(base: Policy, text: str, year: int) -> tuple[Policy, list[str]]:
    """Read a change order into a new policy version. Pattern-based: it understands the shapes it knows and
    refuses the rest (a change we cannot read is never guessed). Friday needs model-assisted reading, validated
    against the same Policy fields."""
    kw: dict = {}
    found: list[str] = []
    win = re.search(r"(\d+) days for a (?:full )?refund", text, re.I)
    rng = re.search(r"delivered (?:from |between )?([A-Za-z]+)\.? (\d{1,2})(?:st|nd|rd|th)?\s*"
                    r"(?:to|and|through|until|-|\u2013)\s*([A-Za-z]+)\.? (\d{1,2})", text, re.I)
    m1, m2 = (MONTHS.get(rng.group(i).lower()[:3]) for i in (1, 3)) if rng else (None, None)
    if win and rng and m1 and m2:
        kw.update(holiday_window_days=int(win.group(1)),
                  holiday_from=date(year, m1, int(rng.group(2))), holiday_to=date(year, m2, int(rng.group(4))))
        found.append(f"{win.group(1)}-day window for orders delivered {rng.group(1)} {rng.group(2)} to "
                     f"{rng.group(3)} {rng.group(4)}")
    bonus = re.search(r"(\d+)\s?%\s*(?:bonus|extra|more)|bonus of (\d+)\s?%", text, re.I)
    if bonus:
        pct_ = bonus.group(1) or bonus.group(2)
        kw["credit_bonus_pct"] = int(pct_)
        found.append(f"{pct_}% bonus on store credit for late returns")
    lim = re.search(r"approval (?:limit|threshold)[^.$]{0,60}\$\s?(\d[\d,]*)", text, re.I)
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


async def rehearse_on_practice(factory, policy, virtual_now: str, ticket_ids: str) -> list[str]:
    """Run the real desk on the practice copy, with the factory token, before anything is live. Every answer is
    written to records/world_log, so the real shape of each tool is seen before the shift. Returns the crashes
    (our bugs). A refusal from the world (unknown ticket, out of stock) is a normal answer, not a crash."""
    from harness.halden.executor import (
        Desk,  # a throwaway desk: its decisions live in memory and are never served
    )
    desk, crashed, done = Desk(factory, None, policy), [], 0
    for tid in [t.strip() for t in ticket_ids.split(",") if t.strip()]:
        try:
            r = await asyncio.wait_for(desk.handle_ticket({"ticket_id": tid, "order_id": ""}, virtual_now), 45)
            done += 1
            log.info("practice %s -> %s: %s", tid, r.get("status"), str(r.get("summary"))[:120])
        except (WorldError, asyncio.TimeoutError) as e:
            log.info("practice %s skipped: %s", tid, str(e)[:160])
        except Exception as e:
            log.exception("practice %s crashed", tid)
            crashed.append(f"{tid}: {type(e).__name__}: {str(e)[:120]}")
    log.info("practice rehearsal: %d tickets decided, %d crashed", done, len(crashed))
    try:
        await factory.practice_reset()
    except Exception as e:
        log.warning("practice reset after rehearsal failed: %s", e)
    return crashed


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
    try:  # a look at the practice services; useful, but never a reason to miss the shift
        await factory.practice_reset()
        await factory.policy_list()
    except Exception as e:
        log.warning("practice check skipped: %s", e)
    crashed = await rehearse_on_practice(factory, policy, order.get("virtual_now") or "",
                                         rt.settings.practice_tickets)
    if crashed:
        # The gate. A crash here is our own bug (an answer in a shape we cannot read), and it would repeat on every
        # live ticket. The order phase has no fixed pace, so we stop BEFORE mark_build_complete: the shift does
        # not start, and after a fix and a restart this order resumes from here with its answers kept.
        note = "HELD before go-live: practice rehearsal crashed on " + "; ".join(crashed)
        log.error(note)
        await rt.set_state(order_id, "testing", "testing", note[:300])
        return

    await rt.set_state(order_id, "deploying", "starting the desk and registering the live version")
    await rt.install(order, policy, VERSION, ws, order_id)
    confirmed = [k for k, p in mold.params.items() if p.source.startswith("confirmed")]
    notes = (f"refund desk, policy v1. Confirmed by people: {', '.join(confirmed) or 'none'}. "
             f"{len(mold.defaults)} defaults marked in {mold_path}.")
    try:
        await factory.mark_build_complete(order_id, _release(pid, VERSION, notes))
    except Exception as e:  # the shift cannot start without this call: try once more with the bare minimum
        log.warning("mark_build_complete refused the full release (%s); sending the minimum", e)
        await factory.mark_build_complete(order_id, {"product_id": pid, "version": VERSION})
    await rt.set_state(order_id, "live", "live", release={"version": VERSION, "mold": str(mold_path)})
    try:  # open the live connection now, so the first delivery does not pay for it
        await rt.live[pid].world.start()
    except Exception as e:
        log.warning("could not open the live connection early: %s", e)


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
