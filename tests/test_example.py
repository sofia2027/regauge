"""The Potomac, as in the guide: real flows, without internet."""

from pathlib import Path

import pandas as pd
import pytest

import regauge as rg

FILE = Path(__file__).parents[1] / "examples" / "potomac.csv"


@pytest.fixture(scope="module")
def potomac():
    return pd.read_csv(FILE, index_col="date", parse_dates=True)


def test_the_missing_years(potomac):
    record = rg.fill(potomac.shepherdstown, potomac.drop(columns="shepherdstown"), end=2009)
    kinds = record.days.kind.value_counts()
    # The last day stays empty: what the others measured on the day after it is not in the table.
    assert kinds.to_dict() == {"measured": 5019, "estimated": 4111, "missing": 1}
    assert record.days.kind.iloc[-1] == "missing"
    assert 5 < record.error < 10
    # There is always more water than further up, and less than further down.
    made = record.days.flow[record.days.kind == "estimated"].mean()
    others = potomac[record.days.kind == "estimated"].mean()
    assert others.hancock < made < others.point_of_rocks


def test_hidden_years_come_back(potomac):
    helpers = potomac.drop(columns="shepherdstown")
    record = rg.fill(potomac.shepherdstown, helpers, hide=(1990, 1993))
    assert record.test["days"] == 1461
    assert record.test["error"] < 10
    assert 80 < record.test["inside"] < 97
