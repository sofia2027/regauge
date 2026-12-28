"""A made-up world for the tests, so that they need no river map and no agency.

The main river flows west along the equator, where a degree is 111.2 km in every direction::

    below ------ + ------ here ------ above        10, 20, 40 and 60 km from the mouth
                 |
                side                               on a side river, 20 km up from the main river

    close                                          6 km north of here, on a river of its own
    dry                                            on no river

"two" is an agency that also lists the gauges here and below.
"""

import numpy as np
import pandas as pd

KM = 1 / 111.195
#: The numbers of the river tree. Far away from those of real rivers.
_TREE = 9_000_000_000_000

#: name: km east, km north, land, piece of river, km to the mouth, first and last number, site
_GAUGES = {
    "one:here": (40, 0, 8_000, 102, 40, 1, 3, "one:here"),
    "two:here": (40, 0, 8_000, 102, 40, 1, 3, "one:here"),
    "one:above": (60, 0, 3_000, 104, 60, 2, 3, "one:above"),
    "two:below": (10, 0, 10_000, 101, 10, 0, 4, "one:below"),
    "one:below": (10, 0, 10_000, 101, 10, 0, 4, "one:below"),
    "one:side": (20, 20, 1_900, 103, 40, 3, 4, "one:side"),
    "one:close": (40, 6, 7_000, 107, 30, 5, 6, "one:close"),
    "one:dry": (41, 3, np.nan, None, np.nan, np.nan, np.nan, "one:dry"),
}


def gauges():
    """The list of gauges, as loading.gauges() gives it."""
    names = list(_GAUGES)
    table = pd.DataFrame(
        {
            "provider_id": [name.split(":")[0] for name in names],
            "station_id": [name.split(":")[1] for name in names],
            "station_name": [name.split(":")[1].title() + " Mill" for name in names],
            "water_body_name": ["Main"] * 5 + ["Side", "Close", None],
            "latitude": [north * KM for _, north, *_ in _GAUGES.values()],
            "longitude": [east * KM for east, *_ in _GAUGES.values()],
            "drainage_area_km2": [float(land) for _, _, land, *_ in _GAUGES.values()],
        },
        index=pd.Index(names, name="gauge"),
    )
    table["opened"] = pd.Series(pd.NaT, table.index, dtype="datetime64[ns]")
    table["closed"] = pd.Series(pd.NaT, table.index, dtype="datetime64[ns]")
    return table


def place(table):
    """Stands in for gaugelink.place().

    A place that isn't one of the gauges is put on the main river, below the place where the
    side river joins. North of 1 degree there is no river.
    """
    rows = []
    for row in table.itertuples():
        name = f"{row.provider_id}:{row.station_id}"
        if name in _GAUGES:
            _, _, land, piece, km, first, last, site = _GAUGES[name]
        elif row.latitude > 1:
            land, piece, km, first, last, site = np.nan, None, np.nan, np.nan, np.nan, name
        else:
            asked = row.drainage_area_km2
            km = row.longitude / KM
            land, piece, first, last, site = asked if asked > 0 else 9_900, 101, 0, 4, name
        rows.append((name, piece, km, land, first, last, site))
    columns = ["gauge", "river_id", "km_to_mouth", "drains_km2", "branch_first", "branch_last"]
    placed = pd.DataFrame(rows, columns=[*columns, "site"], index=table.index)
    placed["river_id"] = (placed.river_id.astype(float) + 20_000_000).astype("Int64")
    for column in ("branch_first", "branch_last"):
        placed[column] = (placed[column].astype(float) + _TREE).astype("Int64")
    placed["sure"] = np.where(placed.river_id.isna(), "none", "high")
    placed["why"] = np.where(placed.river_id.isna(), "no river within 5 km", "")
    placed["river_lat"], placed["river_lon"] = table.latitude, table.longitude
    return pd.concat([table, placed], axis=1)


def rivers(region, *, bbox, progress):
    """Stands in for pyhydrosheds.rivers(): the average flow that the map gives each piece."""
    west, south, east, north = bbox
    assert region == "europe" and south < 0 < north and west < east < 1
    return pd.DataFrame(
        {
            "HYRIV_ID": [20_000_101, 20_000_102, 20_000_103, 20_000_104, 20_000_107],
            "UPLAND_SKM": [10_000.0, 8_000.0, 2_000.0, 3_000.0, 7_000.0],
            "DIS_AV_CMS": [100.0, 80.0, 40.0, 30.0, 0.0],
        }
    )
