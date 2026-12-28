"""The numbers behind an estimate, on a made-up river where the truth is known."""

import warnings

import numpy as np
import pandas as pd
import pytest

from regauge import estimating
from regauge.estimating import borrow, rebuild

from conftest import make_river

HELPERS = ["above", "below", "other"]


def between(river, first, last):
    """True on the days from first to last."""
    return np.asarray((river.index >= first) & (river.index <= last))


def without(flows, days):
    """The same flows, but nobody measured on these days."""
    flows = flows.copy()
    flows[days] = np.nan
    return flows


def off(estimate, river, days):
    """How far off the estimate typically is, as a share of the flow."""
    return (estimate.days.flow[days] / river.here[days] - 1).abs().median()


# --- rebuild: the gauge has a record of its own ---


def test_hidden_years_come_back(river):
    hidden = between(river, "2005-01-01", "2006-12-31")
    done = rebuild(river.here, river[HELPERS], hidden)
    assert done.days.flow[hidden].notna().all()
    assert off(done, river, hidden) < 0.06


def test_only_the_wanted_days_are_estimated(river):
    hidden = between(river, "2005-01-01", "2006-12-31")
    done = rebuild(river.here, river[HELPERS], hidden)
    assert done.days.index.equals(river.index)
    assert list(done.days) == ["flow", "low", "high", "error"]
    assert done.days[~hidden].isna().all(axis=None)


def test_the_hidden_values_cannot_leak_into_the_estimate(river):
    hidden = between(river, "2005-01-01", "2006-12-31")
    done = rebuild(river.here, river[HELPERS], hidden)
    nonsense = river.here.where(~hidden, 1e6)
    again = rebuild(nonsense, river[HELPERS], hidden)
    pd.testing.assert_frame_equal(done.days, again.days)


def test_the_time_that_the_water_needs_is_found(river):
    hidden = between(river, "2005-01-01", "2006-12-31")
    late = river[["above"]].shift(3)
    done = rebuild(river.here, late, hidden)
    assert off(done, river, hidden) < 0.07


def test_the_season_counts(river):
    # Snow: here it melts a month later than at the other gauge.
    season = 2 * np.pi * river.index.day_of_year / 365.25
    river["here"] = river.above * np.exp(0.8 * np.sin(season))
    hidden = between(river, "2005-01-01", "2006-12-31")
    done = rebuild(river.here, river[["above"]], hidden)
    assert off(done, river, hidden) < 0.03


def test_the_range_holds_the_real_flow_on_nine_of_ten_days():
    inside = []
    for seed in range(6):
        river = make_river(seed=seed)
        hidden = between(river, "2005-01-01", "2007-12-31")
        days = rebuild(river.here, river[HELPERS], hidden).days[hidden]
        real = river.here[hidden]
        inside.append(((days.low <= real) & (real <= days.high)).mean())
    assert 0.85 <= np.mean(inside) <= 0.95


def test_the_error_that_it_expects_is_the_real_one(river):
    hidden = between(river, "2005-01-01", "2006-12-31")
    done = rebuild(river.here, river[HELPERS], hidden)
    real = off(done, river, hidden)
    assert done.days.error.median() == pytest.approx(real, rel=0.35)


def test_a_day_that_no_helper_measured_stays_empty(river):
    hidden = between(river, "2005-01-01", "2006-12-31")
    nobody = between(river, "2005-06-01", "2005-06-30")
    done = rebuild(river.here, without(river[HELPERS], nobody), hidden)
    # The water of the last days passes the gauge downstream when it measures again.
    assert done.days.flow["2005-06-05":"2005-06-26"].isna().all()
    around = between(river, "2005-05-27", "2005-07-04")
    assert done.days.flow[hidden & ~around].notna().all()


def test_every_day_uses_the_gauges_that_measured_on_it(river):
    hidden = between(river, "2005-01-01", "2006-12-31")
    helpers = pd.DataFrame(
        {
            "first": river.above.where(river.index < "2006-01-01"),
            "second": river.below.where(river.index >= "2002-01-01"),
        }
    )
    done = rebuild(river.here, helpers, hidden)
    assert done.days.flow[hidden].notna().all()
    assert done.helpers.days["second"] == hidden.sum()
    assert 360 <= done.helpers.days["first"] <= 365
    # Two gauges together know more than one.
    assert done.days.error["2005-06-01"] < done.days.error["2006-06-01"]


