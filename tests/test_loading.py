"""Gauges and flows from RivRetrieve. Its list of gauges is on the computer, the flows are not."""

import datetime as dt

import pandas as pd
import pytest

from regauge import loading, tables


@pytest.fixture
def rivretrieve():
    return pytest.importorskip("rivretrieve", reason="RivRetrieve needs Python 3.13")


def day(text):
    return pd.Timestamp(text)


# --- the list of gauges ---


def test_the_list_has_every_gauge_with_a_daily_flow(rivretrieve):
    gauges = loading.gauges()
    assert len(gauges) > 70_000
    assert gauges.index.is_unique
    tonawanda = gauges.loc["usgs_nwis:04216418"]
    assert "TONAWANDA" in tonawanda.station_name.upper()
    assert tonawanda.latitude == pytest.approx(42.86, abs=0.01)
    assert tonawanda.drainage_area_km2 == pytest.approx(199, abs=2)


def test_some_lists_say_when_a_gauge_was_open(rivretrieve):
    gauges = loading.gauges()
    british = gauges[gauges.provider_id == "uk_nrfa"]
    assert british.opened.notna().all()
    assert british.closed.notna().sum() > 300
    assert gauges.loc["fr_hubeau:K250601001"].closed == day("1984-01-01")
    assert pd.isna(gauges.loc["usgs_nwis:04216418"].opened)


# --- which flow ---


def test_only_flows_that_were_measured(rivretrieve):
    # This gauge also has a flow as it would be without the use of water. Nobody measured that.
    series = loading._series(rivretrieve, "uk_nrfa", ["39001"])
    assert list(series.product_id) == ["gdf"]
    # Four flows a day: the lowest, the highest, and two averages.
    series = loading._series(rivretrieve, "au_bom", ["410730"])
    assert list(series.product_id) == ["discharge_daily_mean_24hr"]


def test_no_flows_that_somebody_calculated(rivretrieve):
    every = rivretrieve.series(rivretrieve.find(provider="usgs_nwis", on_issue="ignore"))
    made_up = every.filter(every["description"].str.contains("Regression").fill_null(False))
    stations = made_up["station_id"].unique().to_list()[:20]
    assert stations
    series = loading._series(rivretrieve, "usgs_nwis", stations)
    assert not set(series.series_id) & set(made_up["series_id"])


def test_not_the_lowest_or_the_highest_flow_of_the_day(rivretrieve):
    # Peru lists three flows as one product and only their ids tell which is which.
    every = rivretrieve.series(rivretrieve.find(provider="pe_senamhi", on_issue="ignore"))
    station = every.filter(every["product_id"] == "phisis_daily_flow")["station_id"][0]
    series = loading._series(rivretrieve, "pe_senamhi", [station])
    names = dict(every.select("series_id", "published_id").rows())
    assert [names[one] for one in series.series_id] == ["current"]
    assert {names[one] for one in series.attrs["not_wanted"]} == {"minimum", "maximum"}


def test_a_flow_whose_kind_is_unknown_is_better_than_none(rivretrieve):
    sweden = loading.gauges().query("provider_id == 'se_smhi'").station_id.iloc[0]
    assert len(loading._series(rivretrieve, "se_smhi", [sweden])) == 1


# --- what to ask ---


def test_one_question_for_all_gauges_of_an_agency():
    asked = loading._questions("uk_nrfa", ["a", "b"], [1950, 1951, 2020], {})
    # Ten days more at both ends, because water takes some days to the next gauge.
    assert asked == [(["a", "b"], day("1949-12-22"), day("2021-01-10"))]


def test_agencies_that_take_long_are_asked_for_the_years_that_are_needed():
    asked = loading._questions("usgs_nwis", ["a", "b"], [1950, 1951, 1953, 2020], {})
    assert asked == [
        (["a", "b"], day("1949-12-22"), day("1954-01-10")),
        (["a", "b"], day("2019-12-22"), day("2021-01-10")),
    ]


