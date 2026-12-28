"""Reading the tables that people have."""

import numpy as np
import pandas as pd
import pytest

from regauge import tables

DAYS = pd.date_range("2020-01-30", periods=4, freq="D", name="date")


def expected(values=(1.0, 2.0, 3.0, 4.0)):
    return pd.Series(values, DAYS, name="flow", dtype=float)


@pytest.mark.parametrize(
    "table",
    [
        pd.Series([1, 2, 3, 4], DAYS),
        pd.Series([1, 2, 3, 4], DAYS.astype(str)),
        pd.Series([1, 2, 3, 4], DAYS + pd.Timedelta(hours=12)),
        pd.Series([1, 2, 3, 4], DAYS.tz_localize("UTC")),
        pd.Series([1, 2, 3, 4], DAYS.to_period("D")),
        pd.DataFrame({"Q": [1, 2, 3, 4]}, DAYS),
        pd.DataFrame({"Date": DAYS, "Discharge": [1, 2, 3, 4]}),
        pd.DataFrame({"time": DAYS.astype(str), "discharge_m3s": [1, 2, 3, 4]}),
        pd.DataFrame({"day": DAYS, "flow": [1, 2, 3, 4], "temperature": [9, 9, 9, 9]}),
        pd.DataFrame({"day": DAYS, "flow": [1, 2, 3, 4], "flag": ["A", "A", "E", "A"]}),
    ],
)
def test_the_flow_in_many_kinds_of_tables(table):
    pd.testing.assert_series_equal(tables.flow(table), expected(), check_freq=False)


def test_a_polars_table():
    polars = pytest.importorskip("polars")
    table = polars.DataFrame({"time": DAYS.date.tolist(), "value": [1.0, 2.0, 3.0, None]})
    read = tables.flow(table)
    pd.testing.assert_series_equal(read, expected((1, 2, 3, np.nan)), check_freq=False)


@pytest.mark.parametrize(
    "text",
    [
        "date,flow\n2020-01-30,1\n2020-01-31,2\n2020-02-01,3\n2020-02-02,4\n",
        "date;flow\n30.01.2020;1,0\n31.01.2020;2,0\n01.02.2020;3,0\n02.02.2020;4,0\n",
        "date,flow\n01/30/2020,1\n01/31/2020,2\n02/01/2020,3\n02/02/2020,4\n",
        "date,flow\n30/01/2020,1\n31/01/2020,2\n01/02/2020,3\n02/02/2020,4\n",
        "time,q\n2020-01-30 09:00,1\n2020-01-31 09:00,2\n2020-02-01 09:00,3\n2020-02-02 09:00,4\n",
    ],
)
def test_csv_files_from_different_countries(tmp_path, text):
    path = tmp_path / "flow.csv"
    path.write_text(text, encoding="utf-8")
    pd.testing.assert_series_equal(tables.flow(path), expected(), check_freq=False)


def test_missing_days_and_the_usual_codes_for_missing():
    table = pd.Series([1, -999, 3], DAYS[[0, 1, 3]])
    read = tables.flow(table)
    pd.testing.assert_series_equal(read, expected((1, np.nan, np.nan, 3)), check_freq=False)
    assert tables.flow(pd.Series([1, -9999.0, 3, -0.5], DAYS)).isna().sum() == 1


def test_the_order_of_the_rows_does_not_matter():
    table = pd.Series([4, 2, 3, 1], DAYS[[3, 1, 2, 0]])
    pd.testing.assert_series_equal(tables.flow(table), expected(), check_freq=False)


def test_helpers_have_one_column_per_gauge():
    table = pd.DataFrame({"date": DAYS, "one": [1, 2, 3, 4], "two": [5.0, np.nan, 7, 8]})
    read = tables.flows(table)
    assert list(read) == ["one", "two"]
    assert read.index.equals(DAYS)
    assert read.two.isna().sum() == 1


def test_helpers_as_a_list_of_series_by_name():
    read = tables.flows({"one": pd.Series([1, 2], DAYS[:2]), "two": pd.Series([3, 4], DAYS[2:])})
    assert read.index.equals(DAYS)
    assert read.one.tolist()[:2] == [1, 2]
    assert read.two.tolist()[2:] == [3, 4]


def test_one_helper_as_a_series():
    assert list(tables.flows(pd.Series([1, 2, 3, 4], DAYS, name="mill"))) == ["mill"]
    assert list(tables.flows(pd.Series([1, 2, 3, 4], DAYS))) == ["helper"]


def test_columns_of_helpers_that_are_not_numbers():
    table = pd.DataFrame({"date": DAYS, "one": [1, 2, 3, 4], "flag": list("AAAE")})
    with pytest.raises(ValueError, match="'flag'.*not a number"):
        tables.flows(table)


def test_which_column_is_the_flow():
    table = pd.DataFrame({"date": DAYS, "north": [1, 2, 3, 4], "south": [1, 2, 3, 4]})
    with pytest.raises(ValueError, match="'north' and 'south'"):
        tables.flow(table)


def test_a_table_without_dates():
    with pytest.raises(ValueError, match="dates"):
        tables.flow(pd.DataFrame({"flow": [1, 2, 3]}))
    with pytest.raises(ValueError, match="dates"):
        tables.flow(pd.Series([1, 2, 3]))


def test_dates_that_cannot_be_read():
    with pytest.raises(ValueError, match="'yesterday'"):
        tables.flow(pd.DataFrame({"date": ["yesterday", "today"], "flow": [1, 2]}))


def test_more_than_one_value_per_day():
    hours = pd.date_range("2020-01-30", periods=30, freq="h")
    with pytest.raises(ValueError, match="more than one value on 2020-01-30"):
        tables.flow(pd.Series(1.0, hours))


def test_an_empty_table():
    with pytest.raises(ValueError, match="no flow"):
        tables.flow(pd.Series([np.nan, np.nan], DAYS[:2]))


def test_something_else():
    with pytest.raises(TypeError, match="list"):
        tables.flow([1, 2, 3])


@pytest.mark.parametrize(
    "given, first, last",
    [
        ("2020-02-03", "2020-02-03", "2020-02-03"),
        ("2020-02", "2020-02-01", "2020-02-29"),
        ("2020", "2020-01-01", "2020-12-31"),
        (2020, "2020-01-01", "2020-12-31"),
        (pd.Timestamp("2020-02-03 12:00"), "2020-02-03", "2020-02-03"),
        (pd.Timestamp("2020-02-03").date(), "2020-02-03", "2020-02-03"),
    ],
)
def test_days_can_be_given_as_a_day_a_month_or_a_year(given, first, last):
    assert tables.day(given) == pd.Timestamp(first)
    assert tables.day(given, last=True) == pd.Timestamp(last)


def test_today_means_the_last_day_that_is_over():
    # The average of a day is not known before midnight.
    assert tables.day("today") == pd.Timestamp.today().normalize() - pd.Timedelta(days=1)


def test_a_year_from_a_table_with_holes():
    # There, 2020 becomes 2020.0. As a time, pandas takes that for 1970.
    assert tables.day(2020.0) == pd.Timestamp("2020-01-01")
    assert tables.day(np.float64(2020), last=True) == pd.Timestamp("2020-12-31")


@pytest.mark.parametrize("given", [2020.5, np.nan, np.inf])
def test_a_number_that_is_no_year(given):
    with pytest.raises(ValueError, match="Can't read"):
        tables.day(given)


def test_a_day_that_does_not_exist():
    with pytest.raises(ValueError, match="'31 February'"):
        tables.day("31 February")
