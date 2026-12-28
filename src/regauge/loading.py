"""Gauges and their flow, from RivRetrieve, the library that asks the agencies.

Everything that regauge has to know about RivRetrieve and the agencies is in this file.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import cache
from importlib import resources
from operator import itemgetter

import numpy as np
import pandas as pd
from tqdm.auto import tqdm

from . import tables

#: Not measured: the flow as it would be if nobody used the water, and the flow of canals.
_NOT_MEASURED = ("ndf", "discharge_natural_daily_mean", "discharge_canal_daily_mean")
#: The same flow again, for days that begin at nine in the morning.
_TWICE = ("discharge_daily_mean_09hr",)
#: Not the average of the day, but its lowest and highest flow.
_NOT_AVERAGE = ("minimum", "maximum")
#: Values that nobody has checked yet. They only count on days without a checked one.
_NOT_CHECKED = ("discharge_daily_mean_bruto", "discharge_daily_mean_realtime")
#: The Amazon never had half as much, in m³/s. Some agencies write 999999999 for a missing value.
_IMPOSSIBLE = 1_000_000
#: Two pieces of a record are the same water if they differ less than this on most days.
_SAME = 0.05
#: How many years to ask for in one question. Hub'Eau answers in pages, and RivRetrieve 0.3.2 only
#: gets the first one. The largest page that Hub'Eau allows has room for fifty years of one gauge.
#: The others take so long that the bar should move in between.
_YEARS_AT_ONCE = {
    "ar_ina": 20,
    "ar_snih": 20,
    "cz_chmi": 10,
    "de_bayern": 25,
    "fr_hubeau": 50,
    "it_piemonte": 1,
    "lt_lhmt": 1,
    "pe_senamhi": 1,
}
_ROWS_PER_PAGE = {"fr_hubeau": 20_000}
#: Australia's service fails if one answer has more than about three hundred years of flow, all
#: gauges counted together.
_GAUGE_YEARS_AT_ONCE = {"au_bom": 240}
#: Agencies that take a request for every month, year or ten years. Their flows begin later than
#: 1800, and asking for all the years before would take minutes.
FIRST_YEAR = {
    "ar_ina": 1900,
    "ar_snih": 1900,
    "cz_chmi": 1900,
    "de_bayern": 1900,
    "es_aca": 1900,
    "it_piemonte": 1990,
    "lt_lhmt": 2000,
    "nl_rws": 1900,
    "pe_senamhi": 2010,
    "uk_ea": 1880,
}
#: This agency publishes the flow at eight in the morning, not the average of the day.
_NO_AVERAGE = "bg_nimh"
#: These lists say when a gauge was opened and closed. For some others, that is in years.csv.
_OPEN = {
    "fr_hubeau": ("date_ouverture_station", "date_fermeture_station"),
    "uk_nrfa": ("opened", "closed"),
}

_UNKNOWN = pd.NaT, pd.NaT
#: What RivRetrieve says when an agency gives two different flows for one day. It then refuses
#: everything that was asked for this gauge.
_TWO_FLOWS = re.compile(r"duplicate timestamp conflict at (\d{4}-\d\d-\d\d)")
#: Go around so many of these days, each time with two more questions. Megen on the Meuse has two. A
#: canal in Smeermaas has hundreds: a value every ten minutes, each called the day's average.
_AT_MOST = 2
#: RivRetrieve looks so much further than the period that it is asked for.
_FURTHER = pd.Timedelta(days=2)
#: The more years these agencies are asked for, the longer they take. The others send whole
#: records, or need as long for one year as for fifty.
_BY_THE_YEAR = (
    "ar_ina",
    "ar_snih",
    "cz_chmi",
    "de_bayern",
    "it_piemonte",
    "lt_lhmt",
    "nl_rws",
    "pe_senamhi",
    "usgs_nwis",
)

#: What has been loaded since Python was started: which years, and the flow.
_memory: dict[str, tuple[frozenset[int], pd.Series]] = {}
#: Gauges with two flows for one day: which years were asked for, and what to say about it. Asking
#: again would not help.
_contradicting: dict[str, list[tuple[set[int], str]]] = {}


@cache
def gauges() -> pd.DataFrame:
    """All gauges that publish a daily flow, with an id like "usgs_nwis:04216418" as the index."""
    rr = _rivretrieve()
    listed = rr.metadata(rr.find(quantity="discharge", frequency="P1D", on_issue="ignore"))
    table = pd.DataFrame(listed.to_dict(as_series=False))
    table.index = pd.Index(table.provider_id + ":" + table.station_id, name="gauge")
    for column in ("opened", "closed"):
        table[column] = pd.Series(pd.NaT, table.index, dtype="datetime64[ns]")

    def write(names, **texts) -> None:
        for column, dates in texts.items():
            days = [_listed(text, last=column == "closed") for text in dates]
            table.loc[names, column] = pd.Series(days, names, dtype="datetime64[ns]")

    for provider, (opened, closed) in _OPEN.items():
        found = rr.find(provider=provider, quantity="discharge", frequency="P1D", on_issue="ignore")
        dates = rr.metadata(found, extra=[opened, closed])
        names = [f"{provider}:{station}" for station in dates["station_id"].to_list()]
        write(names, opened=dates[opened].to_list(), closed=dates[closed].to_list())
    # Made by tools/years_of_flow.py. Without a first year, the gauge never measured a flow.
    with resources.files(__package__).joinpath("years.csv").open(encoding="utf-8") as file:
        years = pd.read_csv(file, index_col="gauge", dtype=str, keep_default_na=False)
    years = years[years.index.isin(table.index)]
    write(years.index, opened=years["first"], closed=years["last"])
    never = years.index[years["first"] == ""]
    return table[~table.index.isin(never) & (table.provider_id != _NO_AVERAGE)]


@cache
def _listed(text: str | None, last: bool) -> pd.Timestamp:
    """A date as it is in the lists: "1945", "2010-04", "1983-12-31" or "1985-11-01T00:00:00Z"."""
    return tables.day(text[:10], last=last) if text else pd.NaT


def agency(provider: str) -> str:
    """The full name of an agency."""
    creators = _rivretrieve().describe(provider)["creator"]
    return " and ".join(one["name"] for one in creators if one["name"] != "RivRetrieve")


def flows(names, years, *, progress: bool = True) -> tuple[pd.DataFrame, dict[str, str]]:
    """The measured flow of some gauges in some years in m³/s.

    Gives a table with one column per gauge that has any flow, and a dict that says, by gauge,
    what went wrong.
    """
    names, years = list(dict.fromkeys(names)), sorted(set(years))
    nothing = frozenset(), pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    missing = [name for name in names if not _memory.get(name, nothing)[0].issuperset(years)]
    found, problems = _load(missing, years, progress)
    for name in missing:
        before, flow = _memory.get(name, nothing)
        found[name] = _join([flow, *found.get(name, [])])
        if _TWO_FLOWS.search(problems.get(name, "")):
            _contradicting.setdefault(name, []).append((set(years), problems.pop(name)))
        if name not in problems:
            _memory[name] = before | set(years), found[name]
    for name in names:
        for when, problem in _contradicting.get(name, []):
            if not when.isdisjoint(years):
                problems[name] = problem
    calendar = pd.date_range(f"{years[0]}-01-01", f"{years[-1]}-12-31", name="date")
    table = {}
    for name in names:
        flow = found[name] if name in found else _memory[name][1]
        flow = flow.reindex(calendar)
        if flow.notna().any():
            table[name] = flow
    return pd.DataFrame(table, index=calendar), problems


def _join(parts: list[pd.Series]) -> pd.Series:
    parts = [part for part in parts if len(part)] or parts[:1]
    flow = pd.concat(parts).sort_index()
    return flow[~flow.index.duplicated()]


def _load(names: list[str], years: list[int], progress: bool) -> tuple[dict, dict]:
    """Ask the agencies, several at a time. RivRetrieve knows how much each of them can take."""
    stations: dict[str, list[str]] = {}
    for name in names:
        provider, _, station = name.partition(":")
        stations.setdefault(provider, []).append(station)
    questions = [
        (provider, *question)
        for provider, asked in stations.items()
        for question in _questions(provider, asked, years, _dates(provider, asked))
    ]
    parts: dict[str, list[pd.Series]] = {}
    problems: dict[str, str] = {}
    bar = tqdm(
        total=sum(len(asked) for _, asked, *_ in questions),
        desc="Loading flows",
        bar_format="{desc} {percentage:3.0f}% |{bar}| {elapsed}",
        disable=not (progress and questions),
    )
    failed: dict[str, str] = {}

    def ask(provider: str, asked: list[str], start, end) -> tuple[dict, dict]:
        message = failed.get(provider)
        if message is None:
            try:
                found, wrong = _ask(provider, asked, start, end)
            except Exception as error:  # Whatever goes wrong at one agency, go on with the others.
                message = f"{provider} did not answer ({type(error).__name__}: {error})."
            else:
                if found or not wrong:
                    return found, wrong
                message = next(iter(wrong.values()))
            failed[provider] = message
        return {}, {f"{provider}:{station}": message for station in asked}

    pool = ThreadPoolExecutor(4)
    try:
        jobs = {pool.submit(ask, *question): question for question in questions}
        for job in as_completed(jobs):
            asked = jobs[job][1]
            found, wrong = job.result()
            problems.update(wrong)
            for name, flow in found.items():
                parts.setdefault(name, []).append(flow)
            bar.update(len(asked))
    finally:
        bar.close()
        pool.shutdown(wait=False, cancel_futures=True)
    return parts, problems


def _dates(provider: str, stations: list[str]) -> dict:
    """When some gauges were opened and closed, by station. Often unknown."""
    table = gauges().reindex([f"{provider}:{station}" for station in stations])
    return dict(zip(stations, zip(table.opened, table.closed)))


def _questions(provider: str, stations: list[str], years: list[int], dates: dict) -> list[tuple]:
    """The gauges and periods to ask an agency for."""
    runs = _runs(years) if provider in _BY_THE_YEAR else [(years[0], years[-1])]
    at_once = _YEARS_AT_ONCE.get(provider)
    if provider in _GAUGE_YEARS_AT_ONCE:
        at_once = max(1, _GAUGE_YEARS_AT_ONCE[provider] // len(stations))
    questions = []
    for first, last in runs:
        # Water takes some days from one gauge to the next, so ask for some days more.
        start = pd.Timestamp(first, 1, 1) - pd.Timedelta(days=10)
        end = min(pd.Timestamp(last, 12, 31) + pd.Timedelta(days=10), tables.today())
        periods = {
            station: _open(*dates.get(station, _UNKNOWN), start, end) for station in stations
        }
        periods = {station: period for station, period in periods.items() if period[0] <= period[1]}
        if not periods:
            continue
        start = min(start for start, _ in periods.values())
        end = max(end for _, end in periods.values())
        while start <= end:
            until = end
            if at_once:
                until = min(start + pd.DateOffset(years=at_once) - pd.Timedelta(days=1), end)
            questions.append((list(periods), start, until))
            start = until + pd.Timedelta(days=1)
    return questions


def _runs(years: list[int]) -> list[tuple[int, int]]:
    """Years that follow each other. One or two that are not needed don't break the row."""
    breaks = [i for i in range(1, len(years)) if years[i] - years[i - 1] > 3]
    return [(years[i], years[j - 1]) for i, j in zip([0, *breaks], [*breaks, len(years)])]


