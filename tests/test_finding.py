"""Finding the gauges that can help, in a made-up world (see world.py)."""

import numpy as np
import pandas as pd
import pytest

import regauge as rg
from regauge import finding, loading

import world


@pytest.fixture(autouse=True)
def made_up_world(monkeypatch):
    monkeypatch.setattr(loading, "gauges", world.gauges)
    monkeypatch.setattr(finding.gl, "place", world.place)
    monkeypatch.setattr(finding.hs, "rivers", world.rivers)
    searches = finding.for_gauge, finding.for_place
    for search in searches:
        search.cache_clear()
    yield
    for search in searches:
        search.cache_clear()


def test_the_gauges_that_can_help_a_gauge():
    here, helpers = finding.for_gauge("one:here")
    assert here.station_name == "Here Mill"
    helpers = helpers.set_index("gauge")
    assert helpers["where"].to_dict() == {
        "two:here": "same gauge",
        "one:above": "upstream",
        "one:below": "downstream",
        "two:below": "downstream",
        "one:close": "close by",
        "one:side": "close by",
        "one:dry": "close by",
    }
    assert helpers.km["one:above"] == 20
    assert helpers.km["one:below"] == 30
    assert helpers.km["one:close"] == pytest.approx(6, abs=0.1)
    assert helpers.name["one:close"] == "Close Mill"
    assert helpers.drains_km2["one:above"] == 3_000


def test_the_most_promising_come_first():
    _, helpers = finding.for_gauge("one:here")
    order = helpers.gauge.tolist()
    # The gauge itself at another agency, then the river, with one close by in between.
    assert order[:4] == ["two:here", "one:below", "one:above", "one:close"]
    # "below" is listed twice, so its second listing can wait.
    assert order[-1] == "two:below"


def test_the_same_river_and_the_same_size_make_a_better_helper():
    _, helpers = finding.for_gauge("one:here")
    expected = helpers.set_index("gauge").expected
    assert expected["two:here"] < expected["one:below"] < expected["one:close"]
    assert expected["one:close"] < expected["one:side"]
    # From the tests on 140 gauges: a gauge on the same river, 30 km away, is off by e^-1.
    assert expected["one:below"] == pytest.approx(0.385, abs=0.01)


def test_a_gauge_that_is_on_no_river_still_has_neighbours():
    _, helpers = finding.for_gauge("one:dry")
    assert set(helpers["where"]) == {"close by"}
    assert helpers.gauge[0] in ("one:close", "one:here", "two:here")


def test_a_gauge_that_does_not_exist():
    with pytest.raises(ValueError, match="no gauge 'one:hexe'"):
        finding.for_gauge("one:hexe")
    with pytest.raises(ValueError, match="Did you mean 'one:close'"):
        finding.for_gauge("close")
    with pytest.raises(ValueError, match="Did you mean 'one:side' .Side Mill."):
        finding.for_gauge("side mill")


def test_a_gauge_without_a_position(monkeypatch):
    lost = world.gauges()
    lost.loc["one:here", ["latitude", "longitude"]] = np.nan
    monkeypatch.setattr(loading, "gauges", lambda: lost)
    with pytest.raises(ValueError, match="where 'one:here' is.*helpers="):
        finding.for_gauge("one:here")


def test_a_place_without_a_gauge():
    here, helpers = finding.for_place(0.0, 20 * world.KM, None, None)
    assert here.drains_km2 == 9_900
    helpers = helpers.set_index("gauge")
    assert helpers["where"].to_dict() == {
        "one:here": "upstream",
        "two:here": "upstream",
        "one:above": "upstream",
        "one:side": "upstream",
        "one:below": "downstream",
        "two:below": "downstream",
        "one:close": "close by",
    }  # Without a river or a known area, "dry" can't be scaled.
    assert helpers.km["one:side"] == 20


def test_the_size_of_a_place_comes_from_the_flow_on_the_map():
    here, helpers = finding.for_place(0.0, 20 * world.KM, None, None)
    larger = helpers.set_index("gauge").larger
    # The map has 0.002 m³/s for each km² here and 0.004 on the side river.
    assert larger["one:below"] == pytest.approx(9_900 / 10_000)
    assert larger["one:side"] == pytest.approx(9_900 * 0.002 / (1_900 * 0.004))
    # The map has no water at all there, so only the land counts.
    assert larger["one:close"] == pytest.approx(9_900 / 7_000)


