"""Gauges and flows from RivRetrieve. Its list of gauges is on the computer, the flows are not."""

import datetime as dt
from types import SimpleNamespace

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
    assert pd.isna(gauges.loc["ch_foen:2289"].opened)


def test_the_years_of_the_other_lists_are_in_our_own_table(rivretrieve):
    gauges = loading.gauges()
    assert gauges.loc["nl_rws:tiel.waal"].opened == day("1989-01-01")
    assert pd.isna(gauges.loc["nl_rws:tiel.waal"].closed)
    assert gauges.loc["nl_rws:wilhelminabrug"].closed == day("1983-12-31")
    american = gauges[gauges.provider_id == "usgs_nwis"]
    assert american.opened.notna().mean() > 0.99
    assert 0.3 < american.closed.notna().mean() < 0.8


def test_gauges_that_never_measured_a_flow_are_not_listed(rivretrieve):
    number = loading.gauges().provider_id.value_counts()
    # Of the 689 places in the Dutch list, nearly all only measure the water level.
    assert 25 < number["nl_rws"] < 50
    # The Australian list also has groundwater bores, and the Finnish one lakes.
    assert 5_000 < number["au_bom"] < 6_500
    assert 500 < number["fi_syke"] < 1_000
    # Bulgaria publishes the flow at eight in the morning, not the average of the day.
    assert "bg_nimh" not in number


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


def test_australia_is_asked_for_a_few_gauges_and_years_at_a_time():
    # With six gauges and sixty years, its service fails.
    stations = list("abcdef")
    questions = loading._questions("au_bom", stations, range(1960, 2021), {})
    assert len(questions) == 2
    assert questions[0][2] == questions[0][1] + pd.DateOffset(years=40) - pd.Timedelta(days=1)
    assert len(loading._questions("au_bom", stations, range(2000, 2021), {})) == 1
    assert len(loading._questions("au_bom", ["a"], range(1900, 2021), {})) == 1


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
    text = dict.fromkeys(("station_id", "product_id", "series_id"), polars.String)
    kinds = {**text, "time": polars.Datetime, "value": polars.Float64, "unit": polars.String}
    return polars.DataFrame(rows, schema=kinds, orient="row")


def test_the_day_is_the_one_at_the_gauge():
    polars = pytest.importorskip("polars")
    rows = [
        # Midnight in Switzerland, in Argentina, and nine in the morning in England.
        ("swiss", "mean", "x", dt.datetime(2019, 12, 31, 23), 1.0, "m3/s"),
        ("swiss", "mean", "x", dt.datetime(2020, 6, 30, 22), 2.0, "m3/s"),
        ("argentine", "mean", "x", dt.datetime(2020, 1, 1, 3), 3.0, "m3/s"),
        ("english", "mean", "x", dt.datetime(2020, 1, 1, 9), 4.0, "m3/s"),
        # The Dutch write noon, for the day around it.
        ("dutch", "mean", "x", dt.datetime(2020, 1, 1, 12), 5.0, "m3/s"),
        ("dutch", "mean", "x", dt.datetime(2020, 1, 2, 12), 6.0, "m3/s"),
        ("dutch", "mean", "x", dt.datetime(2020, 1, 3, 12), 7.0, "m3/s"),
    ]
    wanted = {(station, "mean") for station, *_ in rows}
    flows = loading._by_gauge("some", answer(polars, rows), wanted)
    assert flows["some:swiss"].index.tolist() == [day("2020-01-01"), day("2020-07-01")]
    assert flows["some:argentine"].index.tolist() == [day("2020-01-01")]
    assert flows["some:english"].index.tolist() == [day("2020-01-01")]
    assert flows["some:dutch"].index.tolist() == [day(f"2020-01-0{i}") for i in (1, 2, 3)]
    assert flows["some:dutch"].tolist() == [5.0, 6.0, 7.0]