def test_long_questions_are_asked_in_parts_so_that_the_bar_moves():
    asked = loading._questions("lt_lhmt", ["a"], [2001, 2002, 2003], {})
    assert [start for _, start, _ in asked] == [
        day(f"{year}-12-22") for year in (2000, 2001, 2002, 2003)
    ]
    assert asked[-1][2] == day("2004-01-10")


def test_nobody_is_asked_for_the_future(monkeypatch):
    monkeypatch.setattr(tables, "today", lambda: day("2020-05-17"))
    assert loading._questions("uk_nrfa", ["a"], [2020], {})[0][2] == day("2020-05-17")


def test_france_is_asked_for_fifty_years_at_a_time():
    asked = loading._questions("fr_hubeau", ["a", "b"], [1950, 2020], {})
    assert asked == [
        (["a", "b"], day("1949-12-22"), day("1999-12-21")),
        (["a", "b"], day("1999-12-22"), day("2021-01-10")),
    ]


def test_years_in_which_a_gauge_was_not_open_are_not_asked_for():
    dates = {
        "a": (day("2001-07-01"), day("2004-03-01")),
        "b": (day("1960-01-01"), day("1970-01-01")),
    }
    asked = loading._questions("fr_hubeau", ["a", "b"], [1990, 2020], dates)
    # A year more at both ends, in case the list is not exact.
    assert asked == [(["a"], day("2000-07-01"), day("2005-03-01"))]
    assert loading._questions("fr_hubeau", ["b"], [1990, 2020], dates) == []


# --- what comes back ---


def answer(polars, rows):
    names = ["station_id", "product_id", "series_id", "time", "value", "unit"]
    return polars.DataFrame(rows, schema=names, orient="row")


def test_the_day_is_the_one_at_the_gauge():
    polars = pytest.importorskip("polars")
    rows = [
        # Midnight in Switzerland, in Argentina, and nine in the morning in England.
        ("swiss", "mean", "x", dt.datetime(2019, 12, 31, 23), 1.0, "m3/s"),
        ("swiss", "mean", "x", dt.datetime(2020, 6, 30, 22), 2.0, "m3/s"),
        ("argentine", "mean", "x", dt.datetime(2020, 1, 1, 3), 3.0, "m3/s"),
        ("english", "mean", "x", dt.datetime(2020, 1, 1, 9), 4.0, "m3/s"),
    ]
    wanted = {("swiss", "mean"), ("argentine", "mean"), ("english", "mean")}
    flows = loading._by_gauge("some", answer(polars, rows), wanted)
    assert flows["some:swiss"].index.tolist() == [day("2020-01-01"), day("2020-07-01")]
    assert flows["some:argentine"].index.tolist() == [day("2020-01-01")]
    assert flows["some:english"].index.tolist() == [day("2020-01-01")]


def test_only_what_was_wanted_and_the_longest_of_it():
    polars = pytest.importorskip("polars")
    days = [dt.datetime(2020, 1, 1) + dt.timedelta(days=i) for i in range(5)]
    rows = [("a", "mean", "short", day, 1.0, "m3/s") for day in days[:2]]
    rows += [("a", "mean", "long", day, 2.0, "m3/s") for day in days[1:]]
    rows += [("a", "mean", "empty", day, None, "m3/s") for day in days]
    rows += [("a", "highest", "max", day, 7.0, "m3/s") for day in days]
    rows += [("b", "mean", "feet", day, 9.0, "ft3/s") for day in days]
    flows = loading._by_gauge("some", answer(polars, rows), {("a", "mean"), ("b", "mean")})
    assert list(flows) == ["some:a"]
    assert flows["some:a"].tolist() == [2.0] * 4


def test_an_answer_without_anything_that_was_wanted():
    polars = pytest.importorskip("polars")
    day = dt.datetime(2020, 1, 1)
    highest, empty = (
        [("a", "highest", "x", day, 1.0, "m3/s")],
        [("a", "mean", "x", day, None, "m3/s")],
    )
    assert loading._by_gauge("some", answer(polars, highest), {("a", "mean")}) == {}
    assert loading._by_gauge("some", answer(polars, empty), {("a", "mean")}) == {}