def _open(opened, closed, start, end) -> tuple[pd.Timestamp, pd.Timestamp]:
    """The part of a period in which a gauge was open, and a year more: the lists aren't exact."""
    spare = pd.DateOffset(years=1)
    start = start if pd.isna(opened) else max(start, opened - spare)
    return start, end if pd.isna(closed) else min(end, closed + spare)


def _ask(provider: str, stations: list[str], start, end, around=_AT_MOST) -> tuple[dict, dict]:
    """Ask an agency one question. Gives the flow by gauge, and by gauge what went wrong.

    Goes ``around`` so many days for which the agency gives two different flows.
    """
    rr = _rivretrieve()

    def everywhere(message: str) -> dict[str, str]:
        return {f"{provider}:{station}": message for station in stations}

    access = dict(rr.providers().select("provider_id", "access").rows())
    if access.get(provider, "open").startswith("missing"):
        keys = access[provider].removeprefix("missing ")
        message = f"{provider} wants a free key ({keys}). RivRetrieve's guide says how to get it."
        return {}, everywhere(message)
    series = _series(rr, provider, stations)
    if series.empty:
        return {}, {}
    kind = {"quantity": "discharge", "frequency": "P1D"}
    if (series.statistic == "mean").all():
        kind["statistic"] = "mean"
    # Not by the ids of the series: in Australia and Catalonia they are not those of the list.
    found = rr.find(provider=provider, **kind, on_issue="ignore")
    chosen = rr.pick(found, station=series.station_id.unique().tolist(), on_issue="ignore")
    # A day begins at midnight at the gauge, which can be the evening before in the answer.
    one_day = pd.Timedelta(days=1)
    first, last = start - one_day, end
    period = {"start": f"{first:%Y-%m-%d}", "end": f"{last:%Y-%m-%d}"}
    policy = rr.RequestPolicy(page_size=_ROWS_PER_PAGE.get(provider))
    result = rr.fetch(chosen, **period, on_issue="ignore", policy=policy)
    problems, two_flows = {}, {}
    for issue in result.issues:
        if issue.code == "bulk.store_missing":
            load = f'rivretrieve.download("{provider}")'
            message = f"{provider} gives all its flows as one large file. Load it once with {load}."
            return {}, everywhere(message)
        if issue.severity == "error":
            message = f"{provider} did not give all of it ({issue.message.rstrip('.')})."
            station = (issue.details or {}).get("station_id")
            clash = _TWO_FLOWS.search(issue.message)
            day = pd.Timestamp(clash[1]) if clash else pd.NaT
            if station and around and first - _FURTHER <= day <= last + _FURTHER:
                two_flows[station] = day
            else:
                problems |= {f"{provider}:{station}": message} if station else everywhere(message)
    wanted = set(zip(series.station_id, series.product_id))
    table = result.to_polars()
    if series.attrs["not_wanted"]:
        table = table.filter(~table["series_id"].is_in(series.attrs["not_wanted"]))
    flows = _by_gauge(provider, table, wanted)
    for station, day in two_flows.items():
        # Nobody knows which of the two is right, but the years before and after it are fine.
        parts = []
        away = _FURTHER + one_day
        for begin, until in ((start, day - away), (day + away + one_day, end)):
            if begin <= until:
                part, wrong = _ask(provider, [station], begin, until, around - 1)
                parts += part.values()
                problems |= wrong
        if parts:
            flows[f"{provider}:{station}"] = _join(parts)
    return flows, problems


