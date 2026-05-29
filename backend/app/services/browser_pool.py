"""M6: pre-warmed Playwright CDP browser pool.

Why this exists
---------------
bright_data.browser_fetch used to open a fresh `connect_over_cdp(wss)`
for every article. The CDP handshake against Bright Data's Scraping
Browser costs ~500ms-2s. A 5-company medium scan does 15-25 fetches —
so we burn 7-50s on handshakes alone.

Design
------
Sync Playwright must run in a thread (Windows asyncio + subprocess
limitation). We can't share a sync_playwright() instance across
threads, so each pool slot owns its own (playwright, browser) pair
created in a worker thread and reused for every lease.

Concurrency model
-----------------
- `queue.Queue` of size N holds slot handles (a small dataclass).
- async `lease()` runs `queue.get` in a thread executor (Queue is
  thread-safe but blocking; can't await it directly).
- The fetch itself runs in another executor call, using the leased
  slot's browser to `new_page()`.
- On exception inside the fetch we mark the slot dead, dispose it,
  and spawn a replacement before returning the slot.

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
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from playwright.sync_api import sync_playwright

from app.core.config import settings

logger = logging.getLogger(__name__)


@dataclass
class _Slot:
    """One pre-warmed CDP browser kept alive for the pool's lifetime."""
    id: int
    pw_ctx: Any = None        # the sync_playwright context manager handle
    pw: Any = None            # the playwright instance returned by __enter__
    browser: Any = None       # connected chromium browser
    lock: threading.Lock = field(default_factory=threading.Lock)
    dead: bool = False


class BrowserPool:
    """Pool of pre-warmed CDP browsers, leased per article fetch."""

    def __init__(self, *, size: int, wss: str):
        self.size = size
        self.wss = wss
        self._slots: list[_Slot] = []
        self._queue: queue.Queue[_Slot] = queue.Queue()
        # One worker thread per slot — sync_playwright instances are
        # not thread-portable, so the slot stays pinned to its thread.
        self._executor = ThreadPoolExecutor(
            max_workers=max(size, 1),
            thread_name_prefix="brwsr-pool",
        )
        self._initialized = False
        self._init_lock = asyncio.Lock()

    # --- lifecycle ---------------------------------------------------

    def _spawn_slot(self, slot: _Slot) -> None:
        """Open sync_playwright + connect_over_cdp inside the slot.

        Runs on the slot's worker thread.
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

    def _dispose_slot(self, slot: _Slot) -> None:
        """Close the browser + exit the playwright context. Idempotent."""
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

    async def start(self) -> None:
        """Eagerly warm up all slots. Idempotent.

        Warm-up happens on a plain threading.Thread (NOT run_in_executor)
        because Playwright's sync API refuses to initialise on any
        thread that has an asyncio event loop attached — and threads
        from `asyncio.get_event_loop().run_in_executor` inherit the
        loop's awaitable bridge state. Once the slot's browser is
        alive, subsequent page.goto calls work fine from the executor.
        """
        if self.size <= 0:
            return
        async with self._init_lock:
            if self._initialized:
                return
            loop = asyncio.get_running_loop()
            for i in range(self.size):
                slot = _Slot(id=i)
                done = asyncio.Event()

                def _runner(s: _Slot = slot, ev: asyncio.Event = done) -> None:
                    try:
                        self._spawn_slot(s)
                    finally:
                        loop.call_soon_threadsafe(ev.set)

                t = threading.Thread(
                    target=_runner,
                    name=f"brwsr-pool-init-{i}",
                    daemon=True,
                )
                t.start()
                await done.wait()
                self._slots.append(slot)
                if not slot.dead:
                    self._queue.put_nowait(slot)
            self._initialized = True
            logger.info(
                "BrowserPool ready — %s/%s slots warm",
                self._queue.qsize(), self.size,
            )

    async def close_all(self) -> None:
        """Close every browser + executor. Called from main lifespan."""
        if not self._initialized:
            return
        loop = asyncio.get_running_loop()
        # Drain queue so leases pending behind close don't yield a slot
        # that's about to be disposed.
        drained: list[_Slot] = []
        while True:
            try:
                drained.append(self._queue.get_nowait())
            except queue.Empty:
                break
        for slot in self._slots:
            try:
                await loop.run_in_executor(
                    self._executor, self._dispose_slot, slot
                )
            except Exception:
                logger.exception("BrowserPool dispose failed for slot %s", slot.id)
        self._executor.shutdown(wait=False, cancel_futures=True)
        self._initialized = False
        logger.info("BrowserPool closed")

    # --- usage -------------------------------------------------------

    async def fetch(self, url: str, timeout_ms: int) -> str:
        """Lease a slot, run page.goto on its worker thread, return HTML.

        Raises whatever the underlying fetch raised so the caller can
        log + fall back.
        """
        if not self._initialized or self.size <= 0:
            raise RuntimeError("BrowserPool not started")

        loop = asyncio.get_running_loop()
        # Queue.get is blocking — run in default executor so the event
        # loop can keep servicing other coroutines while we wait for a
        # free slot.
        slot = await loop.run_in_executor(None, self._queue.get)

        def _run() -> str:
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

        try:
            return await loop.run_in_executor(self._executor, _run)
        except Exception:
            # Slot may be wedged (Bright Data session died, browser
            # crashed). Replace it on a detached thread so Playwright's
            # asyncio-loop check stays happy on warm-up.
            logger.exception(
                "BrowserPool slot %s fetch failed — replacing", slot.id,
            )
            await self._respawn_off_loop(slot)
            raise
        finally:
            if not slot.dead:
                self._queue.put_nowait(slot)

    async def _respawn_off_loop(self, slot: _Slot) -> None:
        """Dispose + spawn the slot on a plain thread (no asyncio loop)."""
        loop = asyncio.get_running_loop()
        done = asyncio.Event()

        def _runner() -> None:
            try:
                self._dispose_slot(slot)
                self._spawn_slot(slot)
            finally:
                loop.call_soon_threadsafe(done.set)

        t = threading.Thread(
            target=_runner,
            name=f"brwsr-pool-respawn-{slot.id}",
            daemon=True,
        )
        t.start()
        await done.wait()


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
