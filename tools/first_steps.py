"""Does a freshly installed regauge work? Run it in an empty environment, without the tests."""

from importlib.metadata import version

import numpy as np
import pandas as pd

import regauge as rg

assert rg.__version__ == version("regauge"), "update __version__ in __init__.py"

days = pd.date_range("2000-01-01", "2009-12-31", name="date")
flow = pd.Series(np.exp(np.random.default_rng(1).normal(size=len(days)).cumsum() / 20), days)
hole = flow.copy()
hole["2005"] = np.nan
record = rg.fill(hole, pd.DataFrame({"neighbour": flow * 2}))
print(record)
assert np.allclose(record.days.flow["2005"], flow["2005"], rtol=0.05)

assert len(rg.gauges()) > 60_000
waal = rg.gauges("nl_rws:tiel.waal")
print(waal.to_string())
assert waal.opened.tolist() == [1989]
rg.citation()
