"""Gauges and their flow, from RivRetrieve, the library that asks the agencies.

Everything that regauge has to know about RivRetrieve and the agencies is in this file.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import cache

import numpy as np
import pandas as pd
from tqdm.auto import tqdm

from . import tables

#: Not measured: the flow as it would be if nobody used the water, and the flow of canals.
_NOT_MEASURED = ("ndf", "discharge_natural_daily_mean", "discharge_canal_daily_mean")
#: The same flow again, for days that begin at nine in the morning.
_TWICE = ("discharge_daily_mean_09hr",)
#: Hub'Eau answers in pages, and RivRetrieve 0.3.2 only gets the first one. A page has room for
#: one gauge and five years.
_YEARS_PER_PAGE = {"fr_hubeau": 5}
#: These lists say when a gauge was opened and closed.
_OPEN = {
    "fr_hubeau": ("date_ouverture_station", "date_fermeture_station"),
    "uk_nrfa": ("opened", "closed"),
}

#: What has been loaded since Python was started: from when to when, and the flow.
_memory: dict[str, tuple[pd.Timestamp, pd.Timestamp, pd.Series]] = {}


@cache
def gauges() -> pd.DataFrame:
    """All gauges that publish a daily flow, with an id like "usgs_nwis:04216418" as the index."""
    rr = _rivretrieve()
    listed = rr.metadata(rr.find(quantity="discharge", frequency="P1D", on_issue="ignore"))
    table = pd.DataFrame(listed.to_dict(as_series=False))
    table.index = pd.Index(table.provider_id + ":" + table.station_id, name="gauge")
    for column in ("opened", "closed"):
        table[column] = pd.Series(pd.NaT, table.index, dtype="datetime64[ns]")
    for provider, sources in _OPEN.items():
        found = rr.find(provider=provider, quantity="discharge", frequency="P1D", on_issue="ignore")
        dates = rr.metadata(found, extra=list(sources))
        names = [f"{provider}:{station}" for station in dates["station_id"].to_list()]
        for column, source in zip(("opened", "closed"), sources):
            days = [_listed(text, last=column == "closed") for text in dates[source].to_list()]
            table.loc[names, column] = pd.Series(days, names, dtype="datetime64[ns]")
    return table


@cache
def _listed(text: str | None, last: bool) -> pd.Timestamp:
    """A date as it is in the lists: "1945", "2010-04", "1983-12-31" or "1985-11-01T00:00:00Z"."""
    return tables.day(text[:10], last=last) if text else pd.NaT


def flows(names, start: pd.Timestamp, end: pd.Timestamp, *, progress: bool = True):
    """The measured flow of some gauges in m³/s, as a table with one column per gauge that has any.

    Also gives a dict that says what went wrong, by agency.
    """
    missing = [name for name in dict.fromkeys(names) if not _remembered(name, start, end)]
    problems = {}
    by_provider: dict[str, list[str]] = {}
    for name in missing:
        provider, _, station = name.partition(":")
        by_provider.setdefault(provider, []).append(station)
    with tqdm(total=len(missing), desc="Loading flows", unit="gauge", disable=not progress) as bar:
        for provider, stations in by_provider.items():
            found, problem = _load(provider, stations, start, end)
            if problem:
                problems[provider] = problem
            else:
                for station in stations:
                    name = f"{provider}:{station}"
                    _memory[name] = start, end, found.get(name, pd.Series(dtype=float))
            bar.update(len(stations))
    calendar = pd.date_range(start, end, name="date")
    known = {name: _memory[name][2].reindex(calendar) for name in names if name in _memory}
    known = {name: flow for name, flow in known.items() if flow.notna().any()}
    return pd.DataFrame(known, index=calendar), problems


def _remembered(name: str, start: pd.Timestamp, end: pd.Timestamp) -> bool:
    return name in _memory and _memory[name][0] <= start and _memory[name][1] >= end


def _load(provider: str, stations: list[str], start, end) -> tuple[dict, str | None]:
    """The flows of some gauges of one agency, and what went wrong."""
    names = [f"{provider}:{station}" for station in stations]
    questions = _questions(provider, stations, start, end, _dates(names))
    parts: dict[str, list[pd.Series]] = {}
    with ThreadPoolExecutor(4) as pool:
        for answer in as_completed([pool.submit(_ask, provider, *asked) for asked in questions]):
            try:
                found, problem = answer.result()
            except Exception as error:  # Whatever goes wrong at one agency, go on with the others.
                found, problem = {}, f"did not answer ({type(error).__name__}: {error})"
            if problem:
                return {}, problem
            for name, flow in found.items():
                parts.setdefault(name, []).append(flow)
    return {name: pd.concat(flows).sort_index() for name, flows in parts.items()}, None


def _dates(names: list[str]) -> dict:
    """When the gauges were open, by station. Often unknown."""
    table = gauges().reindex(names)
    return dict(zip([n.partition(":")[2] for n in names], zip(table.opened, table.closed)))


def _questions(provider: str, stations: list[str], start, end, dates: dict) -> list[tuple]:
    """The gauges and periods to ask an agency for."""
    years = _YEARS_PER_PAGE.get(provider)
    if years is None:
        return [(stations, start, end)]
    questions = []
    for station in stations:
        opened, closed = dates.get(station, (pd.NaT, pd.NaT))
        spare = pd.DateOffset(years=1)
        first = start if pd.isna(opened) else max(start, opened - spare)
        last = end if pd.isna(closed) else min(end, closed + spare)
        while first <= last:
            until = min(first + pd.DateOffset(years=years) - pd.Timedelta(days=1), last)
            questions.append(([station], first, until))
            first = until + pd.Timedelta(days=1)
    return questions


def _ask(provider: str, stations: list[str], start, end) -> tuple[dict, str | None]:
    """Ask an agency one question. Gives the flow by gauge, and what went wrong."""
    rr = _rivretrieve()
    access = dict(rr.providers().select("provider_id", "access").rows())
    if access.get(provider, "open").startswith("missing"):
        keys = access[provider].removeprefix("missing ")
        return {}, f"wants a free key ({keys}), see the guide of RivRetrieve"
    series = _series(rr, provider, stations)
    if series.empty:
        return {}, None
    chosen = rr.pick(
        rr.find(provider=provider, on_issue="ignore"),
        series_id=series.series_id.tolist(),
        on_issue="ignore",
    )
    period = {"start": f"{start:%Y-%m-%d}", "end": f"{end:%Y-%m-%d}"}
    result = rr.fetch(chosen, **period, on_issue="ignore")
    table = result.to_polars()
    if table.height:
        return _by_gauge(provider, table), None
    for issue in result.issues:
        if issue.code == "bulk.store_missing":
            load = f'rivretrieve.download("{provider}")'
            return {}, f"gives all its flows as one large file. Load it once with {load}"
        if issue.code in ("source.unsupported_structure", "source.acquisition_incomplete"):
            return {}, f"gave an answer that RivRetrieve can't read ({issue.message})"
    return {}, None


def _series(rr, provider: str, stations: list[str]) -> pd.DataFrame:
    """The daily flows of some gauges: average of the day, and measured."""
    found = rr.find(provider=provider, quantity="discharge", frequency="P1D", on_issue="ignore")
    columns = ["station_id", "series_id", "product_id", "statistic", "description"]
    table = rr.series(rr.pick(found, station=stations, on_issue="ignore")).select(columns)
    table = pd.DataFrame(table.to_dict(as_series=False), columns=columns)
    made_up = table.description.astype(str).str.contains("regression", case=False)
    table = table[~made_up & ~table.product_id.isin(_NOT_MEASURED + _TWICE)]
    average = table.statistic == "mean"
    # Some agencies don't say whether it is the average. Take it if there is nothing better.
    unknown = table.statistic.isna() & ~table.station_id.isin(table.station_id[average])
    return table[average | unknown].reset_index(drop=True)


def _by_gauge(provider: str, table) -> dict[str, pd.Series]:
    """One flow per gauge from the long table that RivRetrieve gives."""
    table = table.filter((table["unit"] == "m3/s") & table["value"].is_not_null())
    frame = pd.DataFrame(
        {
            "station": table["station_id"].to_list(),
            "series": table["series_id"].to_list(),
            # Times are in UTC. Midnight in Switzerland is 23:00 of the day before.
            "date": pd.DatetimeIndex(table["time"].to_numpy()).round("D"),
            "value": np.asarray(table["value"].to_numpy(), dtype=float),
        }
    )
    result = {}
    for station, rows in frame.groupby("station"):
        longest = rows.series.value_counts().index[0]
        rows = rows[rows.series == longest].drop_duplicates("date", keep="last")
        result[f"{provider}:{station}"] = rows.set_index("date").value.sort_index()
    return result


def _rivretrieve():
    try:
        import rivretrieve
    except ImportError:
        raise ImportError(
            "Loading flows takes RivRetrieve, which needs Python 3.13 or newer: "
            "pip install rivretrieve. With your own tables, regauge.fill() works without it."
        ) from None
    return rivretrieve
