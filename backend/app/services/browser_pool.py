"""M6: pre-warmed Playwright CDP browser pool.

Why this exists
---------------
bright_data.browser_fetch used to open a fresh `connect_over_cdp(wss)`
for every article. The CDP handshake against Bright Data's Scraping
Browser costs ~500ms-2s. A 5-company medium scan does 15-25 fetches —
so we burn 7-50s on handshakes alone.

Design (Option A — persistent-thread-per-slot)
------
Each slot owns exactly one OS thread that lives as long as the pool.
ALL Playwright calls for that slot happen on that one thread, which
satisfies the sync API's thread-affinity requirement: the
sync_playwright() context is entered once, on that thread, and is
never migrated.

Work arrives via a per-slot queue.Queue.  The async caller puts a work
item (callable + result_queue), then awaits the result via a blocking
queue.get run in the default executor.  The slot thread pops work,
runs it, and pushes (kind, value) back into the result queue.

Previous design used a ThreadPoolExecutor for the page.goto call which
put Playwright on a different thread from the one that called
sync_playwright().__enter__() — causing greenlet.error on Windows.

Rollback
--------
`settings.browser_pool_size = 0` skips pool init entirely and
bright_data.browser_fetch falls back to the v0.9 one-shot path.
"""
from __future__ import annotations

import asyncio
import logging
import queue
import threading
from dataclasses import dataclass, field
from typing import Any, Callable

from playwright.sync_api import sync_playwright

from app.core.config import settings

logger = logging.getLogger(__name__)

_STOP = object()  # poison pill sent to slot thread on shutdown


@dataclass
class _Slot:
    """One pre-warmed CDP browser kept alive for the pool's lifetime."""
    id: int
    pw_ctx: Any = None        # the sync_playwright() context manager handle
    pw: Any = None            # playwright instance returned by __enter__
    browser: Any = None       # connected chromium browser
    dead: bool = False
    _work_q: queue.Queue = field(default_factory=queue.Queue)
    _thread: threading.Thread | None = None