def test_a_record_that_is_published_in_pieces():
    polars = pytest.importorskip("polars")
    days = [dt.datetime(2020, 1, 1) + dt.timedelta(days=i) for i in range(20)]
    rows = [("a", "mean", "long", day, float(i), "m3/s") for i, day in enumerate(days[:12])]
    # The new instrument says the same, but for one day.
    new = [(i, day, 9.9 if i == 8 else float(i)) for i, day in enumerate(days) if 7 <= i < 17]
    rows += [("a", "mean", "new", day, flow, "m3/s") for i, day, flow in new]
    rows += [("a", "mean", "after a break", day, 5.0, "m3/s") for day in days[18:]]
    canal = [(day, 1.1 * i) for i, day in enumerate(days) if 9 <= i < 18]
    rows += [("a", "mean", "with a canal", day, flow, "m3/s") for day, flow in canal]
    rows += [("dry", "mean", "one", day, 0.0, "m3/s") for day in days[:9]]
    rows += [("dry", "mean", "two", day, 0.0, "m3/s") for day in days[5:]]
    flows = loading._by_gauge("some", answer(polars, rows), {("a", "mean"), ("dry", "mean")})
    assert flows["some:a"].index.is_monotonic_increasing
    assert flows["some:a"].tolist() == [*map(float, range(17)), 5.0, 5.0]
    assert len(flows["some:dry"]) == 20


def test_values_that_nobody_checked_only_fill_the_gaps():
    # Brazil publishes both, and the checked values end some years ago.
    polars = pytest.importorskip("polars")
    raw, checked = "discharge_daily_mean_bruto", "discharge_daily_mean_consistido"
    days = [dt.datetime(2020, 1, 1) + dt.timedelta(days=i) for i in range(9)]
    rows = [("a", raw, "raw", day, 99.0 if i == 2 else 3.0, "m3/s") for i, day in enumerate(days)]
    rows += [("a", checked, "checked", day, 3.0, "m3/s") for day in days[:5]]
    flows = loading._by_gauge("some", answer(polars, rows), {("a", raw), ("a", checked)})
    assert flows["some:a"].tolist() == [3.0] * 9


# --- loading ---


class Agency:
    """Stands in for the agencies, and remembers what it was asked."""

    def __init__(self, flows):
        self.flows, self.asked = flows, []

    def __call__(self, provider, stations, start, end):
        self.asked.append((provider, tuple(stations), start, end))
        names = [f"{provider}:{station}" for station in stations]
        if provider == "broken":
            raise OSError("the line is dead")
        if provider == "large":
            return {}, dict.fromkeys(names, "large gives all its flows as one large file.")
        found = {name: self.flows[name][start:end] for name in names if name in self.flows}
        half = {name: "This is only a part." for name in names if name.endswith("half")}
        return found, half


@pytest.fixture
def agency(monkeypatch):
    days = pd.date_range("2000-01-01", "2009-12-31")
    names = ("one:a", "one:b", "one:half", "two:c")
    agency = Agency({name: pd.Series(1.0, days) for name in names})
    monkeypatch.setattr(loading, "_ask", agency)
    monkeypatch.setattr(loading, "_memory", {})
    monkeypatch.setattr(loading, "_dates", lambda provider, stations: {})
    return agency


def test_flows_of_several_agencies_in_one_table(agency):
    names = ["one:a", "two:c", "one:b", "one:nothing"]
    flows, problems = loading.flows(names, range(2005, 2011), progress=False)
    assert list(flows) == ["one:a", "two:c", "one:b"]
    assert flows.index.equals(pd.date_range("2005-01-01", "2010-12-31", name="date"))
    assert flows["one:a"].count() == 5 * 365 + 1
    assert problems == {}
    assert len(agency.asked) == 2


