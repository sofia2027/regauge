"""The numbers: the flow at one place from the flow of gauges nearby.

The tables here have one row per day, without holes in the calendar, and one column per gauge.
A missing value means that the gauge did not measure that day.

:func:`rebuild` is for a gauge that has a record of its own to learn from:

1. Flows are compared as logarithms, so that a small flow counts as much as a flood.
2. Water needs time. The best delay is looked up for each helper, and its flow on the day before
   and the day after counts as well. So does the season: snow melts later on a higher mountain.
3. Every helper and every team of helpers is tested on whole years that it has not seen. The best
   helper leads, and others join as long as they make the test better.
4. Close to a day with a measurement, the estimate is shifted to fit it.

:func:`borrow` is for a place without any record. It can only scale the flow of the helpers.

The constants come from tests on 140 British and American gauges, see benchmarks/README.md.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

#: It takes this many days on which both gauges measured to learn how they belong together: two
#: years, of which some days may be missing.
LEAST_DAYS = 700
#: Days that the water may take from one gauge to the other.
DELAYS = range(-4, 5)
#: So many helpers work together at most,
TEAM = 4
#: so many are tried for a team,
TRIES = 6
#: and one more has to bring the error down to this share.
WORTH_IT = 0.99
#: The known years are tested in this many parts.
PARTS = 5

#: The measured days that an estimate is fitted to, counted from the edge of a hole.
NEAR = np.array([1, 2, 3, 5, 8, 13, 21, 34])
#: Shares of the flows, from low to high, between which the errors are looked at separately.
LEVELS = np.array([0.05, 0.15, 0.35, 0.65, 0.85, 0.95])
#: For every year away from the measured days, the errors grow by this share.
GROWTH = 0.013
#: A few years don't show everything that a river can do. So the errors are larger than in the
#: tests, by this share after one year, a quarter of it after two and a ninth after three.
SHORT = 0.9

#: For places without a record: what the helpers' disagreement says about the error.
AGREE_AT_BEST = 0.1
ALONE = 0.31


@dataclass(frozen=True)
class Estimate:
    """What :func:`rebuild` and :func:`borrow` give.

    ``days`` has the columns flow, low, high and error, empty where there is no estimate. The real
    flow lies between low and high on about nine of ten days. ``error`` is how far off a day like
    this typically is, as a share of the flow.

    ``helpers`` has a row per helper: its error if it had to do the work alone, and the number of
    days that it helped with.
    """

    days: pd.DataFrame
    helpers: pd.DataFrame


def rebuild(flow: pd.Series, helpers: pd.DataFrame, wanted) -> Estimate:
    """Estimate the flow of a gauge on the wanted days.

    What the gauge measured on the wanted days, if anything, is not looked at.
    """
    wanted = np.asarray(wanted, bool)
    record = _Record(flow, helpers, wanted)
    error = {name: record.off(record.tested((name,))) for name in record.columns}
    # A gauge that knows less than the calendar does is no help.
    usual = record.usual_error()
    order = sorted((name for name in error if error[name] < usual), key=error.get)

    days = pd.DataFrame(np.nan, flow.index, ["flow", "low", "high", "error"])
    used = dict.fromkeys(helpers, 0)
    left = wanted.copy()
    for lead in order:
        turn = left & record.has[lead]
        if not turn.any():
            continue
        for team, shift in _shifts(record.team(lead, order, turn), record.has, turn):
            days.iloc[shift] = record.estimate(team, shift)
            for name in team:
                used[name] += int(shift.sum())
        left &= ~turn
    table = pd.DataFrame({"error": pd.Series(error, dtype=float), "days": pd.Series(used)})
    return Estimate(days, table.reindex(helpers.columns))


class _Record:
    """The record of a gauge without the wanted days, and what its helpers can say about it."""

    def __init__(self, flow: pd.Series, helpers: pd.DataFrame, wanted: np.ndarray):
        measured = flow.to_numpy(float)
        self.flow = np.where((measured >= 0) & ~wanted, measured, np.nan)
        self.small, self.log = _logarithms(self.flow)
        self.known = np.isfinite(self.log)
        self.years = flow.index.year.to_numpy()
        self.months = flow.index.month.to_numpy()
        # The season, as two waves a year.
        angle = 2 * np.pi * flow.index.day_of_year.to_numpy() / 365.25
        waves = [wave(times * angle) for times in (1, 2) for wave in (np.sin, np.cos)]
        self.season = np.column_stack([np.ones(len(flow)), *waves])
        self.columns, self.has, self._tests = {}, {}, {}
        for name in helpers:
            columns = self._columns(helpers[name].to_numpy(float))
            if columns is not None:
                self.columns[name] = columns
                self.has[name] = np.isfinite(columns).all(axis=1)

    def _columns(self, flow: np.ndarray):
        """The helper's flow at the best delay, a day earlier and a day later. None if the two
        have too few days in common, or nothing to do with each other."""
        log = _logarithms(np.where(flow >= 0, flow, np.nan))[1]
        alike = {delay: _alike(self.log, _delayed(log, delay)) for delay in DELAYS}
        best = max(alike, key=alike.get)
        if alike[best] <= 0:
            return None
        return np.column_stack([_delayed(log, best + day) for day in (-1, 0, 1)])

    def team(self, lead: str, order: list[str], days: np.ndarray) -> list[str]:
        """The helpers that do better together than ``lead`` does alone."""
        team = [lead]
        others = [name for name in order if name != lead and (self.has[name] & days).any()]
        for name in others[: TRIES - 1]:
            together = self.tested((*team, name))
            before = np.where(np.isfinite(together), self.tested(tuple(team)), np.nan)
            if self.off(together) < WORTH_IT * self.off(before):
                team.append(name)
            if len(team) == TEAM:
                break
        return team

    def estimate(self, team: tuple[str, ...], days: np.ndarray) -> np.ndarray:
        """Flow, low, high and error on some days on which the whole team measured."""
        tested = self.tested(team)
        learn = self._common(team)
        expected = self._predict(team, learn, learn | days)
        shift, spread = _fit_to_neighbours(self.log - expected, days)
        years = learn.sum() / 365.25
        grown = (1 + GROWTH * _years_away(self.known)) * (1 + SHORT / years**2)
        level = (expected + shift)[days]
        spread, grown = spread[days], grown[days]
        below, above = _range(tested, self.log - tested, level)

        def flow(log):
            return np.maximum(np.exp(log) - self.small, 0)

        made = flow(level)
        low = np.minimum(flow(level + spread * grown * below), made)
        high = np.maximum(flow(level + spread * grown * above), made)
        # The middle error shrinks a little faster than the spread does.
        error = self.off(tested) * spread**1.6 * grown
        return np.column_stack([made, low, high, error])

    def tested(self, team: tuple[str, ...]) -> np.ndarray:
        """What the team says about the measured days, each time without having seen that year."""
        if team not in self._tests:
            result = np.full(len(self.log), np.nan)
            for learn, test in self._parts(self._common(team)):
                result[test] = self._predict(team, learn, test)[test]
            self._tests[team] = result
        return self._tests[team]

    def usual_error(self) -> float:
        """How far off someone is who only knows the usual flow of each month."""
        result = np.full(len(self.log), np.nan)
        for learn, test in self._parts(self.known):
            for month in np.unique(self.months[learn]):
                usual = np.median(self.log[learn & (self.months == month)])
                result[test & (self.months == month)] = usual
        return self.off(result)

    def off(self, predicted: np.ndarray) -> float:
        """How far off a prediction typically is, as a share of the measured flow."""
        days = np.isfinite(predicted) & (self.flow > 0)
        if days.sum() < LEAST_DAYS / 2:
            return np.inf
        made = np.maximum(np.exp(predicted[days]) - self.small, 0)
        return float(np.median(np.abs(made / self.flow[days] - 1)))

    def _common(self, team: tuple[str, ...]) -> np.ndarray:
        return np.logical_and.reduce([self.known, *(self.has[name] for name in team)])

    def _parts(self, days: np.ndarray):
        """The days to learn from and the days to test on, in five parts.

        Whole years stay together. A day is so much like the next one that a test in between
        the days that were learned from would prove nothing.
        """
        years = np.unique(self.years[days])
        for part in range(min(PARTS, len(years))):
            test = days & np.isin(self.years, years[part::PARTS])
            learn = days & ~test
            if learn.sum() >= LEAST_DAYS / 2:
                yield learn, test

    def _predict(self, team, learn: np.ndarray, days: np.ndarray) -> np.ndarray:
        """The logarithm of the flow on some days, learned from other days."""
        columns = np.hstack([self.season, *(self.columns[name] for name in team)])
        known, target = columns[learn], self.log[learn]
        # A little reluctance keeps the weights sane when two helpers say nearly the same.
        reluctance = 1e-3 * len(known) * np.eye(columns.shape[1])
        reluctance[0, 0] = 0
        weights = np.linalg.solve(known.T @ known + reluctance, known.T @ target)
        fitted = known @ weights
        # An average of what may have happened is too smooth. Without this, floods are too low.
        stretch = target.std() / fitted.std()
        result = np.full(len(self.log), np.nan)
        result[days] = fitted.mean() + (columns[days] @ weights - fitted.mean()) * stretch
        return result


def _logarithms(flow: np.ndarray) -> tuple[float, np.ndarray]:
    """The logarithm of a flow, and the small amount that was added so that zero has one too."""
    known = flow[np.isfinite(flow)]
    small = 0.01 * known.mean() if len(known) else 0.0
    if small == 0:
        return 0.0, np.full(len(flow), np.nan)
    return float(small), np.log(flow + small)


def _delayed(values: np.ndarray, days: int) -> np.ndarray:
    """The values of some days before, or after if ``days`` is negative."""
    result = np.full(len(values), np.nan)
    if days >= 0:
        result[days:] = values[: len(values) - days]
    else:
        result[:days] = values[-days:]
    return result


def _alike(one: np.ndarray, other: np.ndarray) -> float:
    """How much two gauges go up and down together. Zero if there is too little to tell."""
    both = np.isfinite(one) & np.isfinite(other)
    if both.sum() < LEAST_DAYS:
        return 0.0
    one, other = one[both], other[both]
    if min(one.std(), other.std()) < 1e-6:
        return 0.0
    return float(np.corrcoef(one, other)[0, 1])


def _shifts(team: list[str], has: dict, days: np.ndarray):
    """The days, divided by which members of the team measured on them."""
    present = np.array([has[name] for name in team])
    code = 2 ** np.arange(len(team)) @ present
    for value in np.unique(code[days]):
        members = tuple(name for i, name in enumerate(team) if value >> i & 1)
        yield members, days & (code == value)


def _fit_to_neighbours(errors: np.ndarray, days: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """How to shift the estimates so that they fit the measured days around them.

    ``errors`` are those of the estimates on measured days. If the estimate is too low on the day
    before a hole, it is probably too low on the next day as well. Also gives the share of the
    uncertainty that is left: little next to a measured day, everything far away from it.
    """
    shift, spread = np.zeros(len(errors)), np.ones(len(errors))
    edges = np.flatnonzero(np.diff(np.r_[0, days.astype(int), 0]))
    for first, end in zip(edges[::2], edges[1::2]):
        near = np.r_[first - NEAR, end - 1 + NEAR]
        near = near[(near >= 0) & (near < len(errors))]
        near = near[np.isfinite(errors[near])]
        if len(near):
            shared = _shared(np.arange(first, end)[:, None] - near)
            weights = np.linalg.solve(_shared(near[:, None] - near), shared.T).T
            shift[first:end] = weights @ errors[near]
            spread[first:end] = np.sqrt(np.clip(1 - (weights * shared).sum(axis=1), 0, 1))
    return shift, spread


def _shared(days: np.ndarray) -> np.ndarray:
    """How much of its error an estimate shares with one that is some days away."""
    days = np.abs(days)
    return 0.55 * np.exp(-days / 60) + 0.35 * np.exp(-days / 3) + 0.1 * (days == 0)


def _years_away(known: np.ndarray) -> np.ndarray:
    """How many years away the nearest measured day is, for every day."""
    days, measured = np.arange(len(known)), np.flatnonzero(known)
    after = np.searchsorted(measured, days).clip(max=len(measured) - 1)
    before = (after - 1).clip(min=0)
    return np.minimum(abs(measured[after] - days), abs(measured[before] - days)) / 365.25


def _range(predicted, errors, level) -> tuple[np.ndarray, np.ndarray]:
    """The errors that nine of ten tests lie between, at every level of flow."""
    known = np.isfinite(predicted) & np.isfinite(errors)
    predicted, errors = predicted[known], errors[known]
    groups = np.split(np.argsort(predicted), (LEVELS * len(predicted)).astype(int))
    middle = [np.median(predicted[group]) for group in groups]
    below, above = zip(*(np.quantile(errors[group], [0.05, 0.95]) for group in groups))
    return np.interp(level, middle, below), np.interp(level, middle, above)


def borrow(helpers: pd.DataFrame, sizes: pd.Series, expected: pd.Series, wanted) -> Estimate:
    """Estimate the flow at a place that was never measured, from the best helpers of each day.

    ``sizes`` tells how much more water there is at the place than at each helper, and
    ``expected`` how far off each helper is likely to be. The less, the more it counts.

    Nothing was measured here, so nothing can be tested. But where the helpers agree with each
    other, they are usually right: see benchmarks/README.md.
    """
    names = expected.sort_values(kind="stable").index
    flows = helpers[names].to_numpy(float) * sizes[names].to_numpy(float)
    measured = (flows >= 0) & np.asarray(wanted, bool)[:, None]
    measured &= np.cumsum(measured, axis=1) <= TEAM
    flows = np.where(measured, flows, 0)
    weights = measured / expected[names].to_numpy(float) ** 2
    some = measured.any(axis=1)
    weights[some] /= weights[some].sum(axis=1, keepdims=True)
    flow = (flows * weights).sum(axis=1)

    small = 0.01 * flow[some].mean() if some.any() else 0.0
    small = small or 1.0
    log = np.log(flow + small)
    apart = np.sqrt(((np.log(flows + small) - log[:, None]) ** 2 * weights).sum(axis=1))
    several = measured.sum(axis=1) > 1
    usually = max(np.median(apart[several]) if several.any() else 0, AGREE_AT_BEST)
    spread = np.sqrt(0.7 * usually**2 + 0.3 * apart**2).clip(min=AGREE_AT_BEST)
    spread = np.where(several, spread, max(usually, ALONE))

    made = {
        "flow": flow,
        "low": np.maximum(np.exp(log - 2.84 * spread) - small, 0),
        "high": np.exp(log + 1.71 * spread) - small,
        "error": np.exp(0.72 * spread) - 1,
    }
    days = pd.DataFrame(made, helpers.index)
    days[~some] = np.nan
    used = pd.Series(measured.sum(axis=0), names)
    table = pd.DataFrame({"error": np.exp(0.72 * expected) - 1, "days": used})
    return Estimate(days, table.reindex(helpers.columns))
