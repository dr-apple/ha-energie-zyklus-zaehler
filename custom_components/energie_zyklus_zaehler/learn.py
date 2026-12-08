"""Derive a cycling load (on/off with a wattage) from a recorded power history.

The user plugs a power-metered plug into the device (e.g. a fridge) for a
while. The recorded power sensor history is turned into the three numbers the
cycle simulation needs: the wattage while running, the run length and the
pause length. Pure logic, no Home Assistant imports, so it can be tested alone.
"""
from __future__ import annotations

from statistics import median


def derive_cycle(
    samples: list[tuple[float, float]],
    end: float,
    threshold_w: float,
) -> dict | None:
    """Return {"watts", "on_minutes", "off_minutes", "cycles"} or None.

    samples: (epoch seconds, watts) in ascending order. Each value holds until
             the next sample. The first sample's value applies from the start
             of the window.
    end:     epoch seconds where the window ends (the last value holds until then).
    threshold_w: readings above this count as "running".

    Only complete runs count: the first and last run of the window are cut
    off by the window edges, so they are dropped. At least two complete run
    periods are required, otherwise None is returned.
    """
    if len(samples) < 2:
        return None

    # Merge consecutive intervals with the same on/off state into runs.
    # A run is [is_on, start, stop, energy_ws] where energy_ws is the sum of
    # watts * seconds, so the average wattage is energy_ws / seconds.
    runs: list[list] = []
    bounds = [s[0] for s in samples[1:]] + [end]
    for (t0, watts), t1 in zip(samples, bounds):
        if t1 <= t0:
            continue
        is_on = watts > threshold_w
        if runs and runs[-1][0] == is_on:
            runs[-1][2] = t1
            runs[-1][3] += watts * (t1 - t0)
        else:
            runs.append([is_on, t0, t1, watts * (t1 - t0)])

    complete = runs[1:-1]
    on_runs = [r for r in complete if r[0]]
    off_runs = [r for r in complete if not r[0]]
    if len(on_runs) < 2 or not off_runs:
        return None

    on_seconds = [r[2] - r[1] for r in on_runs]
    off_seconds = [r[2] - r[1] for r in off_runs]
    on_time = sum(on_seconds)
    watts = sum(r[3] for r in on_runs) / on_time

    return {
        "watts": round(watts, 1),
        "on_minutes": round(median(on_seconds) / 60, 1),
        "off_minutes": round(median(off_seconds) / 60, 1),
        "cycles": len(on_runs),
    }
