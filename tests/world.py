"""A made-up world for the tests, so that they need no river map and no agency.

The main river flows west along the equator, where a degree is 111.2 km in every direction::

    below ------ + ------ here ------ above        10, 20, 40 and 60 km from the mouth
                 |
                side                               on a side river, 20 km up from the main river

    close                                          6 km north of here, on a river of its own
    dry                                            on no river

Nobody measures the brook that runs 3 km north of the main river, up to 20 km from the mouth.

"two" is an agency that also lists the gauges here and below.
"""

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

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


#: Piece, km to the mouth, land, first and last number of what is on no river.
_NOWHERE = None, np.nan, np.nan, np.nan, np.nan

#: The river map. Piece: from and to (km east and north), next piece, land and average flow.
_PIECES = {
    101: ((20, 0), (0, 0), None, 10_000, 20),
    102: ((50, 0), (20, 0), 101, 8_000, 16),
    103: ((20, 25), (20, 0), 101, 2_000, 8),
    104: ((70, 0), (50, 0), 102, 3_000, 6),
    107: ((45, 6), (30, 6), None, 7_000, 0),
    108: ((19, 3), (0, 3), None, 42, 0.1),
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
    side river joins, or on the brook. North of 1 degree there is no river.
    """
    rows = []
    for row in table.itertuples():
        name = f"{row.provider_id}:{row.station_id}"
        north, km, asked = row.latitude / KM, row.longitude / KM, row.drainage_area_km2
        if name in _GAUGES:
            _, _, land, piece, km, first, last, site = _GAUGES[name]
            rows.append((piece, km, land, first, last, site, "high" if piece else "none", ""))
        elif row.latitude > 1:
            rows.append((*_NOWHERE, name, "none", "no river within 5 km"))
        elif 5_000 < asked < 20_000:
            sure = "high" if north <= 1 else "low"
            why = f"published area fits, {north:.1f} km from the river"
            rows.append((101, km, asked, 0, 4, name, sure, why))
        elif asked > 0:
            why = f"no river here drains the published {asked:,.0f} km²"
            rows.append((None, np.nan, asked, np.nan, np.nan, name, "none", why))
        elif north <= 1:
            why = f"no published area; {1000 * north:.0f} m from the river"
            sure = "high" if north <= 0.25 else "low"
            place = (101, km, 9_900, 0, 4) if km <= 20 else (102, km, 7_500, 1, 3)
            rows.append((*place, name, sure, why))
        elif abs(north - 3) <= 1:
            why = "no published area; 0 m from the river; a river 238 times larger is 3.0 km away"
            rows.append((108, km, 42, 7, 8, name, "middle", why))
        else:
            why = "no published area, and no river within 1 km"
            rows.append((*_NOWHERE, name, "none", why))
    columns = ["river_id", "km_to_mouth", "drains_km2", "branch_first", "branch_last"]
    placed = pd.DataFrame(rows, columns=[*columns, "site", "sure", "why"], index=table.index)
    placed.insert(0, "gauge", (table.provider_id + ":" + table.station_id).to_numpy())
    placed["km_to_river"] = (table.latitude / KM).where(placed.river_id != 108, 0).to_numpy()
    placed["river_id"] = (placed.river_id.astype(float) + 20_000_000).astype("Int64")
    for column in ("branch_first", "branch_last"):
        placed[column] = (placed[column].astype(float) + _TREE).astype("Int64")
    placed["river_lat"] = table.latitude.where(placed.river_id.notna())
    placed["river_lon"] = table.longitude.where(placed.river_id.notna())
    return pd.concat([table, placed], axis=1)


def rivers(region, *, bbox, progress):
    """Stands in for pyhydrosheds.rivers(): the average flow that the map gives each piece."""
    west, south, east, north = bbox
    assert region == "europe" and south < 0 < north and west < east < 1
    lines = [np.array([start, end]) * KM for start, end, *_ in _PIECES.values()]
    return gpd.GeoDataFrame(
        {
            "HYRIV_ID": [20_000_000 + piece for piece in _PIECES],
            "NEXT_DOWN": [20_000_000 + down if down else 0 for *_, down, _, _ in _PIECES.values()],
            "UPLAND_SKM": [float(land) for *_, land, _ in _PIECES.values()],
            "DIS_AV_CMS": [float(flow) for *_, flow in _PIECES.values()],
        },
        geometry=shapely.linestrings(np.stack(lines)),
        crs="EPSG:4326",
    )