def test_your_own_number_for_the_land_that_drains_to_a_place():
    here, helpers = finding.for_place(0.0, 20 * world.KM, 9_000.0, None)
    assert here.drains_km2 == 9_000
    assert helpers.set_index("gauge").larger["one:below"] == pytest.approx(0.9)


def test_a_place_far_from_any_river():
    with pytest.raises(ValueError, match="no river within 5 km.$"):
        finding.for_place(2.0, 0.5, None, None)


def test_a_place_that_is_nearly_on_a_river():
    with pytest.raises(ValueError) as error:
        finding.for_place(1.5 * world.KM, 10 * world.KM, None, None)
    assert "is not on a river of the map: no river within 1 km. " in str(error.value)
    assert "One that drains 10,000 km² is 1.5 km away" in str(error.value)
    assert "say area_km2=10000." in str(error.value)


def test_a_number_that_fits_no_river():
    with pytest.raises(ValueError) as error:
        finding.for_place(0.0, 10 * world.KM, 500_000.0, None)
    assert "no river here drains 500,000 km². " in str(error.value)
    assert "say area_km2=10000." in str(error.value)


def test_a_brook_next_to_a_large_river():
    here, _ = finding.for_place(3 * world.KM, 10 * world.KM, None, None)
    assert here.drains_km2 == 42
    assert "a river that drains 42 km², 0 m away" in here.note
    assert "One that drains 10,000 km² is 3.0 km away" in here.note
    assert "say area_km2=10000." in here.note
    here, _ = finding.for_place(3 * world.KM, 10 * world.KM, 10_000.0, None)
    assert here.drains_km2 == 10_000
    assert here.note.endswith("area_km2 fits, 3.0 km from the river.")


def test_a_place_that_may_be_on_the_wrong_river():
    here, _ = finding.for_place(0.6 * world.KM, 10 * world.KM, None, None)
    assert "600 m" in here.note and "area_km2=..." in here.note
    here, _ = finding.for_place(0.1 * world.KM, 10 * world.KM, None, None)
    assert here.note == ""


def test_where_a_river_splits(monkeypatch):
    # At 30 km from the mouth, a branch leaves the main river and becomes the river of "close".
    split = {"lat": 0.0, "lon": 30 * world.KM, "river_id": 20_000_102, "branch_id": 20_000_107}
    monkeypatch.setattr(finding.gl, "splits", lambda: pd.DataFrame([split]))
    below, helpers = finding.for_place(0.0, 20 * world.KM, None, None)
    assert "splits above this place" in below.note
    # Nobody knows how the water is divided, so only gauges on the same branch can tell.
    assert set(helpers.gauge) == {"one:below", "two:below"}
    assert helpers.usual.isna().all()

    still_whole, helpers = finding.for_place(0.0, 35 * world.KM, None, None)
    assert still_whole.note == ""
    assert set(helpers.gauge) == {"one:here", "two:here", "one:above", "one:side"}
    assert helpers.usual.notna().all()


def test_all_the_land_above_a_split_counts_for_the_branch(monkeypatch):
    # On the map, the branch is a stream of its own that drains 7,000 km².
    split = {"lat": 0.0, "lon": 30 * world.KM, "river_id": 20_000_102, "branch_id": 20_000_107}
    monkeypatch.setattr(finding.gl, "splits", lambda: pd.DataFrame([split]))
    with pytest.raises(ValueError, match="One that drains 15,000 km² is 1.5 km away"):
        finding.for_place(4.5 * world.KM, 35 * world.KM, None, None)


def test_where_two_branches_come_together_again(monkeypatch):
    # The branch is the side river now. It joins the main river again at 20 km.
    split = {"lat": 0.0, "lon": 30 * world.KM, "river_id": 20_000_102, "branch_id": 20_000_103}
    monkeypatch.setattr(finding.gl, "splits", lambda: pd.DataFrame([split]))
    again_whole, helpers = finding.for_place(0.0, 15 * world.KM, None, None)
    assert again_whole.note == ""
    assert {"one:below", "one:here", "one:above"} <= set(helpers.gauge)
    assert "one:side" not in set(helpers.gauge)


