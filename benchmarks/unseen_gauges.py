"""How good are the estimates at gauges that played no part in making the method?

    python benchmarks/unseen_gauges.py usgs_nwis usgs.csv

takes the gauges of one agency in random order until ten of them have enough data, hides what they
measured, asks regauge for it, and writes one row per gauge. This takes about twenty minutes.

    python benchmarks/unseen_gauges.py --tables *.csv

prints the tables of README.md, which explains the three tests.
"""

import glob
import sys
import time
import zlib
from pathlib import Path

import numpy as np
import pandas as pd

import regauge as rg
from regauge import finding, loading

SEED = 2026
GAUGES = 10
#: No more tries than this at an agency where few gauges have enough data.
TRIES = 60
#: The gauges that the method was made with. They would look too good.
KNOWN = Path(__file__).with_name("known_gauges.txt")

#: The first test: as if the gauge had closed at the end of 2014.
CLOSED = 2014
DAYS_BEFORE, DAYS_AFTER = 3650, 1095
#: The second test: so many holes of so many days, all at once.
HOLES = {90: 6, 30: 12, 15: 20, 7: 30, 3: 50, 1: 100}
#: The third test: as if there had never been a gauge.
NEVER = 2010, 2019


def off(made: pd.Series, real: pd.Series) -> float:
    """How far off a typical day is, in percent."""
    return float((made / real[real > 0] - 1).abs().median() * 100)


def inside(days: pd.DataFrame, real: pd.Series) -> float:
    """On how many percent of the estimated days the real flow lies between low and high."""
    days = days[days.flow.notna() & real.notna()]
    real = real[days.index]
    return float(((days.low <= real) & (real <= days.high)).mean() * 100)


def usual(flow: pd.Series, days: pd.DatetimeIndex) -> pd.Series:
    """What someone would say who only knows the record: the middle flow around that day of the
    year."""
    day_of_year = flow.index.day_of_year.to_numpy()
    middle = {}
    for day in range(1, 367):
        apart = np.abs(day_of_year - day)
        middle[day] = flow[np.minimum(apart, 366 - apart) <= 7].median()
    return pd.Series(days.day_of_year.map(middle), days)


def nearest(gauge: str, twins: list[str], days: pd.DatetimeIndex) -> pd.Series | None:
    """The flow of the nearest gauge that measured on nine of ten of these days."""
    here, about = finding.for_gauge(gauge)
    about = about[~about.gauge.isin(twins)]
    table = loading.gauges().loc[about.gauge]
    away = pd.Series(
        finding._km(table.latitude, table.longitude, here.latitude, here.longitude), table.index
    )
    closest = away.nsmallest(12).index.tolist()
    for some in (closest[:6], closest[6:]):
        flows, _ = loading.flows(some, range(CLOSED - 14, days[-1].year + 1), progress=False)
        for name in some:
            if name in flows and flows[name].reindex(days).notna().mean() >= 0.9:
                return flows[name]
    return None


def same_numbers(gauge: str, flow: pd.Series) -> list[str]:
    """Gauges that publish the same numbers. They are the same gauge under another name."""
    found = []
    for name, (_, other) in loading._memory.items():
        both = pd.DataFrame({"flow": flow, "other": other}).dropna()
        same = (both.flow - both.other).abs() <= 0.01 * both.flow
        if name != gauge and len(both) > 365 and same.mean() > 0.5:
            found.append(name)
    return found


def closed(gauge: str, twins: list[str], flow: pd.Series) -> tuple[dict, list[str]]:
    """As if the gauge had closed at the end of 2014."""
    hide = (CLOSED + 1, "today")
    record = rg.complete(gauge, hide=hide, leave_out=twins, progress=False)
    more = [name for name in same_numbers(gauge, flow) if name not in twins]
    if more:
        twins = twins + more
        record = rg.complete(gauge, hide=hide, leave_out=twins, progress=False)
    days = record.days[record.days.real.notna()]
    before = flow[: str(CLOSED)]
    result = {
        "hidden_days": len(days),
        "empty_days": int(days.flow.isna().sum()),
        "closed_off": off(days.flow, days.real),
        "closed_expected": record.error,
        "closed_inside": inside(days, days.real),
        "closed_mean": days.flow.mean() / days.real[days.flow.notna()].mean() * 100 - 100,
        "usual_off": off(usual(before, days.index), days.real),
        "helpers": int((record.helpers.days > 0).sum()),
    }
    other = nearest(gauge, twins, days.index)
    if other is not None:
        both = pd.DataFrame({"flow": before, "other": other}).dropna()
        result["nearest_off"] = off(other * both.flow.mean() / both.other.mean(), days.real)
    return result, twins


