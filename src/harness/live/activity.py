"""Reports each piece of work a product handled to that product's own backend, which stores it in its database.

This is a courtesy to the console, not part of serving: `add` only puts a row on a queue and returns, and one
background worker does the sending, in batches. A backend that is asleep (free hosting sleeps), slow or gone
costs rows in the console and nothing else. The harness's own record of every delivery is its Postgres table and
deliveries/<product>.jsonl.

The harness never connects to a product's database. It posts to the backend over HTTPS with the token that was
set when the backend was deployed (factory/deploy.py). A product's backend exists only minutes after its
release; rows that arrive before then are held in memory and sent when `ready(product)` is called."""
import asyncio
import logging

import httpx

from harness.factory.deploy import console_of

log = logging.getLogger("harness.activity")
HOLD = 5000    # rows kept per product while its backend does not exist yet
BATCH = 100


class ActivityLog:
    def __init__(self, settings, transport: httpx.AsyncBaseTransport | None = None):
        self.s, self._transport = settings, transport
        self._queue: asyncio.Queue = asyncio.Queue()
        self._held: dict[str, list] = {}
        self._worker: asyncio.Task | None = None
        self.written = 0

    def add(self, product_id: str, **row) -> None:
        """Never waits, never raises. Keys: request_id, kind, subject, status, summary, version, virtual_now, seconds."""
        try:
            self._queue.put_nowait((product_id, row))
            self._start()
        except Exception as e:
            log.debug("activity row dropped: %s", e)

    def ready(self, product_id: str) -> None:
        """The product's backend now exists: send what was held for it."""
        for row in self._held.pop(product_id, []):
            self._queue.put_nowait((product_id, row))
        self._start()

    def _start(self) -> None:
        if self._queue.qsize() and (self._worker is None or self._worker.done()):
            self._worker = asyncio.get_running_loop().create_task(self._run())

    async def _run(self) -> None:
        async with httpx.AsyncClient(timeout=90, transport=self._transport) as http:   # 90 s: a sleeping backend wakes
            while not self._queue.empty():
                batches: dict[str, list] = {}
                while not self._queue.empty() and sum(map(len, batches.values())) < BATCH:
                    pid, row = self._queue.get_nowait()
                    batches.setdefault(pid, []).append(row)
                for pid, rows in batches.items():
                    console = console_of(self.s, pid)
                    if not console.get("url"):
                        held = self._held.setdefault(pid, [])
                        held.extend(rows[:max(0, HOLD - len(held))])
                        continue
                    try:
                        r = await http.post(console["url"].rstrip("/") + "/api/activity", json=rows,
                                            headers={"Authorization": f"Bearer {console['token']}"})
                        r.raise_for_status()
                        self.written += len(rows)
                    except Exception as e:
                        log.warning("activity for %s not stored (%s); the deliveries themselves are unaffected",
                                    pid, type(e).__name__)

    async def drain(self) -> None:
        """Tests and shutdown: wait for the queue to empty."""
        if self._worker is not None:
            await self._worker
