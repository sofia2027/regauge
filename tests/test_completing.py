"""Completing a gauge, or a place without one, in a made-up world (see world.py)."""

import numpy as np
import pandas as pd
import pytest

import regauge as rg
from regauge import completing, finding, loading, tables

import world


class Agencies:
    """Stands in for loading.flows(), and remembers what was asked for."""

    def __init__(self, flows):
        self.flows, self.problems, self.asked = flows, {}, []

    def __call__(self, names, years, *, progress=True):
        years = sorted(years)
        self.asked.append((list(names), years))
        calendar = pd.date_range(f"{years[0]}-01-01", f"{years[-1]}-12-31", name="date")
        table = pd.DataFrame({n: self.flows[n] for n in names if n in self.flows}, index=calendar)
        table = table[calendar.year.isin(years)].reindex(calendar).dropna(axis=1, how="all")
        return table, {name: self.problems[name] for name in names if name in self.problems}

    @property
    def helpers(self):
        """Every gauge that was asked for after the first question."""
        return [name for names, _ in self.asked[1:] for name in names]


@pytest.fixture
def agencies(monkeypatch, river):
    """Gauge "here" missed twenty days in 2005 and closed at the end of 2008."""
    here = river.here[:"2008-12-31"].copy()
    here["2005-03-01":"2005-03-20"] = np.nan
    flows = {"one:here": here, "one:above": river.above, "one:below": river.below}
    agencies = Agencies(flows | {"one:close": river.other})
    monkeypatch.setattr(loading, "gauges", world.gauges)
    monkeypatch.setattr(loading, "flows", agencies)
    monkeypatch.setattr(finding.gl, "place", world.place)
    monkeypatch.setattr(finding.hs, "rivers", world.rivers)
    monkeypatch.setattr(tables, "today", lambda: pd.Timestamp("2011-12-31"))
    searches = finding.for_gauge, finding.for_place
    for search in searches:
        search.cache_clear()
    yield agencies
    for search in searches:
        search.cache_clear()


# --- a gauge ---


def test_the_holes_in_the_record_of_a_gauge(agencies, river):
    record = rg.complete("one:here")
    assert (record.gauge, record.name, record.unit) == ("one:here", "Here Mill", "m³/s")
    days = record.days
    assert (days.index[0], days.index[-1]) == (river.index[0], pd.Timestamp("2008-12-31"))
    assert days.kind.value_counts().to_dict() == {"measured": 3268, "estimated": 20}
    hole = days["2005-03-01":"2005-03-20"]
    assert (hole.flow / river.here[hole.index] - 1).abs().median() < 0.05


def test_who_helped_and_where_they_are(agencies):
    helpers = rg.complete("one:here").helpers.set_index("gauge")
    assert list(helpers) == ["name", "where", "drains_km2", "error", "days"]
    assert helpers["where"].to_dict() == {
        "one:above": "20 km upstream",
        "one:below": "30 km downstream",
        "one:close": "6.0 km away",
    }
    assert helpers.name["one:close"] == "Close Mill"


def test_the_years_since_a_gauge_closed(agencies, river):
    record = rg.complete("one:here", end="today")
    assert record.days.index[-1] == pd.Timestamp("2011-12-31")
    late = record.days["2009":"2011-12-20"]
    assert (late.kind == "estimated").all()
    assert (late.flow / river.here[late.index] - 1).abs().median() < 0.08


def test_a_hint_that_the_gauge_has_closed(agencies):
    text = str(rg.complete("one:here"))
    assert 'The gauge stopped on 2008-12-31. With end="today"' in text
    assert "The gauge stopped" not in str(rg.complete("one:here", end="2010"))


def test_a_gauge_with_nothing_missing_needs_no_helpers(agencies, monkeypatch):
    def search(gauge):
        raise AssertionError("There was no need to look for neighbours.")

    monkeypatch.setattr(finding, "for_gauge", search)
    record = rg.complete("one:above")
    assert (record.days.kind == "measured").all()
    assert len(agencies.asked) == 1
    assert "No day is missing." in str(record)


def test_known_years_can_be_hidden(agencies):
    record = rg.complete("one:here", hide=("2006", "2007"))
    assert record.test["days"] == 730
    assert record.test["error"] < 8


def test_helpers_of_your_own_choice(agencies, monkeypatch):
    monkeypatch.setattr(finding, "for_gauge", None)
    record = rg.complete("one:here", helpers=["one:close", "one:above"])
    assert agencies.helpers == ["one:close", "one:above"]
    assert set(record.helpers["where"]) == {"6.0 km away", "20 km away"}
    with pytest.raises(ValueError, match="no gauge 'one:cloze'"):
        rg.complete("one:here", helpers=["one:cloze"])


