"""Completing a record with the help of your own tables."""

import numpy as np
import pandas as pd
import pytest

import regauge as rg

HELPERS = ["above", "below", "other"]


@pytest.fixture
def broken(river):
    """The gauge missed some days in 2005 and stopped in 2009."""
    flow = river.here.copy()
    flow["2005-03-01":"2005-03-20"] = np.nan
    return flow[:"2008-12-31"]


def test_holes_are_filled_and_marked(river, broken):
    record = rg.fill(broken, river[HELPERS])
    days = record.days
    assert list(days) == ["flow", "kind", "low", "high"]
    assert (days.index[0], days.index[-1]) == (broken.index[0], broken.index[-1])
    assert days.flow.notna().all()
    assert days.kind.value_counts().to_dict() == {"measured": len(broken) - 20, "estimated": 20}
    assert (days.kind["2005-03-01":"2005-03-20"] == "estimated").all()


def test_measured_values_are_never_changed(river, broken):
    days = rg.fill(broken, river[HELPERS]).days
    measured = days[days.kind == "measured"]
    same = {"check_names": False, "check_freq": False, "check_exact": True}
    pd.testing.assert_series_equal(measured.flow, broken.dropna(), **same)
    assert measured[["low", "high"]].isna().all(axis=None)
    estimated = days[days.kind == "estimated"]
    assert (estimated.low <= estimated.flow).all() and (estimated.flow <= estimated.high).all()


def test_the_years_after_the_gauge_stopped(river, broken):
    record = rg.fill(broken, river[HELPERS], end="2010-06-30")
    days = record.days
    assert days.index[-1] == pd.Timestamp("2010-06-30")
    late = days["2009-01-01":]
    assert (late.kind == "estimated").all()
    assert (late.flow / river.here[late.index] - 1).abs().median() < 0.06


def test_the_years_before_the_gauge_opened(river):
    record = rg.fill(river.here["2004-01-01":], river[HELPERS], start="2003")
    assert record.days.index[0] == pd.Timestamp("2003-01-01")
    assert (record.days.kind[:"2003-12-31"] == "estimated").all()


def test_a_part_of_the_record(river, broken):
    record = rg.fill(broken, river[HELPERS], start="2005-03", end="2005-04")
    assert len(record.days) == 61
    # It has still learned from the whole record: March alone would not be enough.
    assert (record.days.kind == "estimated").sum() == 20


def test_days_without_any_helper_stay_empty(river, broken):
    helpers = river[HELPERS].copy()
    helpers["2005-03-01":"2005-03-31"] = np.nan
    record = rg.fill(broken, helpers)
    kinds = record.days.kind["2005-03-01":"2005-03-20"]
    assert set(kinds["2005-03-06":"2005-03-20"]) == {"missing"}
    assert record.days.flow["2005-03-06":"2005-03-20"].isna().all()


def test_known_years_can_be_hidden_to_see_how_good_it_is(river, broken):
    record = rg.fill(broken, river[HELPERS], hide=("2006", "2007"))
    hidden = record.days["2006":"2007"]
    assert (hidden.kind == "estimated").all()
    pd.testing.assert_series_equal(
        hidden.real, broken["2006":"2007"], check_names=False, check_freq=False
    )
    assert record.days.real.count() == 730
    off = (hidden.flow / hidden.real - 1).abs().median() * 100
    assert record.test["days"] == 730
    assert record.test["error"] == pytest.approx(off, abs=0.1)
    inside = ((hidden.low <= hidden.real) & (hidden.real <= hidden.high)).mean() * 100
    assert record.test["inside"] == pytest.approx(inside, abs=0.1)


def test_without_hiding_there_is_nothing_to_test(river, broken):
    assert rg.fill(broken, river[HELPERS]).test is None


def test_hiding_days_that_were_never_measured(river, broken):
    with pytest.raises(ValueError, match="no measured days between 2010-01-01 and 2010-12-31"):
        rg.fill(broken, river[HELPERS], end="2011", hide=("2010", "2010"))


def test_a_record_without_holes(river):
    record = rg.fill(river.here, river[HELPERS])
    assert (record.days.kind == "measured").all()
    assert np.isnan(record.error)
    assert record.helpers.days.sum() == 0


def test_which_gauges_helped(river, broken):
    record = rg.fill(broken, river[HELPERS])
    assert list(record.helpers) == ["gauge", "error", "days"]
    assert set(record.helpers.gauge) == set(HELPERS)
    # The one that helped most comes first.
    assert record.helpers.days.is_monotonic_decreasing
    assert record.helpers.error.between(0, 100).all()


def test_a_gauge_does_not_help_itself(river, broken):
    # It is easy to give the whole table, but the hidden days are in there as well.
    record = rg.fill(broken, river[HELPERS].assign(here=broken), hide=2006)
    assert record.notes == ["Without here: that is the gauge itself."]
    assert "here" not in record.helpers.gauge.tolist()
    without = rg.fill(broken, river[HELPERS], hide=2006)
    pd.testing.assert_frame_equal(record.days, without.days)
    assert record.test == without.test


def test_a_second_record_of_the_same_gauge_helps(river, broken):
    # Another agency went on with it.
    record = rg.fill(broken, river[["here", "other"]], end=2009)
    assert record.notes == []
    assert (record.days.flow["2009"] / river.here["2009"] - 1).abs().max() < 0.05


def test_tables_from_files(river, broken, tmp_path):
    broken.to_csv(tmp_path / "mine.csv")
    river[HELPERS].to_csv(tmp_path / "helpers.csv")
    from_files = rg.fill(tmp_path / "mine.csv", str(tmp_path / "helpers.csv"))
    pd.testing.assert_frame_equal(from_files.days, rg.fill(broken, river[HELPERS]).days)


def test_the_tables_that_were_given_stay_as_they_are(river, broken):
    flow, helpers = broken.copy(), river[HELPERS].copy()
    rg.fill(flow, helpers, end="2010", hide=("2006", "2007"))
    pd.testing.assert_series_equal(flow, broken)
    pd.testing.assert_frame_equal(helpers, river[HELPERS])


def test_a_record_that_is_too_short_says_so(river):
    with pytest.raises(ValueError, match="only 365 measured days.*two years"):
        rg.fill(river.here["2005-01-01":"2005-12-31"], river[HELPERS], end="2007")


def test_two_years_are_enough_even_if_some_days_are_missing(river):
    # Rhineland-Palatinate publishes the last 729 days.
    record = rg.fill(river.here["2005-01-02":"2006-12-31"], river[HELPERS], end="2007")
    assert record.days.flow["2007"].notna().all()


def test_the_end_before_the_start(river, broken):
    with pytest.raises(ValueError, match="2006-01-01.*before.*2005-12-31"):
        rg.fill(broken, river[HELPERS], start="2006", end="2005")
