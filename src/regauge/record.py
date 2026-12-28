"""The result: a flow record in which every day says whether it was measured or estimated."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import tables
from .estimating import Estimate

_BLUE, _RED, _INK = "#1f6fa8", "#e0434f", "#22303c"


@dataclass(repr=False)
class Record:
    """The daily flow of one place.

    ``days`` is a table with one row per day:

    - ``flow``: as measured where there is a measurement, which is never changed, and estimated
      on the other days
    - ``kind``: "measured", "estimated" or "missing"
    - ``low`` and ``high``: on about nine of ten estimated days, the real flow lies between them
    - ``real``: what the gauge measured on the days that were hidden, if you asked for a test

    ``helpers`` lists the gauges that were looked at: on how many ``days`` each of them helped, and
    the ``error`` in percent that it would make alone. After :func:`regauge.at` this is only a guess
    from the distance and the size of the river, because there is nothing to test it with.

    ``error`` is how far off an estimated day typically is, in percent, going by tests on years
    that the estimate had not seen. ``test`` compares the hidden days with the estimates.

    ``notes`` are things that you should know about this record.
    """

    days: pd.DataFrame
    helpers: pd.DataFrame
    error: float
    test: dict | None = None
    gauge: str = ""
    name: str = ""
    unit: str = ""
    notes: list[str] = field(default_factory=list)

    def __repr__(self) -> str:
        counts = self.days.kind.value_counts()
        measured, estimated, missing = (
            int(counts.get(kind, 0)) for kind in ("measured", "estimated", "missing")
        )
        title = ", ".join(part for part in (self.name, self.gauge) if part)
        lines = [title] if title else []
        lines += [f"{self.days.index[0]:%Y-%m-%d} to {self.days.index[-1]:%Y-%m-%d}", ""]
        if measured:
            lines.append(f"{_days(measured, 9)} measured")
        if estimated:
            off = _percent(self.error)
            lines.append(f"{_days(estimated, 9)} estimated, typically {off} off")
        if missing:
            lines.append(f"{_days(missing, 9)} still empty, because no gauge can help there")
        if not estimated and not missing:
            lines += ["", "No day is missing."]
        if self.test:
            off = f"The estimates are typically {_percent(self.test['error'])} off,"
            if np.isnan(self.test["error"]):
                off = "The river was dry on all of them,"
            lines += [
                "",
                f"{self.test['days']:,} measured days were hidden as a test. {off}",
                f"and on {self.test['inside']:.0f}% of the days the real flow lies between "
                "low and high.",
            ]
        used = self.helpers[self.helpers.days > 0]
        if len(used):
            lines += ["", "With the help of", *_listing(used)]
        if self.notes:
            lines += ["", *self.notes]
        return "\n".join(lines)

    def to_csv(self, path) -> None:
        """Save the days as a CSV file."""
        self.days.to_csv(path, encoding="utf-8")

    def plot(self, start=None, end=None, *, ax=None):
        """Draw the flow, all of it or from ``start`` to ``end``. Returns the matplotlib axes."""
        import matplotlib.pyplot as plt

        opened, closed = self.days.index[[0, -1]]
        first = opened if start is None else tables.day(start)
        last = closed if end is None else tables.day(end, last=True)
        days = self.days.loc[first:last]
        if days.empty:
            raise ValueError(
                f"There is nothing to draw from {first:%Y-%m-%d} to {last:%Y-%m-%d}. "
                f"The record goes from {opened:%Y-%m-%d} to {closed:%Y-%m-%d}."
            )
        ours = ax is None
        if ours:
            ax = plt.figure(figsize=(10, 4), layout="constrained").add_subplot()
        estimated = days.kind == "estimated"
        # The line of the estimates starts and ends at the measured days next to it.
        touching = estimated | estimated.shift(1) | estimated.shift(-1)
        hidden = days.get("real")
        if (days.kind == "measured").any():
            measured = days.flow.where(days.kind == "measured")
            ax.plot(days.index, measured, color=_BLUE, lw=1.2, label="measured")
        if estimated.any():
            made = days.flow.where(touching)
            ax.plot(days.index, made, color=_RED, lw=1.2, label="estimated", zorder=3)
            band = {"color": _RED, "alpha": 0.2, "lw": 0, "label": "9 of 10 days lie in here"}
            ax.fill_between(days.index, days.low, days.high, **band)
        if hidden is not None and hidden.notna().any():
            style = {"color": _INK, "lw": 1.2, "zorder": 4}
            ax.plot(days.index, hidden, label="measured, but hidden", **style)
        ax.set_ylabel(f"flow ({self.unit})" if self.unit else "flow")
        ax.set_ylim(bottom=0)
        ax.set_xlim(days.index[0], days.index[-1])
        kinds = len(ax.get_legend_handles_labels()[0])
        pad, where = None, {}
        if ours and kinds:
            # Between the title and the picture, the legend covers no flow.
            pad, where = 26, {"ncols": kinds, "loc": "lower center", "bbox_to_anchor": (0.5, 1)}
        ax.set_title(self.name or self.gauge, pad=pad)
        if kinds:
            ax.legend(frameon=False, **where)
        return ax


def make(
    flow: pd.Series, wanted, hidden, estimate: Estimate, about: pd.DataFrame, **names
) -> Record:
    """Put measured and estimated days together.

    ``about`` describes the helpers. It has the same index as ``estimate.helpers``.
    """
    # Four digits are more than an estimate can know, and they are easier to read.
    made = estimate.days.apply(lambda column: column.map(lambda value: float(f"{value:.4g}")))
    days = pd.DataFrame({"flow": flow.where(~wanted, made.flow)})
    kinds = np.where(days.flow.isna(), "missing", np.where(wanted, "estimated", "measured"))
    days["kind"] = kinds
    days["low"], days["high"] = made.low, made.high
    test = None
    if hidden.any():
        days["real"] = flow.where(hidden)
        test = _test(days[hidden & days.flow.notna()])
    helpers = about.assign(
        error=(estimate.helpers.error * 100).round(1), days=estimate.helpers.days
    )
    helpers = helpers.sort_values(["days", "error"], ascending=[False, True], ignore_index=True)
    errors = estimate.days.error[wanted].dropna()
    error = round(float(errors.median() * 100), 1) if len(errors) else np.nan
    return Record(days, helpers, error, test, **names)


def _test(days: pd.DataFrame) -> dict | None:
    """How far off the estimates of the hidden days are."""
    if days.empty:
        return None
    water = days[days.real > 0]
    inside = (days.low <= days.real) & (days.real <= days.high)
    return {
        "days": len(days),
        "error": round(float((water.flow / water.real - 1).abs().median() * 100), 1),
        "inside": round(float(inside.mean() * 100), 1),
    }


def _days(number: int, width: int = 0) -> str:
    return f"{number:{width},} day{'' if number == 1 else 's'}"


def _percent(error: float) -> str:
    return "less than 1%" if error < 1 else f"{error:.0f}%"


def _short(name: str, most: int = 40) -> str:
    return name if len(name) <= most else name[: most - 1].rstrip() + "…"


def _listing(used: pd.DataFrame, most: int = 8) -> list[str]:
    """One line per helper, in columns."""
    shown = used.head(most)
    columns = [shown.gauge.astype(str)]
    if "name" in shown:
        columns.append(shown["name"].map(_short))
        columns.append(shown["where"].astype(str))
    columns.append(shown.days.map(_days))
    widths = [column.str.len().max() for column in columns]
    lines = []
    for row in zip(*columns):
        cells = [cell.ljust(width) for cell, width in zip(row, widths)]
        cells[-1] = row[-1].rjust(widths[-1])
        lines.append("  " + "  ".join(cells))
    if len(used) > most:
        lines.append(f"  and {len(used) - most} more")
    return lines