def test_gauges_that_must_not_help(agencies):
    record = rg.complete("one:here", leave_out=["one:above"])
    assert "one:above" not in agencies.helpers
    assert "one:above" not in set(record.helpers.gauge)
    rg.complete("one:here", leave_out="one:below")
    assert "one:below" not in agencies.asked[-1][0]


def test_only_the_years_that_are_needed_are_loaded(agencies, monkeypatch):
    monkeypatch.setattr(completing, "YEARS_TO_LEARN", 4)
    rg.complete("one:here")
    # The hole is in 2005, and the years around it are the best ones to learn from.
    assert agencies.asked[1][1] == [2003, 2004, 2005, 2006, 2007]
    agencies.asked.clear()
    # The gauge closed at the end of 2008. So 2008 is a good year to learn from as well.
    rg.complete("one:here", start="2001", end="2011")
    assert agencies.asked[1][1] == [2003, 2004, 2005, 2006, 2008, 2009, 2010, 2011]


def test_a_gauge_that_was_closed_at_the_time_is_not_asked(agencies, monkeypatch):
    table = world.gauges()
    table.loc["one:above", "closed"] = pd.Timestamp("2004-12-31")
    table.loc["one:close", "opened"] = pd.Timestamp("2005-03-02")
    monkeypatch.setattr(loading, "gauges", lambda: table)
    rg.complete("one:here")
    assert "one:above" not in agencies.helpers
    assert "one:close" in agencies.helpers


def test_no_more_gauges_are_loaded_than_it_takes(agencies, monkeypatch):
    monkeypatch.setattr(completing, "AT_A_TIME", 2)
    monkeypatch.setattr(completing, "ENOUGH", 2)
    rg.complete("one:here")
    # "two:here" and "one:side" have no flow, so two at a time it takes two times.
    assert [len(names) for names, _ in agencies.asked] == [1, 2, 2]


def test_a_gauge_whose_agency_does_not_answer(agencies):
    agencies.problems["one:here"] = "one did not answer (timeout)."
    with pytest.raises(RuntimeError, match="one did not answer"):
        rg.complete("one:here")


def test_a_helper_whose_agency_does_not_answer(agencies):
    agencies.problems["two:here"] = "two gives all its flows as one large file."
    agencies.problems["two:below"] = "two gives all its flows as one large file."
    record = rg.complete("one:here")
    assert record.days.flow.notna().all()
    assert "two gives all its flows as one large file." in str(record)
    # It said no once. That is enough.
    assert "two:below" not in agencies.helpers


def test_a_helper_that_gives_only_a_part(agencies):
    problem = "one did not give all of it (timeout)."
    agencies.problems["one:above"] = problem
    agencies.problems["one:side"] = problem
    record = rg.complete("one:here")
    # The part that is there helps.
    assert record.helpers.set_index("gauge").days["one:above"] > 0
    assert f"Only a part of one:above: {problem}" in record.notes
    assert f"Without one:side: {problem}" in record.notes


def test_a_gauge_without_any_flow(agencies):
    with pytest.raises(ValueError, match="no daily flow of 'one:side' .Side Mill.*water level"):
        rg.complete("one:side")


def test_a_gauge_that_does_not_exist(agencies):
    with pytest.raises(ValueError, match="Did you mean 'one:here'"):
        rg.complete("here")
    assert agencies.asked == []


def test_a_gauge_where_nobody_can_help(agencies):
    for name in ("one:above", "one:below", "one:close"):
        del agencies.flows[name]
    record = rg.complete("one:here")
    assert record.days.kind.value_counts().to_dict() == {"measured": 3268, "missing": 20}
    assert record.helpers.empty
    assert "20 days still empty" in str(record)


# --- a place without a gauge ---


def test_a_place_that_never_had_a_gauge(agencies, river):
    record = rg.at(0.0, 20 * world.KM, start="2003", end="2006")
    days = record.days
    assert (days.index[0], days.index[-1]) == (pd.Timestamp(2003, 1, 1), pd.Timestamp(2006, 12, 31))
    assert (days.kind == "estimated").all()
    assert ((days.low <= days.flow) & (days.flow <= days.high)).all()
    assert (record.gauge, record.unit) == ("", "m³/s")
    assert record.name == "0.0000, 0.1799 (drains 9,900 km²)"
    assert 10 < record.error < 50


def test_the_helpers_of_a_place(agencies):
    record = rg.at(0.0, 20 * world.KM, start="2003", end="2006")
    where = record.helpers.set_index("gauge")["where"]
    assert where["one:below"] == "10 km downstream"
    assert where["one:here"] == "20 km upstream"