def _series(rr, provider: str, stations: list[str]) -> pd.DataFrame:
    """The daily flows of some gauges: average of the day, and measured."""
    found = rr.find(provider=provider, quantity="discharge", frequency="P1D", on_issue="ignore")
    columns = ["station_id", "series_id", "product_id", "published_id", "statistic", "description"]
    table = rr.series(rr.pick(found, station=stations, on_issue="ignore")).select(columns)
    table = pd.DataFrame(table.to_dict(as_series=False), columns=columns)
    calculated = table.description.astype(str).str.contains("regression", case=False)
    not_wanted = calculated | table.published_id.isin(_NOT_AVERAGE)
    good = table[~not_wanted & ~table.product_id.isin(_NOT_MEASURED + _TWICE)]
    average = good.statistic == "mean"
    # Some agencies don't say whether it is the average. Take it if there is nothing better.
    unknown = good.statistic.isna() & ~good.station_id.isin(good.station_id[average])
    good = good[average | unknown].reset_index(drop=True)
    good.attrs["not_wanted"] = table.series_id[not_wanted].tolist()
    return good


def _by_gauge(provider: str, table, wanted: set[tuple[str, str]]) -> dict[str, pd.Series]:
    """One flow per gauge from the long table that RivRetrieve gives."""
    table = table.filter((table["unit"] == "m3/s") & (table["value"] < _IMPOSSIBLE))
    frame = pd.DataFrame(
        {
            "station": table["station_id"].to_list(),
            "product": table["product_id"].to_list(),
            "series": table["series_id"].to_list(),
            # Some times are in UTC, where midnight in Switzerland is 22:00 or 23:00 of the day
            # before. Others are at noon of the day itself.
            "date": (pd.DatetimeIndex(table["time"].to_numpy()) + pd.Timedelta("2h")).floor("D"),
            "value": np.asarray(table["value"].to_numpy(), dtype=float),
        }
    )
    pairs = pd.Series(zip(frame.station, frame["product"]), frame.index, dtype=object)
    frame = frame[pairs.isin(wanted)]
    pieces: dict[str, list] = {}
    for (station, product, _), rows in frame.groupby(["station", "product", "series"]):
        piece = rows.groupby("date").value.mean()
        pieces.setdefault(station, []).append((product in _NOT_CHECKED, -len(piece), piece))
    result = {}
    for station, found in pieces.items():
        # Checked values come first, and then the longest piece.
        in_order = sorted(found, key=itemgetter(0, 1))
        result[f"{provider}:{station}"] = _put_together([piece for *_, piece in in_order])
    return result


def _put_together(pieces: list[pd.Series]) -> pd.Series:
    """One record from the pieces in which an agency publishes it, the best piece first.

    There may be one for each instrument that the gauge has had. But a piece that says something
    else on the days that it shares with the others is other water: with a canal added, perhaps.
    """
    flow = pieces[0]
    for piece in pieces[1:]:
        both = flow.index.intersection(piece.index)
        same = (piece[both] - flow[both]).abs() <= _SAME * flow[both].abs()
        if len(both) == 0 or same.mean() > 0.5:
            flow = pd.concat([flow, piece[piece.index.difference(both)]]).sort_index()
    return flow


def _rivretrieve():
    try:
        import rivretrieve
    except ImportError:
        raise ImportError(
            "Loading flows takes RivRetrieve, which needs Python 3.13 or newer: "
            "pip install rivretrieve. With your own tables, regauge.fill() works without it."
        ) from None
    return rivretrieve