class BrowserPool:
    """Pool of pre-warmed CDP browsers, leased per article fetch."""

    def __init__(self, *, size: int, wss: str):
        self.size = size
        self.wss = wss
        self._slots: list[_Slot] = []
        self._free: queue.Queue[_Slot] = queue.Queue()  # free-slot semaphore
        self._initialized = False
        self._init_lock = asyncio.Lock()

    # --- slot thread -------------------------------------------------

    def _thread_loop(self, slot: _Slot, ready: threading.Event) -> None:
        """Persistent worker thread for one slot.

        1. Initialises Playwright + CDP browser on THIS thread.
        2. Sets ready so start() can proceed.
        3. Processes work items until the poison pill arrives.

        All Playwright calls happen exclusively on this thread, so the
        greenlet/thread-affinity constraint is always satisfied.
        """
        try:
            slot.pw_ctx = sync_playwright()
            slot.pw = slot.pw_ctx.__enter__()
            slot.browser = slot.pw.chromium.connect_over_cdp(self.wss)
            slot.dead = False
            logger.info("BrowserPool slot %s warmed up", slot.id)
        except Exception:
            slot.dead = True
            logger.exception("BrowserPool slot %s failed to warm up", slot.id)
        finally:
            ready.set()

        while True:
            item = slot._work_q.get()
            if item is _STOP:
                break
            fn, result_q = item
            try:
                result_q.put(("ok", fn()))
            except BaseException as exc:
                result_q.put(("err", exc))

        self._dispose_slot(slot)

    def _dispose_slot(self, slot: _Slot) -> None:
        """Close browser + exit playwright context.  Must run on slot's thread."""
        try:
            if slot.browser is not None:
                try:
                    slot.browser.close()
                except Exception:
                    pass
            if slot.pw_ctx is not None:
                try:
                    slot.pw_ctx.__exit__(None, None, None)
                except Exception:
                    pass
        finally:
            slot.browser = None
            slot.pw = None
            slot.pw_ctx = None
            slot.dead = True

    # --- lifecycle ---------------------------------------------------

    async def start(self) -> None:
        """Eagerly warm up all slots. Idempotent."""
        if self.size <= 0:
            return
        async with self._init_lock:
            if self._initialized:
                return
            loop = asyncio.get_running_loop()
            for i in range(self.size):
                slot = _Slot(id=i)
                ready = threading.Event()
                t = threading.Thread(
                    target=self._thread_loop,
                    args=(slot, ready),
                    name=f"brwsr-pool-{i}",
                    daemon=True,
                )
                slot._thread = t
                t.start()
                await loop.run_in_executor(None, ready.wait)
                self._slots.append(slot)
                if not slot.dead:
                    self._free.put_nowait(slot)
            self._initialized = True
            logger.info(
                "BrowserPool ready — %s/%s slots warm",
                self._free.qsize(), self.size,
            )

    async def close_all(self) -> None:
        """Stop every slot thread and wait for them to exit."""
        if not self._initialized:
            return
        # Drain the free queue so no new leases succeed after this point.
        while True:
            try:
                self._free.get_nowait()
            except queue.Empty:
                break
        loop = asyncio.get_running_loop()
        for slot in self._slots:
            slot._work_q.put(_STOP)
        for slot in self._slots:
            if slot._thread is not None:
                await loop.run_in_executor(None, slot._thread.join, 5.0)
        self._initialized = False
        logger.info("BrowserPool closed")

    # --- usage -------------------------------------------------------

    async def fetch(self, url: str, timeout_ms: int) -> str:
        """Lease a slot, run page.goto on its dedicated thread, return HTML.

        Falls back gracefully: on any error the slot is respawned on its
        own thread, then the exception is re-raised so bright_data.py can
        fall back to the one-shot CDP path.
        """
        if not self._initialized or self.size <= 0:
            raise RuntimeError("BrowserPool not started")

        loop = asyncio.get_running_loop()
        slot: _Slot = await loop.run_in_executor(None, self._free.get)

        result_q: queue.Queue = queue.Queue()

        def _do_fetch() -> str:
            page = slot.browser.new_page()
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                try:
                    page.wait_for_load_state("networkidle", timeout=15_000)
                except Exception:
                    pass
                return page.content()
            finally:
                try:
                    page.close()
                except Exception:
                    pass

        slot._work_q.put((_do_fetch, result_q))
        kind, value = await loop.run_in_executor(None, result_q.get)

        if kind == "ok":
            if not slot.dead:
                self._free.put_nowait(slot)
            return value

        logger.warning("BrowserPool slot %s fetch failed — respawning", slot.id)
        await self._respawn_slot(slot)
        if not slot.dead:
            self._free.put_nowait(slot)
        raise value

    async def _respawn_slot(self, slot: _Slot) -> None:
        """Dispose + re-init the slot browser on the slot's own thread."""
        loop = asyncio.get_running_loop()
        result_q: queue.Queue = queue.Queue()

        def _do_respawn() -> None:
            self._dispose_slot(slot)
            try:
                slot.pw_ctx = sync_playwright()
                slot.pw = slot.pw_ctx.__enter__()
                slot.browser = slot.pw.chromium.connect_over_cdp(self.wss)
                slot.dead = False
                logger.info("BrowserPool slot %s respawned", slot.id)
            except Exception:
                slot.dead = True
                logger.exception("BrowserPool slot %s respawn failed", slot.id)

        slot._work_q.put((_do_respawn, result_q))
        await loop.run_in_executor(None, result_q.get)


# Module-level singleton driven by the FastAPI lifespan in main.py.
_pool: BrowserPool | None = None


def get_pool() -> BrowserPool | None:
    """Return the live pool, or None when pooling is disabled."""
    return _pool


async def init_pool() -> None:
    global _pool
    if settings.browser_pool_size <= 0:
        _pool = None
        return
    _pool = BrowserPool(
        size=settings.browser_pool_size,
        wss=settings.bright_data_browser_wss,
    )
    await _pool.start()


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close_all()
        _pool = None
