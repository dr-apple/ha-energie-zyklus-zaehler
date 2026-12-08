"""Time math for simulated loads.

A cycling load (fridge, freezer, compressor) alternates between an on-phase
(`watts` drawn) and an off-phase (0 W). The phase is a pure function of the
epoch time: the on-phase of every period starts at a multiple of the period
length. That keeps it stable across restarts, and the energy booked for any
time window can be computed exactly, independent of when the sensor ticks.
"""
from __future__ import annotations

from .const import CONF_OFF_MINUTES, CONF_ON_MINUTES, CONF_MODE, MODE_CYCLE


def cycle_params(data: dict) -> tuple[float, float] | None:
    """(on_seconds, off_seconds) for a cycling load, otherwise None."""
    if data.get(CONF_MODE) != MODE_CYCLE:
        return None
    on = float(data.get(CONF_ON_MINUTES, 0)) * 60
    off = float(data.get(CONF_OFF_MINUTES, 0)) * 60
    if on <= 0 or off <= 0:
        return None
    return on, off


def phase_on(data: dict, ts: float) -> bool:
    """True when the load draws power at epoch time `ts`."""
    params = cycle_params(data)
    if params is None:
        return True
    on, off = params
    return ts % (on + off) < on


def on_seconds(data: dict, start: float, end: float) -> float:
    """Seconds within [start, end) during which the load is in its on-phase."""
    params = cycle_params(data)
    if params is None:
        return max(0.0, end - start)
    on, off = params
    period = on + off

    def upto(t: float) -> float:
        k, r = divmod(t, period)
        return k * on + min(r, on)

    return max(0.0, upto(end) - upto(start))


def next_boundary(data: dict, ts: float) -> float | None:
    """Epoch time of the next on/off switch after `ts`, or None if not cycling."""
    params = cycle_params(data)
    if params is None:
        return None
    on, off = params
    period = on + off
    r = ts % period
    return ts + (on - r) if r < on else ts + (period - r)
