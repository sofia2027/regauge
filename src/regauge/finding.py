"""Finding the gauges that can help: on the same river, and close by."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache

import gaugelink as gl
import numpy as np
import pandas as pd
import pyhydrosheds as hs
import shapely

from . import loading

#: Which gauges to look at: so many of the nearest ones that drain at least so many km², up to
#: so many km away. On a large river, the next gauge can be far away.
_LOOK_AT = ((0, 400, 300), (1_000, 100, 500), (10_000, 100, 1_000), (100_000, 100, 2_000))
#: Gauges further away from a place than this don't say much about its flow: km along the river,
#: and km to another river.
_TOO_FAR = 500, 100
#: A river this many km from a place may be the one that the user means.
_IN_REACH = 5
_KM_PER_DEGREE = 111.195
_HERE = shapely.Point(0, 0)

#: The first figure of a river's number on the map tells the region.
_REGIONS = dict(
    enumerate(
        (
            "africa",
            "europe",
            "siberia",
            "asia",
            "australasia",
            "south_america",
            "north_america",
            "arctic",
            "greenland",
        ),
        start=1,
    )
)

#: These gauges measure the same water.
_SAME = ("same gauge", "same place")
#: An agency that knows the land of this share of its gauges leaves it out where there is none:
#: at canals and drain pipes. They are no help.
_NEARLY_ALL = 0.85


def gauges(text: str | None = None, *, near: tuple[float, float] | None = None) -> pd.DataFrame:
    """The gauges that publish a daily flow, to look up the id of yours.

    ``text`` is part of a name, a river or an id. ``near=(latitude, longitude)`` puts the closest
    gauges first and tells how many ``km`` away they are.

    ``opened`` and ``closed`` are years. Without ``closed``, the gauge still measures, or did so
    until a few years ago. Without both, regauge doesn't know.
    """
    table = loading.gauges()
    if text is not None:
        table = table[_mentions(table, text)]
    found = pd.DataFrame(
        {
            "gauge": table.index,
            "name": table.station_name.to_numpy(),
            "river": table.water_body_name.to_numpy(),
            "latitude": table.latitude.to_numpy(),
            "longitude": table.longitude.to_numpy(),
            "area_km2": table.drainage_area_km2.to_numpy(),
            "opened": table.opened.dt.year.astype("Int64").array,
            "closed": table.closed.dt.year.astype("Int64").array,
        }
    )
    if near is not None:
        found["km"] = _km(found.latitude, found.longitude, *near).round(1)
        found = found.sort_values("km", ignore_index=True)
    return found


def look_up(gauge: str) -> pd.Series:
    """What the list says about one gauge."""
    table = loading.gauges()
    if gauge not in table.index:
        raise ValueError(f"There is no gauge {gauge!r} with a daily flow.{_hint(table, gauge)}")
    return table.loc[gauge]


@cache
def for_gauge(gauge: str) -> tuple[pd.Series, pd.DataFrame]:
    """A gauge, and the gauges that can help it, the most promising first."""
    here = look_up(gauge)
    if np.isnan(here.latitude):
        raise ValueError(
            f"RivRetrieve doesn't know where {gauge!r} is, so its neighbours can't be looked up. "
            "Name them yourself with helpers=[...]."
        )
    table = loading.gauges()
    nearby = _nearby(table, here.latitude, here.longitude)
    placed = gl.place(table.loc[nearby.index.union([gauge])])
    return placed.loc[gauge], _helpers(placed, gauge)


def named(gauge: str, helpers: list[str]) -> pd.DataFrame:
    """The gauges that the user wants as the helpers of a gauge."""
    here = look_up(gauge)
    table = pd.DataFrame([look_up(name) for name in helpers if name != gauge])
    if table.empty:
        raise ValueError("Name at least one other gauge in helpers=[...].")
    return pd.DataFrame(
        {
            "gauge": table.index,
            "name": table.station_name.to_numpy(),
            "where": "close by",
            "km": _km(table.latitude, table.longitude, here.latitude, here.longitude),
            "drains_km2": table.drainage_area_km2.to_numpy(float),
            "opened": pd.DatetimeIndex(table.opened),
            "closed": pd.DatetimeIndex(table.closed),
        }
    )


@cache
def for_place(lat, lon, area_km2, river) -> tuple[pd.Series, pd.DataFrame]:
    """A place on a river, and the gauges that can help it, the most promising first.

    The ``note`` of the place tells the user if it may be on the wrong river. ``larger`` tells
    how many times more water there is at the place than at each gauge, and ``usual`` the average
    flow in m³/s that the map has for each gauge.

    Below a place where the river splits, the map doesn't know how the water is divided. There,
    only gauges on the same branch can help.
    """
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError(
            f"The latitude is {lat} and the longitude is {lon}: there is no such place."
        )
    table = loading.gauges()
    here = pd.DataFrame(
        {
            "provider_id": "place",
            "station_id": "here",
            "latitude": float(lat),
            "longitude": float(lon),
            "drainage_area_km2": np.nan if area_km2 is None else float(area_km2),
            "water_body_name": river,
        },
        index=["place:here"],
    )
    nearby = _nearby(table, lat, lon)
    placed = gl.place(pd.concat([here, nearby[here.columns.union(nearby.columns, sort=False)]]))
    place = placed.loc["place:here"].copy()
    pieces = _pieces(placed)
    on_river = place.sure != "none"
    larger = _larger_river(pieces, lat, lon, place.drains_km2 if on_river else 0)
    place["note"] = _doubt(place, larger)
    if not on_river:
        raise ValueError(f"The place {lat}, {lon} is not on a river of the map: {place.note}")
    branch = _branches(placed, _splits(pieces))
    if branch["place:here"]:
        place["note"] = (
            "The river splits above this place, and the map doesn't know how the water is "
            f"divided. So only gauges on the same branch can help. {place.note}"
        ).strip()
    placed = placed[branch == branch["place:here"]]
    helpers = _helpers(placed, "place:here").replace({"where": {"same gauge": "same place"}})
    size = _average_flow(placed, pieces)
    helpers["usual"] = size.reindex(helpers.gauge).to_numpy()
    larger = size["place:here"] / helpers.usual
    if branch["place:here"]:
        helpers["usual"] = np.nan
    # Where the map knows no flow, as in a desert, the land has to do.
    land = place.drains_km2 / helpers.drains_km2.to_numpy()
    helpers["larger"] = np.where(np.isfinite(larger) & (larger > 0), larger, land)
    near = helpers.km <= np.where(helpers["where"] == "close by", _TOO_FAR[1], _TOO_FAR[0])
    return place, helpers[near & (helpers.larger > 0)].reset_index(drop=True)


def _nearby(table: pd.DataFrame, lat: float, lon: float) -> pd.DataFrame:
    """The gauges that may be on the same river, or close by."""
    known = table.drainage_area_km2 > 0
    nearly_all = known.groupby(table.provider_id).transform("mean") > _NEARLY_ALL
    table = table[known | ~nearly_all]
    km = pd.Series(_km(table.latitude, table.longitude, lat, lon), table.index).dropna()
    land = table.drainage_area_km2.reindex(km.index).fillna(0)
    found = pd.Index([])
    for least, most, limit in _LOOK_AT:
        found = found.union(km[(land >= least) & (km <= limit)].nsmallest(most).index)
    return table.loc[found]


def _helpers(placed: pd.DataFrame, here: str) -> pd.DataFrame:
    """All other gauges as possible helpers of one, the most promising first."""
    place = placed.loc[here]
    others = placed[placed.index != here]
    helpers = pd.DataFrame(
        {
            "gauge": others.index,
            "name": others.station_name.to_numpy(),
            "where": "close by",
            "km": _km(others.latitude, others.longitude, place.latitude, place.longitude),
            "drains_km2": others.drains_km2.to_numpy(float),
            "opened": others.opened.to_numpy(),
            "closed": others.closed.to_numpy(),
            "site": others.site.to_numpy(),
        },
        index=others.index.rename(None),
    )
    straight = helpers.km.copy()
    if place.sure != "none":
        for where, walk in (("upstream", gl.upstream), ("downstream", gl.downstream)):
            found = walk(placed, here).drop_duplicates("gauge").set_index("gauge")
            helpers.loc[found.index, "where"] = where
            helpers.loc[found.index, "km"] = found.km
    helpers.loc[helpers.site == place.site, ["where", "km"]] = "same gauge", 0.0

    river = helpers["where"].isin(["upstream", "downstream"])
    apart = np.log(helpers.drains_km2 / place.drains_km2).abs().fillna(1.5)
    helpers.loc[river & (helpers.km <= 0.5) & (apart < 0.2), "where"] = "same place"
    helpers["expected"] = np.exp(
        -0.717 - 0.434 * river + 0.125 * apart + 0.054 * np.log1p(straight)
    )
    helpers.loc[helpers["where"].isin(_SAME), "expected"] = 0.02
    helpers["km"] = helpers.km.astype(float).round(1)
    return helpers.loc[_order(helpers, here)].reset_index(drop=True)


def _order(helpers: pd.DataFrame, here: str) -> pd.Index:
    """The most promising first, but in turns: five on the river for three close by.

    Together they know more. Gauges that a second agency lists as well come last.
    """
    own = ~helpers.gauge.str.startswith(here.partition(":")[0] + ":")
    table = helpers.assign(own=own).sort_values(["expected", "own", "gauge"])
    again = table.groupby("site").cumcount() > 0
    kind = table["where"].where(~table["where"].isin(["upstream", "downstream"]), "river")
    turn = table[~again].groupby(kind[~again]).cumcount().reindex(table.index).fillna(0)
    turn = turn.where(kind != "close by", 1.7 * turn + 1.5).where(~kind.isin(_SAME), -1)
    return table.assign(again=again, turn=turn).sort_values(["again", "turn"], kind="stable").index


def _pieces(placed: pd.DataFrame) -> pd.DataFrame | None:
    """The pieces of river on the map around some gauges. None if no gauge is on a river."""
    numbers = placed.river_id.dropna()
    if numbers.empty:
        return None
    region = _REGIONS[int(str(numbers.iloc[0])[0])]
    west, east = placed.longitude.min() - 0.1, placed.longitude.max() + 0.1
    south, north = placed.latitude.min() - 0.1, placed.latitude.max() + 0.1
    pieces = hs.rivers(region, bbox=(west, south, east, north), progress=False)
    return pieces.drop_duplicates("HYRIV_ID").set_index("HYRIV_ID")


@dataclass(frozen=True)
class _Split:
    """A place where a river splits: the piece of river, and how far along it that is. ``main``
    and ``branch`` are the pieces after it, up to where they come together again."""

    river: int
    line: shapely.LineString
    along: float
    main: set[int]
    branch: set[int]


def _splits(pieces: pd.DataFrame) -> list[_Split]:
    """The splits that gaugelink knows, as far as they are among these pieces of river."""
    down = pieces.NEXT_DOWN.to_dict()

    def way(piece: int) -> set[int]:
        """A piece and all that come after it."""
        found = set()
        while piece in down:
            found.add(piece)
            piece = down[piece]
        return found

    found = []
    for split in gl.splits().itertuples():
        if split.river_id in down:
            main, branch = way(down[split.river_id]), way(split.branch_id)
            line = pieces.geometry[split.river_id]
            along = line.project(shapely.Point(split.lon, split.lat))
            found.append(_Split(split.river_id, line, along, main - branch, branch - main))
    return found


def _branches(placed: pd.DataFrame, splits: list[_Split]) -> pd.Series:
    """The branches that each gauge is on, as a text that is the same for gauges between which
    the river doesn't split. Empty where all the water is together."""
    result = pd.Series("", placed.index)
    for number, split in enumerate(splits):
        result[placed.river_id.isin(split.main)] += f"{number} main "
        result[placed.river_id.isin(split.branch)] += f"{number} branch "
        for name, gauge in placed[placed.river_id.eq(split.river).fillna(False)].iterrows():
            if split.line.project(shapely.Point(gauge.river_lon, gauge.river_lat)) > split.along:
                result[name] += f"{number} main "
    return result


