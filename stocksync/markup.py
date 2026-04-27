"""Per-store markup math.

Pure functions only. ``markup_pct`` is a decimal: 0.0 = pass-through,
0.35 = +35%. Result is rounded to 2 decimal places.
"""
from __future__ import annotations


def apply(price: float, markup_pct: float) -> float:
    return round(price * (1.0 + markup_pct), 2)
