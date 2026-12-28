"""The whole way, on real gauges. The first time, this downloads the river map of Europe (68 MB)."""

import numpy as np
import pandas as pd
import pytest

import regauge as rg

pytestmark = pytest.mark.network


def test_a_real_gauge_with_two_hidden_years():
    # The Meuse at Amay in Belgium. The next gauge downstream is a Dutch one.
    record = rg.complete("be_wal:7132", 2010, 2014, hide=(2012, 2013), progress=False)
    assert record.gauge == "be_wal:7132"
    assert record.test["days"] > 700
    assert record.test["error"] < 10
    assert record.test["inside"] > 70
    measured = record.days[record.days.kind == "measured"]
    assert measured.index.year.isin([2010, 2011, 2014]).all()
    assert (record.helpers.days > 0).any()


def test_a_place_on_a_real_river_without_a_gauge():
    # The Rhine in Basel, as if nobody knew the gauge there. It measured 1,007 m³/s on average.
    left_out = ["ch_foen:2289"]
    record = rg.at(47.56, 7.59, 2011, 2012, area_km2=35_900, leave_out=left_out, progress=False)
    assert record.days.flow.notna().all()
    assert record.days.flow.mean() == pytest.approx(1_007, rel=0.1)
    assert (record.days.low <= record.days.flow).all()
    assert "ch_foen:2289" not in set(record.helpers.gauge)
    assert np.isfinite(record.error)
    assert record.days.index[0] == pd.Timestamp("2011-01-01")