def _average_flow(placed: pd.DataFrame, pieces: pd.DataFrame) -> pd.Series:
    """The average flow in m³/s at every gauge, going by the river map."""
    per_km2 = pieces.DIS_AV_CMS / pieces.UPLAND_SKM
    on_river = placed[placed.river_id.notna()]
    flow = on_river.river_id.astype("int64").map(per_km2) * on_river.drains_km2.astype(float)
    return flow.where(flow > 0).reindex(placed.index)


def _larger_river(pieces: pd.DataFrame | None, lat: float, lon: float, drains: float) -> str:
    """What to say if there is a much larger river close by. The user may mean that one."""
    if pieces is None:
        return ""
    in_km = np.array([np.cos(np.radians(lat)), 1]) * _KM_PER_DEGREE
    lines = shapely.transform(pieces.geometry.to_numpy(), lambda xy: (xy - [lon, lat]) * in_km)
    land = pieces.UPLAND_SKM.astype(float)
    for split in _splits(pieces):
        # On the map, a branch is a stream of its own. But all this land drains to it as well.
        land[land.index.isin(split.branch)] += land[split.river]
    near = pd.DataFrame({"land": land, "km": shapely.distance(lines, _HERE)})
    near = near[near.km <= _IN_REACH]
    # A river hardly grows in so few km, so these are all pieces of the largest one.
    largest = near[near.land > 0.8 * near.land.max()]
    if largest.empty or largest.land.max() < 2 * drains:
        return ""
    land, km = largest.loc[largest.km.idxmin()]
    return (
        f" One that drains {land:,.0f} km² is {_distance(km)} away: "
        f"if you mean that one, say area_km2={land:.0f}."
    )


