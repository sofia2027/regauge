"""Reading the tables that people have. They come out with one row per day and no holes in the
calendar, and nan where nothing was measured."""

from __future__ import annotations

import os
import re
from numbers import Real

import numpy as np
import pandas as pd

_DATES = ("date", "day", "time", "datetime", "timestamp", "datum", "fecha")
_FLOWS = ("flow", "discharge", "streamflow", "q", "value")
_FORMATS = ("ISO8601", "%d.%m.%Y", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y")
#: Many agencies write one of these where nothing was measured.
_NOT_MEASURED = (-999, -9999)


def flow(table) -> pd.Series:
    """The flow of one gauge."""
    table = _by_day(table)
    if len(table.columns) > 1:
        table = table[[_flow_column(table)]]
    result = _numbers(table).iloc[:, 0].rename("flow")
    if result.isna().all():
        raise ValueError("There is no flow in this table.")
    return result


def flows(table) -> pd.DataFrame:
    """The flow of several gauges, one column per gauge."""
    if isinstance(table, dict):
        table = pd.DataFrame({name: flow(one) for name, one in table.items()})
    return _numbers(_by_day(table))


def today() -> pd.Timestamp:
    """The last day that is over. The average flow of a day is not known before midnight."""
    return pd.Timestamp.today().normalize() - pd.Timedelta(days=1)


def check_order(first: pd.Timestamp, last: pd.Timestamp) -> None:
    if last < first:
        raise ValueError(f"The start, {first:%Y-%m-%d}, has to be before the end, {last:%Y-%m-%d}.")


def day(given, *, last: bool = False) -> pd.Timestamp:
    """The first day, or the last one, of what people write: 2020, "2020-05" or "2020-05-17"."""
    if isinstance(given, str) and given.strip().lower() == "today":
        return today()
    try:
        if isinstance(given, Real):
            # In a table with holes, the year 2020 becomes 2020.0.
            if given != int(given):
                raise ValueError
            given = str(int(given))
        if isinstance(given, str):
            period = pd.Period(given)
            return (period.end_time if last else period.start_time).normalize()
        return pd.Timestamp(given).normalize()
    except (AttributeError, OverflowError, TypeError, ValueError):
        raise ValueError(f"Can't read {given!r} as a day. Write it like '2020-05-17'.") from None


def _by_day(table) -> pd.DataFrame:
    """A copy of any table, with the days from the first to the last as its index."""
    if isinstance(table, (str, os.PathLike)):
        table = _read_csv(table)
    elif isinstance(table, pd.Series):
        table = table.to_frame("helper" if table.name is None else table.name)
    elif type(table).__module__.partition(".")[0] == "polars" and hasattr(table, "to_dict"):
        # Its own to_pandas() needs pyarrow, which many people don't have.
        table = pd.DataFrame(table.to_dict(as_series=False))
    elif not isinstance(table, pd.DataFrame):
        raise TypeError(
            "Give a table (pandas or Polars) or the path of a CSV file, "
            f"not {type(table).__name__}."
        )
    dates = next((name for name in table if str(name).strip().lower() in _DATES), None)
    if dates is not None:
        table = table.drop(columns=dates).set_axis(_days(table[dates]), axis=0)
    elif pd.api.types.is_numeric_dtype(table.index):
        raise ValueError(
            "Can't find the dates in this table. "
            "Put them in a column called 'date', or in the index."
        )
    else:
        table = table.set_axis(_days(table.index), axis=0)
    table = table[table.index.notna()].sort_index()
    if table.empty:
        raise ValueError("There is no flow in this table.")
    twice = table.index[table.index.duplicated()]
    if len(twice):
        raise ValueError(
            f"There is more than one value on {twice[0]:%Y-%m-%d}. "
            "Give one value per day: the average flow of that day."
        )
    return table.reindex(pd.date_range(table.index[0], table.index[-1], freq="D", name="date"))


def _read_csv(path) -> pd.DataFrame:
    header = pd.read_csv(path, nrows=0)
    if len(header.columns) == 1 and ";" in header.columns[0]:
        # Excel writes CSV files like this where a comma is the decimal sign.
        table = pd.read_csv(path, sep=";", decimal=",")
    else:
        table = pd.read_csv(path)
    # This is how pandas writes dates that were in an index without a name.
    return table.rename(columns={"Unnamed: 0": "date"})


def _days(dates) -> pd.DatetimeIndex:
    """Days from dates in any form. The time of the day is left out."""
    dates = pd.Index(dates)
    if isinstance(dates, pd.PeriodIndex):
        dates = dates.to_timestamp()
    if not isinstance(dates, pd.DatetimeIndex):
        dates = _parse(dates.astype(str).str.strip().str.split("[ T]", regex=True).str[0])
    return dates.tz_localize(None).normalize().rename("date")


def _parse(text: pd.Index) -> pd.DatetimeIndex:
    for form in _FORMATS:
        try:
            return pd.DatetimeIndex(pd.to_datetime(text, format=form))
        except ValueError:
            continue
    strange = text[pd.isna(pd.to_datetime(text, format="ISO8601", errors="coerce"))]
    raise ValueError(f"Can't read {strange[0]!r} as a date. Write dates like 2020-01-31.")


def _flow_column(table: pd.DataFrame):
    """The column with the flow, in a table that has other columns as well."""
    numbers = [name for name in table if pd.api.types.is_numeric_dtype(table[name])]
    if len(numbers) == 1:
        return numbers[0]
    words = {name: str(name).strip().lower() for name in numbers}
    exact = [name for name in numbers if words[name] in _FLOWS]
    close = [name for name in numbers if re.split("[^a-z]", words[name])[0] in _FLOWS]
    for found in (exact, close):
        if len(found) == 1:
            return found[0]
    columns = " and ".join(repr(name) for name in numbers or table)
    raise ValueError(
        f"Which column is the flow: {columns}? Call it 'flow', or leave out the other columns."
    )


def _numbers(table: pd.DataFrame) -> pd.DataFrame:
    result = {}
    for name in table:
        numbers = pd.to_numeric(table[name], errors="coerce")
        strange = table[name][numbers.isna() & table[name].notna()]
        if len(strange):
            raise ValueError(
                f"{strange.iloc[0]!r} in column {name!r} on {strange.index[0]:%Y-%m-%d} "
                "is not a number."
            )
        numbers = numbers.astype(float)
        result[name] = numbers.where(np.isfinite(numbers) & ~numbers.isin(_NOT_MEASURED))
    return pd.DataFrame(result, index=table.index)
