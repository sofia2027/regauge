"""A made-up river, so that the tests need no internet."""

import numpy as np
import pandas as pd
import pytest


def wander(n, memory, step, rng):
    """Noise that remembers the day before, like the wetness of the land."""
    shocks = rng.normal(0, step * np.sqrt(1 - memory**2), n)
    out = np.empty(n)
    out[0] = shocks[0]
    for i in range(1, n):
        out[i] = memory * out[i - 1] + shocks[i]
    return out


def make_river(years=12, seed=1, start="2000-01-01"):
    """The daily flow in m³/s at four gauges.

    ``here`` is the gauge to complete. ``above`` measures the same water a day earlier and
    ``below`` measures it two days later, with side rivers added. ``other`` is on another river
    nearby, with the same weather but its own land.
    """
    days = pd.date_range(start, periods=round(years * 365.25), freq="D", name="date")
    rng = np.random.default_rng(seed)
    n = len(days) + 20
    season = 0.6 * np.sin(2 * np.pi * np.arange(n) / 365.25)
    water = 2 + season + wander(n, 0.98, 0.5, rng) + wander(n, 0.7, 0.35, rng)

    def gauge(size, later, own):
        log = np.roll(water, later) + wander(n, 0.8, own, rng)
        return size * np.exp(log[10:-10])

    flows = {
        "here": gauge(1.0, 0, 0.03),
        "above": gauge(0.6, -1, 0.06),
        "below": gauge(2.5, 2, 0.06),
        "other": gauge(1.5, 0, 0.35),
    }
    return pd.DataFrame(flows, index=days)


@pytest.fixture(scope="session")
def _river():
    return make_river()


@pytest.fixture
def river(_river):
    return _river.copy()