def test_a_flow_is_only_loaded_once(agency):
    names = ["one:a", "one:nothing"]
    loading.flows(names, range(2001, 2009), progress=False)
    again, _ = loading.flows(names, [2002], progress=False)
    assert again["one:a"].count() == 365
    assert len(agency.asked) == 1
    loading.flows([*names, "one:b"], [2002], progress=False)
    assert agency.asked[-1][1] == ("b",)
    more, _ = loading.flows(names, [2000, 2001], progress=False)
    assert len(agency.asked) == 3
    assert more["one:a"].count() == 366 + 365
    loading.flows(names, range(2000, 2009), progress=False)
    assert len(agency.asked) == 3


def test_an_agency_that_does_not_answer_does_not_stop_the_others(agency):
    names = ["broken:x", "large:y", "one:a"]
    flows, problems = loading.flows(names, [2005], progress=False)
    assert list(flows) == ["one:a"]
    assert set(problems) == {"broken:x", "large:y"}
    assert "the line is dead" in problems["broken:x"]
    assert "one large file" in problems["large:y"]
    # Next time it may answer.
    loading.flows(["broken:x"], [2005], progress=False)
    assert agency.asked[-1][0] == "broken"


def test_an_agency_that_fails_is_not_asked_for_the_other_years(agency, monkeypatch):
    monkeypatch.setitem(loading._YEARS_AT_ONCE, "broken", 1)
    _, problems = loading.flows(["broken:x", "broken:y"], range(1950, 2020), progress=False)
    assert set(problems) == {"broken:x", "broken:y"}
    # It works on four questions at a time.
    assert len(agency.asked) <= 4


def test_a_part_of_a_flow_is_not_taken_for_all_of_it(agency):
    names = ["one:half", "one:a"]
    flows, problems = loading.flows(names, [2005], progress=False)
    assert problems == {"one:half": "This is only a part."}
    assert list(flows) == names
    loading.flows(names, [2005], progress=False)
    assert agency.asked[-1][1] == ("half",)


def test_an_agency_that_wants_a_key(rivretrieve, monkeypatch):
    monkeypatch.delenv("NVE_API_KEY", raising=False)
    monkeypatch.chdir("/")
    flows, problems = loading._ask("no_nve", ["12.70.0"], day("2020-01-01"), day("2020-01-31"))
    assert flows == {}
    assert "NVE_API_KEY" in problems["no_nve:12.70.0"]


def test_an_agency_with_one_large_file(rivretrieve, monkeypatch, tmp_path):
    monkeypatch.setenv("RIVRETRIEVE_CACHE_DIR", str(tmp_path))
    flows, problems = loading._ask("ca_eccc", ["05OE001"], day("2020-01-01"), day("2020-01-31"))
    assert flows == {}
    assert 'rivretrieve.download("ca_eccc")' in problems["ca_eccc:05OE001"]


@pytest.mark.network
@pytest.mark.parametrize(
    "gauge, lowest, highest",
    [
        ("uk_nrfa:39001", 40, 120),  # the Thames at Kingston
        ("fr_hubeau:K418001010", 200, 500),  # the Loire at Gien
        ("usgs_nwis:04216418", 1, 10),  # Tonawanda Creek at Attica
        ("au_bom:410730", 0.5, 5),  # the Cotter at Gingera
        ("ch_foen:2289", 800, 1300),  # the Rhine at Basel
    ],
)
def test_real_flows(rivretrieve, monkeypatch, gauge, lowest, highest):
    monkeypatch.setattr(loading, "_memory", {})
    flows, problems = loading.flows([gauge], range(2008, 2019), progress=False)
    assert problems == {}
    assert flows[gauge].count() > 3650
    assert lowest < flows[gauge].mean() < highest
    assert flows[gauge].first_valid_index() == day("2008-01-01")


@pytest.mark.network
def test_the_first_day_of_a_period_is_there(rivretrieve):
    # The Swiss day begins the evening before, by the clock of the answer.
    flows, _ = loading._ask("ch_foen", ["2289"], day("2008-01-01"), day("2008-01-31"))
    assert flows["ch_foen:2289"].index.min() <= day("2008-01-01")


def test_the_name_of_an_agency(rivretrieve):
    assert loading.agency("uk_nrfa") == "UK Centre for Ecology & Hydrology"