def test_a_place_where_nobody_measures(monkeypatch):
    far = world.gauges().assign(latitude=50.0)
    monkeypatch.setattr(loading, "gauges", lambda: far)
    here, helpers = finding.for_place(0.0, 20 * world.KM, None, None)
    assert here.drains_km2 == 9_900
    assert helpers.empty


@pytest.mark.parametrize("lat, lon", [(95, 0), (np.nan, 0), (0, 400)])
def test_a_place_that_is_not_on_earth(lat, lon):
    with pytest.raises(ValueError, match="latitude"):
        finding.for_place(lat, lon, None, None)


def test_on_a_large_river_the_next_gauge_can_be_far_away():
    table = world.gauges().iloc[:4].assign(latitude=0.0)
    table["longitude"] = [100 * world.KM, 200 * world.KM, 900 * world.KM, 900 * world.KM]
    table["drainage_area_km2"] = [50.0, 50.0, 50.0, 50_000.0]
    near = finding._nearby(table, 0.0, 0.0)
    assert sorted(near.longitude / world.KM) == pytest.approx([100, 200, 900])
    assert near.drainage_area_km2.max() == 50_000


def test_a_gauge_far_from_a_place_is_no_help(monkeypatch):
    far = world.gauges()
    far.loc["one:close", "latitude"] = 120 * world.KM
    monkeypatch.setattr(loading, "gauges", lambda: far)
    _, helpers = finding.for_place(0.0, 20 * world.KM, None, None)
    assert "one:close" not in set(helpers.gauge)
    # A gauge with a record can find out by itself whether somebody far away is a help.
    _, helpers = finding.for_gauge("one:here")
    assert "one:close" in set(helpers.gauge)


def test_a_place_right_at_a_gauge():
    _, helpers = finding.for_place(0.0, 10.2 * world.KM, None, None)
    helpers = helpers.set_index("gauge")
    assert helpers["where"]["one:below"] == "same place"
    assert helpers.expected["one:below"] < 0.05


def test_a_gauge_whose_agency_leaves_out_its_land(monkeypatch):
    # An agency that says how much land drains to nearly all its gauges leaves it out for canals
    # and drain pipes. They are no help for a river.
    odd = world.gauges()
    more = pd.concat([odd.iloc[[0]]] * 12).assign(latitude=50.0)
    more.index = [f"one:{i}" for i in range(12)]
    more["station_id"] = more.index.str.partition(":").get_level_values(2)
    table = pd.concat([odd, more]).rename_axis("gauge")
    monkeypatch.setattr(loading, "gauges", lambda: table)
    _, helpers = finding.for_gauge("one:here")
    assert "one:dry" not in set(helpers.gauge)
    here, _ = finding.for_gauge("one:dry")
    assert here.station_name == "Dry Mill"


def test_looking_up_the_id_of_a_gauge():
    found = rg.gauges("close")
    assert found.gauge.tolist() == ["one:close"]
    place = ["latitude", "longitude", "area_km2"]
    assert list(found) == ["gauge", "name", "river", *place, "opened", "closed"]
    assert rg.gauges("ONE:be").gauge.tolist() == ["one:below"]
    assert set(rg.gauges("main").gauge) == {
        "one:here",
        "two:here",
        "one:above",
        "one:below",
        "two:below",
    }
    assert len(rg.gauges()) == 8
    assert rg.gauges("nothing like that").empty


def test_the_years_in_which_a_gauge_opened_and_closed(monkeypatch):
    table = world.gauges()
    table.loc["one:close", ["opened", "closed"]] = (
        pd.Timestamp("1961-03-01"),
        pd.Timestamp("1994-12-31"),
    )
    table.loc["one:below", "opened"] = pd.Timestamp("1980-01-01")
    monkeypatch.setattr(finding.loading, "gauges", lambda: table)
    found = rg.gauges().set_index("gauge")
    assert (found.opened["one:close"], found.closed["one:close"]) == (1961, 1994)
    # Below, the gauge still measures. Of the others, nothing is known.
    assert found.opened["one:below"] == 1980
    assert pd.isna(found.closed["one:below"])
    assert pd.isna(found.opened["one:here"])


def test_the_gauges_near_a_place():
    found = rg.gauges(near=(6 * world.KM, 40 * world.KM))
    assert found.gauge[0] == "one:close"
    assert found.km[0] == 0
    assert found.km.is_monotonic_increasing
    assert rg.gauges("main", near=(0, 0)).gauge[0] in ("one:below", "two:below")