def test_a_place_without_dates_gets_the_last_thirty_years(agencies):
    record = rg.at(0.0, 20 * world.KM)
    assert record.days.index[0] == pd.Timestamp("1982-01-01")
    assert record.days.index[-1] == pd.Timestamp("2011-12-31")
    # The made-up gauges only began in 2000.
    assert (record.days.kind[:"1999"] == "missing").all()


def test_a_place_right_at_a_gauge(agencies):
    record = rg.at(0.0, 20 * world.KM, start="2003", end="2006", area_km2=9_900)
    assert "measures right there" not in str(record)
    record = rg.at(0.0, 10.2 * world.KM, start="2003", end="2006")
    assert "one:below measures right there" in str(record)
    size = record.days.flow / agencies.flows["one:below"]
    assert size.median() == pytest.approx(0.99, abs=0.02)
    assert size.std() < 0.02


def test_a_canal_next_to_the_river_is_left_out(agencies):
    # The list of gauges doesn't tell, but there is far too little water in it for the river.
    agencies.flows["one:here"] = agencies.flows["one:here"] / 20
    record = rg.at(0.0, 20 * world.KM, start="2003", end="2006")
    assert set(record.helpers.gauge) == {"one:above", "one:below", "one:close"}
    assert len(record.notes) == 1
    assert "one:here" in record.notes[0] and "too little or too much water" in record.notes[0]


def test_nobody_is_left_out_where_the_map_is_wrong_about_everybody(agencies):
    del agencies.flows["one:close"]  # The map knows no flow there, so it always stays.
    agencies.flows = {name: flow / 50 for name, flow in agencies.flows.items()}
    record = rg.at(0.0, 20 * world.KM, start="2003", end="2006")
    assert (record.days.kind == "estimated").all()
    assert set(record.helpers.gauge) == {"one:above", "one:below", "one:here"}
    assert record.notes == []


def test_a_canal_is_left_out_where_the_map_is_wrong_about_everybody(agencies):
    # In a dry country the map has too much water in every river, but a canal has even less.
    del agencies.flows["one:close"]
    agencies.flows = {name: flow / 50 for name, flow in agencies.flows.items()}
    agencies.flows["one:here"] = agencies.flows["one:here"] / 20
    record = rg.at(0.0, 20 * world.KM, start="2003", end="2006")
    assert set(record.helpers.gauge) == {"one:above", "one:below"}
    assert "one:here" in record.notes[0]


def test_a_canal_is_left_out_where_the_map_knows_no_flow(agencies, monkeypatch):
    # Where a river splits, the map doesn't know how the water is divided.
    whole = finding.for_place

    def split(*place):
        here, helpers = whole(*place)
        return here, helpers.assign(usual=np.nan)

    monkeypatch.setattr(finding, "for_place", split)
    agencies.flows["one:here"] = agencies.flows["one:here"] / 20
    record = rg.at(0.0, 20 * world.KM, start="2003", end="2006")
    assert set(record.helpers.gauge) == {"one:above", "one:below", "one:close"}
    assert "one:here" in record.notes[0]


def test_a_river_that_is_always_dry(agencies):
    agencies.flows = {name: flow * 0 for name, flow in agencies.flows.items()}
    record = rg.at(0.0, 20 * world.KM, start="2003", end="2006")
    assert (record.days.flow == 0).all()


def test_a_place_far_from_any_river(agencies):
    with pytest.raises(ValueError, match="not on a river"):
        rg.at(2.0, 0.5)


def test_a_place_next_to_a_larger_river(agencies):
    record = rg.at(3 * world.KM, 10 * world.KM, start="2003", end="2006")
    assert "say area_km2=10000." in str(record)


def test_a_place_where_nobody_measures(agencies, monkeypatch):
    far = world.gauges().assign(latitude=50.0)
    monkeypatch.setattr(loading, "gauges", lambda: far)
    record = rg.at(0.0, 20 * world.KM, start="2003", end="2006")
    assert agencies.asked == []
    assert (record.days.kind == "missing").all()
    assert "1,461 days still empty, because no gauge can help there" in str(record)
    assert record.helpers.empty


def test_a_place_with_the_end_before_the_start(agencies):
    with pytest.raises(ValueError, match="before the end"):
        rg.at(0.0, 20 * world.KM, start="2006", end="2005")


# --- credit ---


def test_what_to_cite(capsys):
    assert rg.citation() is None
    text = capsys.readouterr().out
    assert "HydroRIVERS" in text and "gaugelink" in text and "RivRetrieve" in text
    assert f"regauge {rg.__version__}. https://github.com/sofia2027/regauge" in text


def test_which_agencies_to_credit(agencies, monkeypatch, capsys):
    monkeypatch.setattr(loading, "agency", {"one": "Agency of One"}.get)
    rg.citation(rg.complete("one:here"))
    assert "Agency of One (one)" in capsys.readouterr().out
