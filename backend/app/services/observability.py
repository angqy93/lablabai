"""M4: structured logging helpers.

`signal_dropped()` records every place an extracted signal is filtered
out of the brief pipeline so an investor asking "why isn't X mentioned"
can audit the cause. Today there are 3 reasons in flight:
  - missing_signal_id     signal dict came back without sig_xxx id
  - persist_invalid_shape lens/sig was not a dict in extracted_signals
  - missing_company_ref   exposure references a company we can't resolve

All emit at logger.info() via the standard logger, structured via the
`extra=` dict so log aggregators (Sentry, Datadog) can index them.
"""
from __future__ import annotations

import logging

_logger = logging.getLogger("constraintalpha.signal_drop")


def signal_dropped(
    *,
    reason: str,
    signal_id: str | None = None,
    scan_id: int | None = None,
    company: str | None = None,
    detail: str | None = None,
) -> None:
    """Emit a structured signal-drop event. Cheap — never raises."""
    _logger.info(
        "signal_drop reason=%s scan_id=%s company=%s signal_id=%s detail=%s",
        reason,
        scan_id,
        company,
        signal_id,
        detail,
        extra={
            "event": "signal_drop",
            "reason": reason,
            "signal_id": signal_id,
            "scan_id": scan_id,
            "company": company,
            "detail": detail,
        },
    )