def _doubt(place: pd.Series, larger: str) -> str:
    """What the user should know about the river that a place was put on, if anything."""
    asked = place.drainage_area_km2 > 0
    if place.sure == "none":
        why = place.why.replace("no published area, and ", "").replace("the published ", "")
        return f"{why}.{larger}"
    if place.sure == "high" or (place.sure == "middle" and not larger):
        return ""
    if asked:
        why = place.why.replace("published area", "area_km2")
        return f"It is not certain that this is the right river: {why}."
    note = (
        f"The place was put on a river that drains {place.drains_km2:,.0f} km², "
        f"{_distance(place.km_to_river)} away on the map."
    )
    if larger:
        return note + larger
    return f"{note} To be sure, say area_km2=..., the land that drains to the place."


def _distance(km: float) -> str:
    return f"{km:.1f} km" if km >= 0.9995 else f"{1000 * km:.0f} m"


def _km(lat, lon, here_lat: float, here_lon: float) -> np.ndarray:
    """Distances over the ground from one place."""
    lat, lon = np.radians(np.asarray(lat, float)), np.radians(np.asarray(lon, float))
    here_lat, here_lon = np.radians(here_lat), np.radians(here_lon)
    part = np.sin((lat - here_lat) / 2) ** 2
    part = part + np.cos(lat) * np.cos(here_lat) * np.sin((lon - here_lon) / 2) ** 2
    return 2 * 6371 * np.arcsin(np.sqrt(part))


def _mentions(table: pd.DataFrame, text: str) -> np.ndarray:
    """The gauges with a text in their id, name or river. Capitals don't matter."""
    text = text.strip().lower()
    found = np.zeros(len(table), bool)
    for words in (table.index, table.station_name, table.water_body_name):
        words = pd.Series(words.to_numpy()).fillna("").astype(str).str.lower()
        found |= words.str.contains(text, regex=False).to_numpy()
    return found


def _hint(table: pd.DataFrame, asked: str) -> str:
    """The gauges that the user may have meant."""
    found = table[_mentions(table, asked)]
    if found.empty:
        return " Look for it with regauge.gauges('part of its name')."
    some = [f"{name!r} ({row.station_name})" for name, row in found.head(3).iterrows()]
    more = f" There are {len(found) - 3} more." if len(found) > 3 else ""
    return f" Did you mean {' or '.join(some)}?{more}"
