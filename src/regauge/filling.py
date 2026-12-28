"""Completing a record with flows that are already here."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import estimating, record, tables

#: Water takes some days to reach the next gauge, so the days around a hole are looked at as well.
_MARGIN = pd.Timedelta(days=10)


def fill(flow, helpers, *, start=None, end=None, hide=None) -> record.Record:
    """Complete the flow record of a gauge with the flow of other gauges, from your own tables.

    ``flow`` is the average flow of each day: a pandas Series with dates, a pandas or Polars table
    with a column of dates and one of flows, or the path of a CSV file. ``helpers`` is the same
    with one column per gauge. Any unit will do. Good helpers are on the same river, or close by.

    Without ``start`` and ``end``, the days between the first and the last measured one are
    completed. With them, the record goes on after the gauge has closed, or begins before it was
    opened. Write them like 1990, "1990-05" or "1990-05-17", or "today" for the end.

    ``hide=(first, last)`` hides measured days and estimates them as well, so that you can see
    how good the estimates are.
    """
    flow, helpers = tables.flow(flow), tables.flows(helpers)
    asked = ask(flow, start, end, hide)
    # Easily given along with the others, and it would know the hidden days.
    itself = [name for name in helpers if _the_same(flow, helpers[name])]
    helpers = helpers.drop(columns=itself)
    estimate = asked.rebuild(helpers)
    about = pd.DataFrame({"gauge": helpers.columns}, index=helpers.columns)
    notes = [f"Without {name}: that is the gauge itself." for name in itself]
    return asked.answer(estimate, about, notes=notes)


def _the_same(flow: pd.Series, helper: pd.Series) -> bool:
    """Whether a helper has the numbers of the gauge, and none for the days that it missed."""
    days = helper.dropna().index
    return len(days) > 0 and np.array_equal(flow.reindex(days), helper[days])


@dataclass(frozen=True)
class Asked:
    """What has to be done: the measured flow, and the days that are wanted."""

    flow: pd.Series
    wanted: np.ndarray
    hidden: np.ndarray
    inside: np.ndarray

    def rebuild(self, helpers: pd.DataFrame) -> estimating.Estimate:
        return estimating.rebuild(self.flow, helpers.reindex(self.flow.index), self.wanted)

    def answer(self, estimate: estimating.Estimate, about: pd.DataFrame, **names) -> record.Record:
        inside = self.inside
        days = estimating.Estimate(estimate.days[inside], estimate.helpers)
        parts = (self.flow[inside], self.wanted[inside], self.hidden[inside])
        return record.make(*parts, days, about, **names)


def ask(flow: pd.Series, start, end, hide) -> Asked:
    """Which days are wanted, given what the user asked for."""
    first = flow.first_valid_index() if start is None else tables.day(start)
    last = flow.last_valid_index() if end is None else tables.day(end, last=True)
    tables.check_order(first, last)
    calendar = pd.date_range(
        min(first, flow.index[0]) - _MARGIN, max(last, flow.index[-1]) + _MARGIN, name="date"
    )
    flow = flow.reindex(calendar)
    inside = np.asarray((calendar >= first) & (calendar <= last))
    hidden = np.zeros(len(calendar), bool)
    if hide is not None:
        since, until = (hide, hide) if isinstance(hide, (str, int)) else hide
        since, until = tables.day(since), tables.day(until, last=True)
        hidden = inside & (calendar >= since) & (calendar <= until) & flow.notna().to_numpy()
        if not hidden.any():
            raise ValueError(
                f"There are no measured days between {since:%Y-%m-%d} and {until:%Y-%m-%d} to hide."
            )
    wanted = inside & (hidden | flow.isna().to_numpy())
    known = int((flow.notna().to_numpy() & ~hidden).sum())
    if wanted.any() and known < estimating.LEAST_DAYS:
        raise ValueError(
            f"There are only {known} measured days to learn from. It takes about two years, "
            f"{estimating.LEAST_DAYS} days. "
            "regauge.at(latitude, longitude) estimates a flow without a record."
        )
    return Asked(flow, wanted, hidden, inside)
