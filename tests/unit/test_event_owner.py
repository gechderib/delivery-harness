"""Two runs of one client hand out the same approval ids. An event goes to the product still waiting on it."""
from harness.config import Settings
from harness.live.apphost import AppHost
from harness.live.runtime import Runtime


class Host(AppHost):
    """The host with its two database reads replaced by a dict: {product: {wait id: record}}."""

    def __init__(self, products):
        self.products = products

    async def waiting_for(self, pid, payload):
        wid = payload.get("approval_id")
        return (wid, "ticket:T1") if wid in self.products.get(pid, {}) else None

    async def _get(self, pid, subject):
        return self.products[pid][next(iter(self.products[pid]))]


def rec(state, approvals=None):
    return {"state": state, "approvals": approvals or {}}


async def test_an_id_is_undecided_only_where_a_ticket_still_waits_on_it():
    host = Host({"old": {"ap_1": rec("done", {"ap_1": "approved"})}, "failed": {"ap_1": rec("failed")},
                 "new": {"ap_1": rec("waiting")}})
    ev = {"approval_id": "ap_1", "decision": "approved"}
    assert not await host.undecided("old", ev) and not await host.undecided("failed", ev)
    assert await host.undecided("new", ev) and not await host.undecided("new", {"approval_id": "ap_9"})


class App:
    app = object()


async def given_to(products, order):
    rt = Runtime(Settings(), None)
    rt.host = Host(products)
    rt.live = {pid: App() for pid in order}
    got = []

    async def deliver(pid, lv, request_id, kind, now, payload):
        got.append(pid)
        return {"status": "handled", "summary": ""}

    rt._app_deliver = deliver
    await rt.webhook({"type": "approval.decided", "data": {"approval_id": "ap_1", "decision": "approved"}})
    return got


async def test_the_event_goes_to_the_product_still_waiting_not_to_an_earlier_run_that_knows_the_id():
    products = {"run5": {"ap_1": rec("done", {"ap_1": "approved"})}, "run6": {"ap_1": rec("waiting")}}
    assert await given_to(products, ["run5", "run6"]) == ["run6"]
    assert await given_to(products, ["run6", "run5"]) == ["run6"]


async def test_a_decision_sent_twice_still_reaches_the_product_that_has_it():
    assert await given_to({"run6": {"ap_1": rec("done", {"ap_1": "approved"})}}, ["run6"]) == ["run6"]
