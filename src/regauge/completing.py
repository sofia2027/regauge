"""Completing the record of a gauge, or making one for a place that never had a gauge."""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import estimating, filling, finding, loading, record, tables

#: Gauges are loaded this many at a time,
AT_A_TIME = 6
#: until this many can help on nearly every day,
ENOUGH = 4
#: or this many were tried.
MOST = 24
#: More helpers or more years make hardly any difference, see benchmarks/README.md.
YEARS_TO_LEARN = 15
#: A gauge with so many times more or less water than the map has for the river is not on that
#: river, but on a canal next to it. Of the other gauges, 1 in 50 is so far off.
OFF_THE_MAP = 5


def complete(
    gauge: str, start=None, end=None, *, hide=None, helpers=None, leave_out=(), progress=True
) -> record.Record:
    """Complete the flow record of a gauge with the help of its neighbours.

    The gauge's own record and the flow of its neighbours come from RivRetrieve, and gaugelink
    knows who the neighbours are. Look up the id of a gauge with :func:`gauges`.

    Without ``start`` and ``end``, the days between the first and the last measured one are
    completed. With ``end="today"``, the record goes on after the gauge has closed, and with a
    ``start`` it begins before the gauge was opened. Write them like 1990, "1990-05" or
    "1990-05-17".

    ``hide=(first, last)`` hides measured days and estimates them as well, so that you can see
    how good the estimates are.

    ``helpers`` is a list of gauges to use instead of those that are found, and ``leave_out`` a
    list of gauges that must not help.
    """
    here = finding.look_up(gauge)
    today = tables.today()
    first = loading.FIRST_YEAR.get(here.provider_id, 1800)
    if start is not None:
        first = min(first, tables.day(start).year)
    flow, problems = loading.flows([gauge], range(first, today.year + 1), progress=progress)
    if gauge in problems:
        raise RuntimeError(f"The record of {gauge} can't be loaded: {problems[gauge]}")
    if gauge not in flow:
        raise ValueError(
            f"There is no daily flow of {gauge!r} ({here.station_name}). "
            "It may only measure the water level."
        )
    flow = flow[gauge]
    flow = flow[flow.first_valid_index() : flow.last_valid_index()]
    asked = filling.ask(flow, start, end, hide)

    notes = []
    closed = flow.index[-1]
    if end is None and closed < today - pd.DateOffset(years=2):
        notes.append(
            f'The gauge stopped on {closed:%Y-%m-%d}. With end="today", the record goes on.'
        )
    flows, about = pd.DataFrame(index=flow.index), pd.DataFrame(columns=["gauge"])
    if asked.wanted.any():
        if helpers is None:
            about = finding.for_gauge(gauge)[1]
        else:
            about = finding.named(gauge, _list(helpers))
        about = about[~about.gauge.isin(_list(leave_out))]
        flows, more = _helpers_of(asked, about, progress)
        notes += more
    names = {"gauge": gauge, "name": here.station_name, "unit": "m³/s", "notes": notes}
    return asked.answer(asked.rebuild(flows), _describe(about, flows), **names)


def at(
    lat: float,
    lon: float,
    start=None,
    end=None,
    *,
    area_km2: float | None = None,
    river: str | None = None,
    leave_out=(),
    progress=True,
) -> record.Record:
    """The daily flow at a place that never had a gauge, estimated from the gauges around it.

    Without ``start`` and ``end``, you get the last thirty years.

    The place is put on the nearest river that fits. If you know how much land drains to it, or
    the name of the river, say so with ``area_km2`` and ``river``: that makes the choice surer.

    With no record to learn from, the flow of the neighbours can only be scaled. So this is less
    exact than :func:`complete`, and nothing can be hidden to test it.
    """
    last = tables.today() if end is None else tables.day(end, last=True)
    thirty_years = last - pd.DateOffset(years=30) + pd.Timedelta(days=1)
    first = thirty_years if start is None else tables.day(start)
    tables.check_order(first, last)
    place, about = finding.for_place(float(lat), float(lon), area_km2, river)
    about = about[~about.gauge.isin(_list(leave_out))].sort_values("expected", kind="stable")
    days = pd.date_range(first, last, name="date")
    order = about.gauge[_open(about, days)].tolist()

    def enough(flows: pd.DataFrame) -> bool:
        return (_on_the_river(flows, about).notna().sum(axis=1) >= ENOUGH).mean() > 0.9

    loaded, notes = _load(order, range(first.year, last.year + 1), enough, progress)
    flows = _on_the_river(loaded, about).reindex(days)
    canals = loaded.columns.difference(flows.columns).tolist()
    if canals:
        notes.append(
            f"Without {_and(canals)}: there is too little or too much water for the river."
        )
    for name in about.gauge[(about["where"] == "same place") & about.gauge.isin(flows.columns)]:
        notes.append(f"{name} measures right there: see regauge.complete({name!r}).")
    if place.note:
        notes.append(place.note)
    numbers = about.set_index("gauge").loc[flows.columns]
    everything = np.ones(len(days), bool)
    estimate = estimating.borrow(flows, numbers.larger, numbers.expected, everything)
    name = f"{lat:.4f}, {lon:.4f} (drains {place.drains_km2:,.0f} km²)"
    return record.make(
        pd.Series(np.nan, days),
        everything,
        ~everything,
        estimate,
        _describe(about, flows),
        name=f"{river} at {name}" if river else name,
        unit="m³/s",
        notes=notes,
    )


