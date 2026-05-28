"""Hit POST /api/scan and print every SSE event as it arrives.

Used to validate G8 end-to-end without the browser. Prints elapsed
seconds, event name, and a short data preview per event so we can
see exactly where the pipeline is or where it dies.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time

import httpx


async def main() -> None:
    body = {
        "company_name": "NVIDIA",
        "company_ticker": "NVDA",
        "intensity": "low",
        "custom_keywords": [],
        "additional_companies": [],
    }
    started = time.time()
    seen_events: list[tuple[float, str]] = []

    print(f"POST /api/scan body={json.dumps(body)}", flush=True)
    print("-" * 70, flush=True)

    async with httpx.AsyncClient(timeout=httpx.Timeout(600.0)) as client:
        try:
            async with client.stream(
                "POST",
                "http://127.0.0.1:8000/api/scan",
                json=body,
                headers={"Accept": "text/event-stream"},
            ) as resp:
                resp.raise_for_status()
                event_name = "message"
                async for raw_line in resp.aiter_lines():
                    if raw_line == "":
                        continue
                    elapsed = time.time() - started
                    if raw_line.startswith("event:"):
                        event_name = raw_line[6:].strip()
                    elif raw_line.startswith("data:"):
                        data_str = raw_line[5:].strip()
                        seen_events.append((elapsed, event_name))
                        try:
                            data = json.loads(data_str)
                            preview = json.dumps(data)[:200]
                        except Exception:
                            preview = data_str[:200]
                        print(f"[{elapsed:6.1f}s] {event_name:18s} | {preview}", flush=True)
                        if event_name == "complete":
                            break
                        # Bail on first error so we see it cleanly.
                        if event_name == "error":
                            print("STOPPING on error event")
                            break
        except Exception as exc:
            print(f"STREAM EXCEPTION: {type(exc).__name__}: {exc}")
            raise

    print("-" * 70)
    print(f"Total events: {len(seen_events)}")
    print(f"Total time: {time.time() - started:.1f}s")
    print(f"Last event: {seen_events[-1] if seen_events else 'NONE'}")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(130)
