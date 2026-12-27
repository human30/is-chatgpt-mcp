"""Account-wide observations, not estimates from tokens or a billing receipt."""

from __future__ import annotations

from typing import Any


def compare(
    before: dict[str, Any], after: dict[str, Any], overlap: bool = False
) -> dict[str, Any]:
    result: dict[str, Any] = {}
    first, last = before.get("rateLimits"), after.get("rateLimits")
    if (not isinstance(first, dict) or not isinstance(last, dict)
            or before.get("accountId") != after.get("accountId")
            or first.get("limitId") != last.get("limitId")):
        return {"status": "unavailable"}
    for name in ("primary", "secondary"):
        a, b = first.get(name) or {}, last.get(name) or {}
        if not isinstance(a, dict) or not isinstance(b, dict):
            continue
        start, end = a.get("usedPercent"), b.get("usedPercent")
        if not all(type(p) in (int, float) and 0 <= p <= 100 for p in (start, end)):
            continue
        changed = any(a.get(k) != b.get(k) for k in ("resetsAt", "windowDurationMins"))
        status = "observed" if end != start else "unchanged"
        if changed or end < start:
            status = "window_changed"
        elif overlap:
            status = "overlap"
        result[name] = {
            "minutes": b.get("windowDurationMins"),
            "resets_at": b.get("resetsAt"),
            "before_percent": start,
            "after_percent": end,
            "delta_pp": None if status in ("window_changed", "overlap") else round(end - start, 6),
            "status": status,
        }
    return result or {"status": "unavailable"}
