"""What people see: the text, the picture and the file."""

import warnings

import numpy as np
import pandas as pd
import pytest

import regauge as rg

HELPERS = ["above", "below", "other"]


@pytest.fixture
def broken(river):
    flow = river.here.copy()
    flow["2005-03-01":"2005-03-20"] = np.nan
    return flow[:"2008-12-31"]


@pytest.fixture
def record(river, broken):
    return rg.fill(broken, river[HELPERS], hide=("2006", "2007"))


def test_the_text_says_what_was_measured_and_what_was_not(river, broken):
    text = str(rg.fill(broken, river[HELPERS]))
    assert "2000-01-01 to 2008-12-31" in text
    assert "3,268 days measured" in text
    assert "20 days estimated, typically" in text
    assert "above" in text
    assert "still empty" not in text
    assert "Hidden" not in text


def test_the_text_of_a_test(record):
    text = repr(record)
    assert "730 measured days were hidden" in text
    assert f"{record.test['error']:.0f}%" in text


def test_the_text_of_a_test_without_any_water(river, broken):
    broken["2006"] = 0.0
    text = str(rg.fill(broken, river[HELPERS], hide=2006))
    assert "365 measured days were hidden as a test. The river was dry on all of them," in text
    assert "nan" not in text


def test_the_text_when_a_helper_measures_the_same_water(river, broken):
    text = str(rg.fill(broken, river[["here"]]))
    assert "20 days estimated, typically less than 1% off" in text


@pytest.mark.parametrize(
    "error, words", [(0.4, "less than 1%"), (0.5, "less than 1%"), (1.0, "1%")]
)
def test_nothing_is_zero_percent_off(record, error, words):
    record.error = error
    assert f"estimated, typically {words} off" in str(record)


def test_long_names_are_shortened(record):
    record.helpers["name"] = "A very long name of a gauge that goes on and on"
    record.helpers["where"] = "same gauge"
    assert "A very long name of a gauge that goes o…  same gauge" in str(record)
    record.helpers["name"] = "Mill"
    assert "Mill  same gauge" in str(record)


def test_one_day_is_one_day(river, broken):
    broken["2005-03-02":"2005-03-20"] = river.here["2005-03-02":"2005-03-20"]
    text = str(rg.fill(broken, river[["above"]]))
    assert "        1 day estimated, typically" in text
    assert text.endswith("above  1 day")


def test_the_notes(record):
    record.notes = ["Something to know."]
    assert str(record).endswith("\n\nSomething to know.")


def test_the_text_when_nothing_was_missing(river):
    text = str(rg.fill(river.here, river[HELPERS]))
    assert "No day is missing" in text
    assert "estimated" not in text


def test_the_text_when_nobody_can_help(river, broken):
    noise = pd.DataFrame(
        {"noise": np.random.default_rng(1).lognormal(size=len(river))}, river.index
    )
    text = str(rg.fill(broken, noise))
    assert "20 days still empty" in text


def test_the_file_can_be_read_again(record, tmp_path):
    record.to_csv(tmp_path / "complete.csv")
    again = pd.read_csv(tmp_path / "complete.csv", index_col="date", parse_dates=True)
    assert list(again) == ["flow", "kind", "low", "high", "real"]
    assert np.allclose(again.flow, record.days.flow)
    assert (
        (tmp_path / "complete.csv")
        .read_text(encoding="utf-8")
        .startswith("date,flow,kind,low,high")
    )


def test_estimates_do_not_pretend_to_be_exact(record):
    estimated = record.days[record.days.kind == "estimated"]
    for column in ("flow", "low", "high"):
        digits = estimated[column].map(lambda x: len(f"{x:.12g}".replace(".", "").strip("0")))
        assert digits.max() <= 4


def test_the_picture(record):
    matplotlib = pytest.importorskip("matplotlib")
    matplotlib.use("Agg")
    ax = record.plot()
    labels = [text.get_text() for text in ax.get_legend().get_texts()]
    assert labels == ["measured", "estimated", "9 of 10 days lie in here", "measured, but hidden"]
    assert ax.get_ylabel() == "flow"
    first, last = ax.get_xlim()
    part = record.plot("2006-01", "2006-06").get_xlim()
    assert part[0] > first and part[1] < last


def test_the_legend_does_not_cover_the_flow(record):
    ax = record.plot()
    ax.figure.canvas.draw()
    legend, title = ax.get_legend().get_window_extent(), ax.title.get_window_extent()
    assert legend.y0 >= ax.get_window_extent().y1
    assert not legend.overlaps(title)


def test_title_and_legend_fit_into_your_own_picture(record):
    pytest.importorskip("matplotlib").use("Agg")
    import matplotlib.pyplot as plt

    figure = plt.figure()
    ax = record.plot(ax=figure.add_subplot())
    figure.canvas.draw()
    for part in (ax.get_legend(), ax.title):
        box = part.get_window_extent()
        assert box.x0 >= 0 and box.x1 <= figure.bbox.width and box.y1 <= figure.bbox.height
    plt.close("all")


def test_a_picture_without_anything_in_it(broken):
    pytest.importorskip("matplotlib").use("Agg")
    record = rg.fill(broken, broken.rename("nothing") * np.nan)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        ax = record.plot("2005-03-05", "2005-03-08")
    assert ax.get_legend() is None


@pytest.mark.parametrize("years", [(2019, 2020), (2005, 2003), (None, 1930)])
def test_a_picture_of_days_that_are_not_in_the_record(record, years):
    with pytest.raises(ValueError, match="The record goes from 2000-01-01 to 2008-12-31"):
        record.plot(*years)


def test_a_picture_on_your_own_axes(river, broken):
    pytest.importorskip("matplotlib").use("Agg")
    import matplotlib.pyplot as plt

    ax = plt.figure().add_subplot()
    assert rg.fill(broken, river[HELPERS]).plot(ax=ax) is ax
    labels = [text.get_text() for text in ax.get_legend().get_texts()]
    assert "measured, but hidden" not in labels
    plt.close("all")
