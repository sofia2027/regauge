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
    # The map has 0.01 m³/s for each km² here and 0.02 on the side river.
    assert larger["one:below"] == pytest.approx(9_900 / 10_000)
    assert larger["one:side"] == pytest.approx(9_900 * 0.01 / (1_900 * 0.02))
    # The map has no water at all there, so only the land counts.
    assert larger["one:close"] == pytest.approx(9_900 / 7_000)


def test_your_own_number_for_the_land_that_drains_to_a_place():
    here, helpers = finding.for_place(0.0, 20 * world.KM, 9_000.0, None)
    assert here.drains_km2 == 9_000
    assert helpers.set_index("gauge").larger["one:below"] == pytest.approx(0.9)


def test_a_place_far_from_any_river():
    with pytest.raises(ValueError, match="no river within 5 km"):
        finding.for_place(2.0, 0.5, None, None)


@pytest.mark.parametrize("lat, lon", [(95, 0), (np.nan, 0), (0, 400)])
def test_a_place_that_is_not_on_earth(lat, lon):
    with pytest.raises(ValueError, match="latitude"):
        finding.for_place(lat, lon, None, None)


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
    monkeypatch.setattr(finding, "NEAREST", 8)
    _, helpers = finding.for_gauge("one:here")
    assert "one:dry" not in set(helpers.gauge)
    here, _ = finding.for_gauge("one:dry")
    assert here.station_name == "Dry Mill"


def test_looking_up_the_id_of_a_gauge():
    found = rg.gauges("close")
    assert found.gauge.tolist() == ["one:close"]
    assert list(found) == ["gauge", "name", "river", "latitude", "longitude", "area_km2"]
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


def test_the_gauges_near_a_place():
    found = rg.gauges(near=(6 * world.KM, 40 * world.KM))
    assert found.gauge[0] == "one:close"
    assert found.km[0] == 0
    assert found.km.is_monotonic_increasing
    assert rg.gauges("main", near=(0, 0)).gauge[0] in ("one:below", "two:below")