def test_a_better_gauge_that_stopped_does_not_leave_the_later_days_empty(river):
    hidden = between(river, "2005-01-01", "2011-12-31")
    helpers = pd.DataFrame(
        {"best": river.above.where(river.index < "2005-03-01"), "other": river.other}
    )
    done = rebuild(river.here, helpers, hidden)
    assert done.days.flow[hidden].notna().sum() >= hidden.sum() - 1
    assert done.helpers.days["other"] > 2000


def test_a_short_hole_is_joined_to_the_measured_days_around_it(river):
    single = np.zeros(len(river), bool)
    single[100:-100:40] = True
    long = between(river, "2005-01-01", "2006-12-31")
    short = rebuild(river.here, river[["other"]], single)
    whole = rebuild(river.here, river[["other"]], long)
    assert off(short, river, single) < 0.6 * off(whole, river, long)
    width = np.log(short.days.high / short.days.low).median()
    assert width < 0.8 * np.log(whole.days.high / whole.days.low).median()
    assert short.days.error.median() < 0.6 * whole.days.error.median()


def test_far_from_the_measured_years_it_is_less_sure():
    river = make_river(years=30)
    hidden = np.asarray(river.index >= "2008-01-01")
    days = rebuild(river.here, river[HELPERS], hidden).days
    assert days.error["2029-06-01"] > 1.2 * days.error["2008-06-01"]
    assert days.error["2029-06-01"] < 1.5 * days.error["2008-06-01"]


def test_a_short_record_is_less_sure(river, monkeypatch):
    # Two years don't show everything that a river can do, so the tests on them look too good.
    def error(first):
        part = river[first:]
        return rebuild(part.here, part[HELPERS], part.index >= "2010-01-01").days.error.median()

    two_years, ten_years = error("2008"), error("2000")
    monkeypatch.setattr(estimating, "SHORT", 0)
    assert two_years / error("2008") == pytest.approx(1.22, abs=0.01)
    assert ten_years / error("2000") == pytest.approx(1.01, abs=0.01)


def test_two_years_in_common_are_needed(river):
    hidden = between(river, "2005-01-01", "2011-12-31")
    short = without(river[["above"]], river.index < "2003-06-01")
    done = rebuild(river.here, short, hidden)
    assert done.days.flow.isna().all()
    assert done.helpers.days["above"] == 0


def test_a_gauge_that_does_not_help_is_not_used(river):
    hidden = between(river, "2005-01-01", "2006-12-31")
    helpers = river[["above"]].assign(noise=np.random.default_rng(0).lognormal(size=len(river)))
    done = rebuild(river.here, helpers, hidden)
    assert done.helpers.days.to_dict() == {"above": hidden.sum(), "noise": 0}
    assert done.helpers.error["above"] < done.helpers.error["noise"]


def test_floods_are_not_flattened(river):
    hidden = between(river, "2005-01-01", "2008-12-31")
    done = rebuild(river.here, river[["other"]], hidden)
    made, real = np.log(done.days.flow[hidden]), np.log(river.here[hidden])
    assert made.std() == pytest.approx(real.std(), rel=0.15)


def test_a_river_that_falls_dry(river):
    dry = river.index.month.isin([7, 8, 9])
    river[dry] = 0.0
    hidden = between(river, "2005-01-01", "2006-12-31")
    done = rebuild(river.here, river[HELPERS], hidden).days[hidden]
    summer = done[done.index.month == 8]
    assert (summer.flow < 0.1).all()
    assert (done.low >= 0).all()
    assert (done.low <= done.flow).all() and (done.flow <= done.high).all()


def test_backwards_flow_is_left_out_of_the_learning(river):
    hidden = between(river, "2005-01-01", "2006-12-31")
    tide = river.here.copy()
    tide.iloc[50:60] = -5.0
    done = rebuild(tide, river[HELPERS], hidden)
    assert off(done, river, hidden) < 0.06