def holes(gauge: str, twins: list[str], flow: pd.Series, rng) -> dict:
    """Holes of one to ninety days in a record that goes on after them."""
    flows = {name: other for name, (_, other) in loading._memory.items()}
    helpers = pd.DataFrame({n: f for n, f in flows.items() if n not in (gauge, *twins)})
    helpers = helpers.dropna(axis=1, how="all")
    flow = flow[str(CLOSED - 14) :].asfreq("D")
    size, measured = np.zeros(len(flow), int), flow.notna().to_numpy()
    for days, times in HOLES.items():
        for first in rng.permutation(np.arange(5, len(flow) - days - 5)):
            around = slice(first - 5, first + days + 5)
            if measured[around].all() and not size[around].any():
                size[first : first + days] = days
                times -= 1
            if not times:
                break
    made = rg.fill(flow.where(size == 0), helpers).days
    line = flow.where(size == 0).interpolate()
    result = {}
    for days in sorted(HOLES):
        hole = size == days
        if hole.sum() >= 30:
            result[f"holes_{days}_off"] = off(made.flow[hole], flow[hole])
            result[f"line_{days}_off"] = off(line[hole], flow[hole])
    result["holes_inside"] = inside(made[size > 0], flow[size > 0])
    return result


def never(gauge: str, twins: list[str], flow: pd.Series) -> dict:
    """As if there had never been a gauge at this place."""
    here = loading.gauges().loc[gauge]
    land = here.drainage_area_km2 if here.drainage_area_km2 > 0 else None
    first, last = NEVER
    try:
        record = rg.at(
            here.latitude,
            here.longitude,
            start=first,
            end=last,
            area_km2=land,
            leave_out=[gauge, *twins],
            progress=False,
        )
    except ValueError as error:
        return {"never_problem": str(error)}
    days, real = record.days, flow.reindex(record.days.index)
    known = real.notna()
    result = {
        "never_days": int((known & days.flow.notna()).sum()),
        "never_empty": int((known & days.flow.isna()).sum()),
        "never_off": off(days.flow, real),
        "never_expected": record.error,
        "never_inside": inside(days, real),
        "never_mean": days.flow[known].mean() / real[days.flow.notna()].mean() * 100 - 100,
        "never_note": " ".join(record.notes),
    }
    other = nearest(gauge, twins, real.dropna().index)
    if other is not None and land:
        theirs = finding.for_gauge(gauge)[1].set_index("gauge").drains_km2.get(other.name)
        result["never_nearest_off"] = off(other * land / theirs, real)
    return result


def test(gauge: str) -> dict:
    """All three tests. A gauge with too little data gives nothing but the number of days."""
    loading._memory.clear()
    begin = time.time()
    here = loading.gauges().loc[gauge]
    years = range(loading.FIRST_YEAR.get(here.provider_id, 1800), pd.Timestamp.today().year + 1)
    flows, problems = loading.flows([gauge], years, progress=False)
    flow = flows[gauge].dropna() if gauge in flows else pd.Series(index=pd.DatetimeIndex([]))
    row = {
        "gauge": gauge,
        "name": here.station_name,
        "latitude": here.latitude,
        "longitude": here.longitude,
        "land_km2": here.drainage_area_km2,
        "days_before": len(flow[: str(CLOSED)]),
        "days_after": len(flow[str(CLOSED + 1) :]),
        "problem": problems.get(gauge, ""),
    }
    if (
        row["days_before"] < DAYS_BEFORE
        or row["days_after"] < DAYS_AFTER
        or np.isnan(here.latitude)
    ):
        return row
    row["tested"] = True
    about = finding.for_gauge(gauge)[1]
    twins = about.gauge[about["where"].isin(finding._SAME)].tolist()
    found, twins = closed(gauge, twins, flow)
    row |= found | {"twins": " ".join(twins), "closed_seconds": round(time.time() - begin)}
    rng = np.random.default_rng([SEED, zlib.crc32(gauge.encode())])
    row |= holes(gauge, twins, flow, rng)
    row |= never(gauge, twins, flow)
    return row | {"seconds": round(time.time() - begin)}


def ask(agency: str, path: str) -> None:
    """Test ten gauges of an agency, and write down all that were tried."""
    known = set(KNOWN.read_text(encoding="utf-8").split())
    table = loading.gauges()
    table = table[(table.provider_id == agency) & ~table.index.isin(known)]
    # Where the years are known, leave out the gauges that can't have enough data.
    too_late, too_early = table.opened.dt.year > CLOSED - 9, table.closed.dt.year < CLOSED + 3
    names = sorted(table.index[~too_late & ~too_early])
    rng = np.random.default_rng([SEED, zlib.crc32(agency.encode())])
    rows = []
    for gauge in rng.permutation(names)[:TRIES]:
        try:
            rows.append(test(gauge))
        except Exception as error:  # A failure counts as well.
            rows.append(
                {"gauge": gauge, "tested": True, "problem": f"{type(error).__name__}: {error}"}
            )
        pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8")
        good = sum(row.get("tested", False) for row in rows)
        print(f"{len(rows)} tried, {good} tested", flush=True)
        if good == GAUGES:
            break