def test_a_value_for_every_hour():
    polars = pytest.importorskip("polars")
    hours = [dt.datetime(2020, 1, 1) + dt.timedelta(hours=i) for i in range(48)]
    rows = [("a", "mean", "x", hour, float(i // 12), "m3/s") for i, hour in enumerate(hours)]
    flows = loading._by_gauge("some", answer(polars, rows), {("a", "mean")})
    # The last two hours of a day count for the next one, as in Switzerland.
    assert flows["some:a"].round(1).tolist() == [0.5, 2.3, 3.0]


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


def test_more_water_than_any_river_has():
    # The Dutch agency writes this for a missing value.
    polars = pytest.importorskip("polars")
    days = [dt.datetime(2020, 1, 1) + dt.timedelta(days=i) for i in range(3)]
    flow = [250_000.0, 999_999_999.0, 3.0]
    rows = [("a", "mean", "x", day, value, "m3/s") for day, value in zip(days, flow)]
    flows = loading._by_gauge("some", answer(polars, rows), {("a", "mean")})
    assert flows["some:a"].tolist() == [250_000.0, 3.0]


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


@pytest.fixture
def two_flows_on_one_day(rivretrieve, monkeypatch):
    """The agency gives two different flows for the last day of 2021 at Tiel. RivRetrieve then
    refuses all that was asked for this gauge. It also looks two days further than the period."""
    polars, asked = pytest.importorskip("polars"), []
    further = pd.Timedelta(days=2)

    def fetch(chosen, *, start, end, **_):
        days, rows, issues = pd.date_range(start, end), [], []
        for station in rivretrieve.metadata(chosen)["station_id"]:
            asked.append(station)
            if station == "tiel.waal" and (
                days[0] - further <= day("2021-12-31") <= days[-1] + further
            ):
                message = "nl_rws duplicate timestamp conflict at 2021-12-31T00:00:00+01:00 for"
                issue = {"code": "source.unsupported_structure", "severity": "error"}
                details = {"station_id": station}
                issues.append(SimpleNamespace(**issue, message=message, details=details))
            else:
                times = [time.to_pydatetime() for time in days]
                rows += [(station, "discharge_m3s_gem24h", station, t, 1.0, "m3/s") for t in times]
        return SimpleNamespace(issues=issues, to_polars=lambda: answer(polars, rows))

    monkeypatch.setattr(rivretrieve, "fetch", fetch)
    return asked


def test_a_day_with_two_different_flows_does_not_cost_the_others(two_flows_on_one_day):
    start, end = day("2020-01-01"), day("2023-12-31")
    flows, problems = loading._ask("nl_rws", ["tiel.waal", "olst"], start, end)
    assert problems == {}
    days = pd.date_range(start, end)
    assert days.isin(flows["nl_rws:olst"].index).all()
    lost = days[~days.isin(flows["nl_rws:tiel.waal"].index)]
    assert lost.equals(pd.date_range("2021-12-29", "2022-01-02"))
    # Only this gauge is asked again.
    assert two_flows_on_one_day == ["olst", "tiel.waal", "tiel.waal", "tiel.waal"]


@pytest.mark.parametrize(
    "start, end, first, last",
    [
        ("2021-12-01", "2021-12-29", "2021-12-01", "2021-12-28"),
        ("2021-12-01", "2021-12-31", "2021-12-01", "2021-12-28"),
        ("2021-12-31", "2022-01-31", "2022-01-03", "2022-01-31"),
        ("2022-01-03", "2022-01-31", "2022-01-03", "2022-01-31"),
    ],
)
def test_a_day_with_two_different_flows_at_the_edge(two_flows_on_one_day, start, end, first, last):
    flows, problems = loading._ask("nl_rws", ["tiel.waal"], day(start), day(end))
    assert problems == {}
    assert flows["nl_rws:tiel.waal"][start:end].index.equals(pd.date_range(first, last))


def test_two_different_flows_that_do_not_go_away(rivretrieve, monkeypatch):
    # This agency sends all its years in one file, whatever it is asked for.
    polars, asked = pytest.importorskip("polars"), []

    def fetch(chosen, *, start, end, **_):
        asked.append((start, end))
        message = "nl_rws duplicate timestamp conflict at 2021-12-31T00:00:00+01:00 for"
        details = {"station_id": "tiel.waal"}
        issue = {"code": "source.unsupported_structure", "severity": "error"}
        issue = SimpleNamespace(**issue, message=message, details=details)
        return SimpleNamespace(issues=[issue], to_polars=lambda: answer(polars, []))

    monkeypatch.setattr(rivretrieve, "fetch", fetch)
    start, end = day("2020-01-01"), day("2023-12-31")
    flows, problems = loading._ask("nl_rws", ["tiel.waal"], start, end)
    assert flows == {}
    assert "duplicate timestamp" in problems["nl_rws:tiel.waal"]
    assert len(asked) == 3


@pytest.fixture
def two_flows_on_many_days(rivretrieve, monkeypatch):
    """At the canal in Smeermaas there are so many of these days that asking around each of them
    would take hours."""
    polars, asked = pytest.importorskip("polars"), []

    def fetch(chosen, *, start, end, **_):
        asked.append((start, end))
        assert len(asked) < 50, "it goes on and on"
        wrong = pd.date_range("2020-02-01", "2023-12-31", freq="30D")
        further = pd.Timedelta(days=2)
        wrong = wrong[(wrong >= day(start) - further) & (wrong <= day(end) + further)]
        if wrong.empty:
            times = [time.to_pydatetime() for time in pd.date_range(start, end)]
            name = "tiel.waal", "discharge_m3s_gem24h", "a"
            rows = [(*name, time, 1.0, "m3/s") for time in times]
            return SimpleNamespace(issues=[], to_polars=lambda: answer(polars, rows))
        message = f"nl_rws duplicate timestamp conflict at {wrong[0]:%Y-%m-%d}T00:00:00+01:00 for"
        issue = {"code": "source.unsupported_structure", "severity": "error"}
        issue = SimpleNamespace(**issue, message=message, details={"station_id": "tiel.waal"})
        return SimpleNamespace(issues=[issue], to_polars=lambda: answer(polars, []))

    monkeypatch.setattr(rivretrieve, "fetch", fetch)
    return asked


def test_two_different_flows_on_many_days(two_flows_on_many_days):
    start, end = day("2020-01-01"), day("2023-12-31")
    flows, problems = loading._ask("nl_rws", ["tiel.waal"], start, end)
    assert "duplicate timestamp" in problems["nl_rws:tiel.waal"]
    assert len(two_flows_on_many_days) < 10
    # What came before is fine.
    assert day("2020-01-15") in flows["nl_rws:tiel.waal"].index


def test_asking_again_does_not_help_against_two_different_flows(
    two_flows_on_many_days, monkeypatch
):
    monkeypatch.setattr(loading, "_memory", {})
    monkeypatch.setattr(loading, "_contradicting", {})
    flows, problems = loading.flows(["nl_rws:tiel.waal"], [2020, 2021], progress=False)
    times = len(two_flows_on_many_days)
    again, still = loading.flows(["nl_rws:tiel.waal"], [2020, 2021], progress=False)
    assert len(two_flows_on_many_days) == times
    pd.testing.assert_frame_equal(flows, again)
    assert "duplicate timestamp" in problems["nl_rws:tiel.waal"]
    assert still == problems
    # The warning also stays when other years are asked for in between.
    loading.flows(["nl_rws:tiel.waal"], [2022, 2023], progress=False)
    assert loading.flows(["nl_rws:tiel.waal"], [2020, 2021], progress=False)[1] == problems


@pytest.mark.network
@pytest.mark.parametrize(
    "gauge, lowest, highest",
    [
        ("uk_nrfa:39001", 40, 120),  # the Thames at Kingston
        ("fr_hubeau:K418001010", 200, 500),  # the Loire at Gien
        ("usgs_nwis:04216418", 1, 10),  # Tonawanda Creek at Attica
        ("au_bom:410730", 0.5, 5),  # the Cotter at Gingera
        ("ch_foen:2289", 800, 1300),  # the Rhine at Basel
        ("nl_rws:eijsden.grens", 150, 350),  # the Meuse at Eijsden
    ],
)
def test_real_flows(rivretrieve, monkeypatch, gauge, lowest, highest):
    monkeypatch.setattr(loading, "_memory", {})
    flows, problems = loading.flows([gauge], range(2008, 2019), progress=False)
    assert problems == {}
    assert flows[gauge].count() > 3900
    assert lowest < flows[gauge].mean() < highest
    assert flows[gauge].first_valid_index() == day("2008-01-01")


@pytest.mark.network
def test_the_first_day_of_a_period_is_there(rivretrieve):
    # The Swiss day begins the evening before, by the clock of the answer.
    flows, _ = loading._ask("ch_foen", ["2289"], day("2008-01-01"), day("2008-01-31"))
    assert flows["ch_foen:2289"].index.min() <= day("2008-01-01")


@pytest.mark.network
def test_two_different_flows_for_one_day_at_a_real_gauge(rivretrieve):
    # The Waal at Tiel, on the last day of 2021. One day, the agency may correct it.
    flows, problems = loading._ask("nl_rws", ["tiel.waal"], day("2020-01-01"), day("2023-12-31"))
    assert problems == {}
    assert len(flows["nl_rws:tiel.waal"]) > 1450


def test_the_name_of_an_agency(rivretrieve):
    assert loading.agency("uk_nrfa") == "UK Centre for Ecology & Hydrology"