@pytest.mark.parametrize("value", [np.nan, 0.0, 7.0, -1.0])
def test_helpers_that_say_nothing(river, value):
    hidden = between(river, "2005-01-01", "2006-12-31")
    helpers = pd.DataFrame({"flat": value}, index=river.index, dtype=float)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        done = rebuild(river.here, helpers, hidden)
    assert done.days.flow.isna().all()
    assert done.helpers.days["flat"] == 0


def test_a_gauge_that_never_measured_anything_but_zero(river):
    hidden = between(river, "2005-01-01", "2006-12-31")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        done = rebuild(river.here * 0, river[HELPERS], hidden)
    assert done.days.flow.isna().all()


def test_without_any_helper(river):
    hidden = between(river, "2005-01-01", "2006-12-31")
    done = rebuild(river.here, river[[]], hidden)
    assert done.days.flow.isna().all()
    assert done.helpers.empty


# --- borrow: the place has no record at all ---


def test_a_place_without_a_record_gets_the_flow_of_its_neighbours_by_size(river):
    everything = np.ones(len(river), bool)
    sizes = pd.Series({"above": 1 / 0.6, "below": 1 / 2.5})
    done = borrow(
        river[["above", "below"]], sizes, pd.Series({"above": 0.3, "below": 0.3}), everything
    )
    assert off(done, river, everything) < 0.25
    assert done.days.flow.mean() == pytest.approx(river.here.mean(), rel=0.1)


def test_the_gauge_that_is_trusted_more_counts_more(river):
    everything = np.ones(len(river), bool)
    flows = pd.DataFrame({"a": 1.0, "b": 4.0}, index=river.index)
    done = borrow(
        flows, pd.Series({"a": 1.0, "b": 1.0}), pd.Series({"a": 0.2, "b": 0.4}), everything
    )
    # Weights 1/0.2² and 1/0.4², so four to one.
    assert done.days.flow.iloc[0] == pytest.approx((4 * 1 + 1 * 4) / 5)


def test_the_next_gauge_steps_in_when_a_better_one_did_not_measure(river):
    everything = np.ones(len(river), bool)
    names = list("abcde")
    flows = pd.DataFrame({name: float(i + 1) for i, name in enumerate(names)}, index=river.index)
    flows.loc["2005-01-01":"2005-12-31", "a"] = np.nan
    trust = pd.Series([0.2, 0.3, 0.3, 0.3, 0.3], index=names)
    done = borrow(flows, pd.Series(1.0, index=names), trust, everything)
    assert done.helpers.days.to_dict() == {
        "a": len(river) - 365,
        "b": len(river),
        "c": len(river),
        "d": len(river),
        "e": 365,
    }
    assert done.days.flow["2005-06-01"] == pytest.approx((2 + 3 + 4 + 5) / 4)


def test_neighbours_that_disagree_make_the_estimate_less_sure(river):
    everything = np.ones(len(river), bool)
    names, trust = ["above", "below"], pd.Series({"above": 0.3, "below": 0.3})
    agree = borrow(river[names], pd.Series({"above": 1.67, "below": 0.4}), trust, everything)
    disagree = borrow(river[names], pd.Series({"above": 1.67, "below": 1.2}), trust, everything)
    assert disagree.days.error.median() > 1.5 * agree.days.error.median()
    width = [np.log(d.days.high / d.days.low).median() for d in (agree, disagree)]
    assert width[1] > 1.5 * width[0]


def test_one_neighbour_alone_cannot_disagree_so_it_is_not_trusted_blindly(river):
    everything = np.ones(len(river), bool)
    done = borrow(
        river[["above"]], pd.Series({"above": 1.67}), pd.Series({"above": 0.3}), everything
    )
    assert done.days.error.median() > 0.2


def test_a_place_on_a_day_without_any_neighbour_stays_empty(river):
    everything = np.ones(len(river), bool)
    gone = between(river, "2005-06-01", "2005-06-30")
    above = without(river[["above"]], gone)
    done = borrow(above, pd.Series({"above": 1.67}), pd.Series({"above": 0.3}), everything)
    assert done.days.flow[gone].isna().all()
    assert done.days.flow[~gone].notna().all()
    days = done.days[~gone]
    assert (days.low <= days.flow).all() and (days.flow <= days.high).all()