def _helpers_of(asked: filling.Asked, about: pd.DataFrame, progress: bool):
    """The flow of the gauges that can help on the wanted days, and what to tell the user."""
    calendar = asked.flow.index
    wanted, known = calendar[asked.wanted], calendar[asked.flow.notna() & ~asked.hidden]
    years = _years(wanted, known)
    known = known[known.year.isin(years)]
    could = _open(about, wanted) & _open(about, known, estimating.LEAST_DAYS)

    def enough(flows: pd.DataFrame) -> bool:
        there = flows.notna()
        teachers = there.columns[there.loc[known].sum() >= estimating.LEAST_DAYS]
        return (there.loc[wanted, teachers].sum(axis=1) >= ENOUGH).mean() > 0.9

    return _load(about.gauge[could].tolist(), years, enough, progress)


def _years(wanted: pd.DatetimeIndex, known: pd.DatetimeIndex) -> list[int]:
    """The years with wanted days, and the ones closest to them to learn from."""
    needed = np.unique(wanted.year)
    days = known.year.value_counts().sort_index()
    away = [np.abs(needed - year).min() for year in days.index]
    days = days.iloc[np.argsort(away, kind="stable")]
    before = days.cumsum() - days
    learn = days.index[before < YEARS_TO_LEARN * 365]
    return sorted({*needed.tolist(), *learn.tolist()})


def _load(order: list[str], years, enough, progress: bool) -> tuple[pd.DataFrame, list[str]]:
    """Load gauges, the most promising first, until there are enough."""
    flows, problems = None, {}
    order = order[:MOST]
    while order:
        batch, order = order[:AT_A_TIME], order[AT_A_TIME:]
        found, wrong = loading.flows(batch, years, progress=progress)
        flows = found if flows is None else flows.join(found)
        problems |= wrong
        if enough(flows):
            break
        # An agency that gave nothing at all won't do so the next time.
        silent = {_agency(name) for name in wrong} - {_agency(name) for name in found}
        order = [name for name in order if _agency(name) not in silent]
    flows = pd.DataFrame() if flows is None else flows
    notes = []
    for problem in dict.fromkeys(problems.values()):
        names = [name for name in problems if problems[name] == problem]
        without, part = [n for n in names if n not in flows], [n for n in names if n in flows]
        notes += [f"Without {_and(without)}: {problem}"] if without else []
        notes += [f"Only a part of {_and(part)}: {problem}"] if part else []
    return flows, notes


def _on_the_river(flows: pd.DataFrame, about: pd.DataFrame) -> pd.DataFrame:
    """The gauges with about as much water as the map has for the river that they were put on.

    Where that is nobody, as in a desert, it is the map that is wrong. And where a river splits,
    the map doesn't know. Then the gauge with the most water for its size is the measure: a canal
    has less than the river next to it.
    """
    about = about.set_index("gauge").reindex(flows.columns)
    water = flows.mean()
    with np.errstate(divide="ignore"):
        off = np.log(water / about.usual).abs()
        here = np.log(water * about.larger)
    fits = off <= np.log(OFF_THE_MAP)
    if fits.any():
        return flows.loc[:, fits | about.usual.isna()]
    return flows.loc[:, ~(here < here.max() - np.log(OFF_THE_MAP))]


def _open(about: pd.DataFrame, days: pd.DatetimeIndex, least: int = 1) -> np.ndarray:
    """Which gauges were open on some of the days, as far as their agencies tell."""
    begin = np.where(about.opened.isna(), 0, days.searchsorted(about.opened.fillna(days[0])))
    after = days.searchsorted(about.closed.fillna(days[-1]), side="right")
    return after - begin >= least


def _describe(about: pd.DataFrame, flows: pd.DataFrame) -> pd.DataFrame:
    """The helpers as the user sees them."""
    about = about.set_index("gauge", drop=False).reindex(flows.columns)
    if about.empty:
        return pd.DataFrame(columns=["gauge", "name", "where", "drains_km2"], index=flows.columns)
    ways = {"upstream": "km upstream", "downstream": "km downstream", "close by": "km away"}
    where = [
        f"{km:.{0 if km >= 10 else 1}f} {ways[way]}" if way in ways else way
        for way, km in zip(about["where"], about.km)
    ]
    return about[["gauge", "name"]].assign(where=where, drains_km2=about.drains_km2.round(1))


def _list(names) -> list[str]:
    return [names] if isinstance(names, str) else list(names)


def _agency(gauge: str) -> str:
    return gauge.partition(":")[0]


def _and(names: list[str], most: int = 3) -> str:
    """A list in words."""
    if len(names) > most:
        names = [*names[: most - 1], f"{len(names) - most + 1} more"]
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)