PLACES = {
    "at_ehyd": "Austria",
    "au_bom": "Australia",
    "be_wal": "Belgium (Wallonia)",
    "ch_foen": "Switzerland",
    "co_ideam": "Colombia",
    "cz_chmi": "Czechia",
    "de_bayern": "Germany (Bavaria)",
    "de_niwis": "Germany (other states)",
    "ee_est": "Estonia",
    "fi_syke": "Finland",
    "fr_hubeau": "France",
    "ie_opw": "Ireland",
    "it_arpae": "Italy (Emilia-Romagna)",
    "se_smhi": "Sweden",
    "si_arso": "Slovenia",
    "uk_nrfa": "Britain",
    "usgs_nwis": "United States",
}


def tables(paths: list[str]) -> None:
    """The results in the form of README.md. Every number is the middle one of the gauges."""
    # Windows leaves it to the program to find out what *.csv stands for.
    paths = [found for path in paths for found in sorted(glob.glob(path)) or [path]]
    every = pd.concat([pd.read_csv(path) for path in paths], ignore_index=True)
    rows = every[every.tested.eq(True)].copy()
    empty = rows[rows.closed_off.isna()]
    rows["place"] = rows.gauge.str.partition(":")[0].map(PLACES)
    print(f"{len(every)} tried, {len(rows)} with enough data, {len(empty)} without any estimate:")
    for row in empty.itertuples():
        why = "no gauge can help" if pd.isna(row.problem) else row.problem
        print(f"  {row.gauge} {row.name}: {why}")

    def show(title: str, columns: dict[str, str]) -> None:
        print(f"\n{title}\n\n| | gauges | {' | '.join(columns)} |")
        print("|---" * (len(columns) + 2) + "|")
        groups = [*rows.groupby("place"), ("**All**", rows)]
        for place, some in groups:
            middle = [some[name].median() for name in columns.values()]
            middle = ["" if np.isnan(number) else f"{number:.0f}%" for number in middle]
            print(
                f"| {place} | {some[next(iter(columns.values()))].count()} | {' | '.join(middle)} |"
            )

    def spread(made: str, others: list[str]) -> None:
        low, middle, high = rows[made].quantile([0.25, 0.5, 0.75])
        print(f"\n{made}: {middle:.1f}%, half of the gauges between {low:.1f}% and {high:.1f}%")
        picks = np.random.default_rng(SEED).integers(0, len(rows), (2000, len(rows)))
        again = np.nanpercentile(np.nanmedian(rows[made].to_numpy()[picks], axis=1), [2.5, 97.5])
        print(f"  with other gauges, the middle could be {again[0]:.1f}% to {again[1]:.1f}%")
        for other in others:
            both = rows[[made, other]].dropna()
            better = (both[made] < both[other]).mean() * 100
            theirs = both[other].median()
            print(f"  better than {other} ({theirs:.1f}%) at {better:.0f}% of the gauges")

    rows["empty_share"] = rows.empty_days / rows.hidden_days * 100
    show(
        "Closed since 2014",
        {
            "regauge": "closed_off",
            "regauge expected": "closed_expected",
            "nearest gauge": "nearest_off",
            "usual flow of the day": "usual_off",
            "range holds": "closed_inside",
        },
    )
    spread("closed_off", ["nearest_off", "usual_off"])
    print(
        f"  the real error and the expected one: rank correlation "
        f"{rows.closed_off.rank().corr(rows.closed_expected.rank()):.2f}"
    )
    print(
        f"  mean flow off by {rows.closed_mean.abs().median():.1f}%, "
        f"{rows.empty_share.mean():.1f}% of the days empty, "
        f"{rows.closed_seconds.median():.0f} seconds per gauge"
    )
    print("\nHoles\n\n| days | regauge | straight line |\n|---|---|---|")
    for days in sorted(HOLES):
        made, line = rows[f"holes_{days}_off"].median(), rows[f"line_{days}_off"].median()
        print(f"| {days} | {made:.1f}% | {line:.1f}% |")
    print(f"\nrange holds on {rows.holes_inside.median():.0f}% of these days")
    show(
        "Never a gauge",
        {
            "regauge": "never_off",
            "regauge expected": "never_expected",
            "nearest gauge by land": "never_nearest_off",
            "range holds": "never_inside",
        },
    )
    spread("never_off", ["never_nearest_off"])
    print(f"  mean flow off by {rows.never_mean.abs().median():.1f}%")
    if "never_problem" in rows:
        for row in rows[rows.never_problem.notna()].itertuples():
            print(f"  {row.gauge}: {row.never_problem}")


if __name__ == "__main__":
    if sys.argv[1] == "--tables":
        tables(sys.argv[2:])
    else:
        ask(*sys.argv[1:])
