"""Put a reading on a threshold's scale. Shared by the kill-fact monitor and the thesis numbers view."""

from __future__ import annotations


def normalise(v: float, unit: str | None, threshold: float | None) -> tuple[float, str | None]:
    """Put a news-extracted number on the falsifier's scale: '$70bn' -> 7e10, '75%' -> 0.75."""
    from rejo.truth.checks import canonical_value

    u = (unit or "").lower()
    v2 = canonical_value(v, unit)
    note = None
    if "%" in u or "percent" in u or "pct" in u:
        v2, note = v2 / 100, "percent → fraction"
    if threshold is not None and u != "ratio":  # rejo's own ratios are already fractions (+379% is 3.79)
        if abs(threshold) <= 1.5 and 1.5 < abs(v2) <= 1000:
            v2, note = v2 / 100, "read as a percent"
        elif abs(threshold) >= 1e6 and 0 < abs(v2) < 1e5:
            for scale, word in ((1e9, "billions"), (1e6, "millions"), (1e12, "trillions")):
                if 1e-2 <= abs(threshold) / (abs(v2) * scale) <= 1e2:
                    v2, note = v2 * scale, f"scale assumed: {word}"
                    break
    return v2, note
