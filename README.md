<div align="center">

<img src="https://raw.githubusercontent.com/sofia2027/regauge/main/docs/media/logo.png" width="120" alt="A drop of water with a flood wave in it. One piece of the wave is yellow: it was missing, and has been filled in.">

# regauge

**Complete the flow record of a river gauge with the help of its neighbours.**

[![PyPI](https://img.shields.io/pypi/v/regauge?style=flat-square&label=PyPI&color=1E6FA8)](https://pypi.org/project/regauge/)
[![Python 3.13+](https://img.shields.io/badge/python-3.13%2B-1E6FA8?style=flat-square)](https://www.python.org/)
[![Licence MIT](https://img.shields.io/badge/licence-MIT-1E6FA8?style=flat-square)](https://github.com/sofia2027/regauge/blob/main/LICENSE)
[![Open in Colab](https://img.shields.io/badge/Open%20in-Colab-F9AB00?style=flat-square&logo=googlecolab&logoColor=white)](https://colab.research.google.com/github/sofia2027/regauge/blob/main/notebooks/regauge.ipynb)

</div>

![The flow of the Little River in North Carolina. Everything that was measured after 2014 was hidden, and estimated from four neighbours. On most days the estimate follows the measured flow closely. It is too high in the last flood of 2015, and misses two short peaks in summer.](https://raw.githubusercontent.com/sofia2027/regauge/main/docs/media/example.png)

Many river gauges have closed: 20,388 of 39,047 in the six countries that publish the years.
Others have days without a measurement. But what one gauge missed, the gauges around it often saw.
regauge finds them, loads their flow, learns how it belongs together, and estimates

- the days that are missing
- the years after a gauge has closed, or before it was opened
- the flow at a place that never had a gauge

A measured day is never changed. Every estimated day is marked, and comes with a range that holds
the real flow on about nine of ten days. And you can test it: hide some years that were
measured, and see how close it gets.

It is made for

- **researchers** who need a daily flow without holes
- **engineers** who need the flow at a place where nobody measured
- **agencies** who want to know which gauges can be replaced by their neighbours, and which can't

It goes on where two other libraries stop. [RivRetrieve](https://rivretrieve.github.io/) loads
flows from the public agencies, and [gaugelink](https://github.com/sofia2027/gaugelink) knows which
gauges are on the same river.

**Never used Python? [Open the notebook in Google Colab](https://colab.research.google.com/github/sofia2027/regauge/blob/main/notebooks/regauge.ipynb)** and click ▶ on
each box, from top to bottom. It shows the Thames, the Danube and the Potomac, and then does the
same for a gauge or a place that you choose. A Google account is all you need.

## Try it

```
pip install regauge
```

It needs Python 3.13, because RivRetrieve does. With 3.10 to 3.12, you can still
[complete your own tables](https://github.com/sofia2027/regauge#with-your-own-tables).

```python
import regauge as rg

thames = rg.complete("uk_nrfa:39002", end="today")
print(thames)
```

At Days Weir near Oxford, the flow of the Thames was measured from 1938 to 2017. Then the gauge
closed. This goes on until yesterday:

```
Thames at Days Weir, uk_nrfa:39002
1938-10-01 to 2026-12-27

   28,850 days measured
    3,379 days estimated, typically 5% off
        1 day still empty, because no gauge can help there

With the help of
  uk_ea:b0713e87-cab3-46e4-bfb3-f0bbb91cedf6  Sutton Courtenay         7.8 km upstream   3,374 days
  uk_nrfa:39129                               Thames at Farmoor        36 km upstream    2,923 days
  uk_nrfa:39130                               Thames at Reading        35 km downstream  2,917 days
  uk_nrfa:39021                               Cherwell at Enslow Mill  40 km upstream    2,870 days
  uk_ea:57e8d163-310e-4d4c-a0f2-86055cc91da0  Buildwas                 144 km away            1 day
```

It takes about a minute. The first time, it also downloads the river map of Europe (68 MB).

Is it any good? Hide ten years, and see:

```python
test = rg.complete("uk_nrfa:39002", hide=(2005, 2014))
print(test)
```

```
3,652 measured days were hidden as a test. The estimates are typically 5% off,
and on 90% of the days the real flow lies between low and high.
```

## What you can ask

| you want | you type |
|---|---|
| the missing days of a gauge | `rg.complete("uk_nrfa:39002")` |
| the years after it closed | `rg.complete("uk_nrfa:39002", end="today")` |
| the years before it opened | `rg.complete("uk_nrfa:39002", start=1930)` |
| a test on years that were measured | `rg.complete("uk_nrfa:39002", hide=(2005, 2014))` |
| the flow at a place without a gauge | `rg.at(47.777, 1.632, start=2015, end=2019)` |
| to complete your own table | `rg.fill(flow, helpers)` |
| to look for a gauge | `rg.gauges("Thames")` |
| to know what to cite | `rg.citation(thames)` |

`uk_nrfa:39002` is the id of a gauge: the agency, and the number that the agency gave it.
`rg.gauges()` lists them all, and tells when a gauge opened and closed, where the agency says so.

You can choose the helpers yourself with `helpers=["uk_nrfa:39129", "uk_nrfa:39130"]`, or leave
some out with `leave_out=[...]`.

## What you get

`complete()`, `at()` and `fill()` all give the same kind of record. `print` shows the summary
above. The rest is in here:

| | |
|---|---|
| `thames.days` | the flow, one row per day |
| `thames.helpers` | the gauges that it looked at, how far off each of them would be alone, and on how many days it helped. After `at()`, how far off is only a guess from the distance and the size of the river |
| `thames.error` | how far off an estimated day typically is, in percent |
| `thames.test` | with `hide`: how far off the hidden days are |
| `thames.notes` | what you should know, for example that an agency did not answer |
| `thames.plot(2015, 2018)` | a picture |
| `thames.to_csv("thames.csv")` | saves `days` as a file |

`days` is a normal pandas table with these columns:

| column | meaning |
|---|---|
| `flow` | the average flow of the day in m³/s, as measured or estimated |
| `kind` | `measured`, `estimated` or `missing` |
| `low`, `high` | the range of an estimate: on about nine of ten days, the real flow lies in it |
| `real` | only with `hide`: what the gauge measured on the hidden days |

```python
thames.days["2017-09-28":"2017-10-03"]
```

```
             flow       kind    low   high
date
2017-09-28  5.330   measured    NaN    NaN
2017-09-29  4.650   measured    NaN    NaN
2017-09-30  5.050   measured    NaN    NaN
2017-10-01  4.333  estimated  3.654  4.998
2017-10-02  3.753  estimated  3.249  4.548
2017-10-03  3.756  estimated  3.215  4.617
```

## With your own tables

`fill()` asks no agency. It takes a table with one row per day and one column per gauge, in any
unit, and works without internet.

```python
import pandas as pd

table = "https://raw.githubusercontent.com/sofia2027/regauge/main/examples/potomac.csv"
potomac = pd.read_csv(table, index_col="date", parse_dates=True)

helpers = potomac[["hancock", "point_of_rocks", "shenandoah"]]
record = rg.fill(potomac.shepherdstown, helpers, end=2009)
```

The gauge at Shepherdstown on the Potomac did not measure from 1994 to 2000, and closed in 2004.
[Three others](https://github.com/sofia2027/regauge/tree/main/examples) went on. They give the
4,111 missing days up to the end of 2009, typically 7% off.

Good helpers are on the same river, or close by. It takes about two years in which both measured
to learn how they belong together.

## A place without a gauge

```python
rg.at(47.777, 1.632, start=2015, end=2019)
```

This is Beaugency on the Loire, between the gauges of Orléans and Blois. Here is nothing to learn
from, so regauge can only scale the flow of the gauges around it to the size of the river. That is
less exact than completing a record.

It takes the nearest river that fits. Where two rivers are close to each other, that can be the
wrong one. The result tells you which one it took, and `area_km2=...`, the land that drains to the
place, or `river="Loire"` makes the choice surer.

## How good is it?

Hide what a gauge measured, estimate it, and compare. This was done at 170 gauges in 16 countries. None of them had
played a part in making the method.

| as if … | regauge is off by | a simple way is off by |
|---|---|---|
| the gauge had closed at the end of 2014 | **17%** | 34% with the flow of the nearest gauge |
| 30 days were missing | **9%** | 27% with a straight line |
| there had never been a gauge | **27%** | 42% with the nearest gauge, scaled by its land |

This is the typical day at the middle one of the gauges. After the gauge had closed, the real flow was between
`low` and `high` on 90% of the days.

- **It knows how sure it is.** Where `error` said less than 10%, it was 7%. Where it said more than 30%, it was 41%.
- **The larger the river, the better:** 21% where up to 100 km² of land drain to the gauge, and 9% above 1,000 km².
- **At 10 gauges nobody could help**, and the days stayed empty. Most of them are canals, or lie at a
  dam or a power station.
- **For a single missing day**, a straight line is nearly as good: 4% off, and regauge 3%.

[How this was measured, and how to repeat it](https://github.com/sofia2027/regauge/tree/main/benchmarks)

## How it works

1. **Find.** gaugelink puts the gauge and hundreds of others around it on the river map. The most
   promising ones are loaded first, until four of them can help on nearly every day.
2. **Learn.** For each helper, regauge looks up how many days the water takes, and learns from up
   to fifteen years how its flow belongs to the flow of your gauge. The season counts as well.
3. **Test.** Every helper is tested on whole years that it has not seen. The best one leads, and up
   to three others join if they make the test better. These tests also give the range, and the
   "typically 5% off".
4. **Join.** Next to a measured day, the estimate is shifted so that both fit together. The
   further away the measured days are, the wider the range.

These are simple formulas, no neural network, and they use no rainfall. Finding and loading takes
a minute, and the calculation less than a second.

## Countries

`rg.gauges()` lists 78,459 gauges with a daily flow, from 34 agencies in 27 countries: Argentina,
Australia, Austria, Belgium (Wallonia), Brazil, Canada, Chile, Colombia, Czechia, Estonia, Finland,
France, Germany, Ireland, Israel, Italy (four regions), Lithuania, the Netherlands, Norway, Peru,
Poland, Slovenia, Spain, Sweden, Switzerland, the United Kingdom and the United States.

Most of them work right away. These take more work:

- **Brazil and Norway** want a free key. RivRetrieve's guide says how to get it
  ([Brazil](https://rivretrieve.github.io/providers/br_ana/),
  [Norway](https://rivretrieve.github.io/providers/no_nve/)).
- **Canada, Chile, Poland and most of Spain** give their flows as one large file, 280 MB in the case of
  Canada. Load it once with `rivretrieve.download("ca_eccc")` (or `"cl_dga"`, `"pl_imgw"`, `"es_cedex"`).
- **The United States** allow a limited number of questions per hour. When it is used up, you see
  a line like "Waiting 1139s", and it goes on by itself. With a
  [free key](https://api.waterdata.usgs.gov/signup/) you may ask more. RivRetrieve reads it from
  the environment variable `USGS_API_KEY`.
- **Czechia** takes two to four minutes per gauge, and **Lithuania** and **Peru** much longer.
- **Bavaria** refuses for some minutes when it is asked too much at once. The result then says so in
  `notes`. Try again a little later.

## Where it goes wrong

- **Floods.** The highest days are the least sure. Don't build a dam or a bridge on an estimated
  flood alone.
- **Dry and small rivers.** Rivers that fall dry are hard, and so are streams where it rains on one
  valley but not on the next. `error` and the range tell you.
- **New dams.** regauge knows how two gauges belong together in the years when both measured. If a dam
  was built after your gauge had closed, the estimate shows the river without it.
- **Splits.** Where a river splits, the map doesn't know how the water is divided. For a place below
  a split, `at()` only uses gauges on the same branch.
- **Short records.** `complete()` needs about two years to learn from.
- **Two flows for one day.** If an agency publishes two different flows for one day, that day and
  the two before and after it count as missing.
- **Records that are not measured.** regauge believes what is published. Where an agency has drawn a
  straight line through a long hole, it takes the line for the real flow.
- **An estimate is not a measurement.** Say so when you publish it. `kind` tells you which is which.

## Where files are kept

The river maps are loaded with [pyhydrosheds](https://github.com/sofia2027/pyhydrosheds). Each
region is downloaded once, 9 to 108 MB, and `pyhydrosheds.cache_dir()` shows the folder. The flows
are only kept until you close Python, so the next time you get the newest ones. The large files of
Canada and the others stay on your computer until you delete them with
`rivretrieve.clear_cache("ca_eccc")`.

## Credits

- **Flows:** the public agencies of each country, through
  [RivRetrieve](https://doi.org/10.5281/zenodo.25577404) by Nicolas Lazaro, Thiago Nascimento, Simon
  Moulds and Frederik Kratzert. Every agency has
  [its own terms](https://rivretrieve.github.io/#river-data-and-where-to-find-them).
  `rg.citation(record)` names the ones that you used.
- **Rivers:** [HydroRIVERS](https://www.hydrosheds.org/products/hydrorivers) from HydroSHEDS, under
  its own [licence](https://data.hydrosheds.org/file/technical-documentation/HydroSHEDS_TechDoc_v1_4.pdf)
  (Appendix A). `rg.citation()` prints the text they ask for.
- **Flow of the Potomac:** U.S. Geological Survey,
  [listed here](https://github.com/sofia2027/regauge/tree/main/examples).
- **Related work:** [GapLens](https://github.com/MeawMan/gaplens),
  [Hydro Gap Fill](https://github.com/hpmadival/Hydro-Gap-Fill) and
  [gapIt](https://github.com/LIST-LUXEMBOURG/gapIt) fill gaps in files that you bring, with many methods to
  choose from. [GSIM-PLUS](https://essd.copernicus.org/preprints/essd-2026-316/) is a worldwide set of
  completed monthly flows from 1995 to 2015.

The code is MIT licensed. This is an unofficial package, not affiliated with HydroSHEDS, WWF,
RivRetrieve or any of the agencies.

## Development

```
pip install -e ".[test]"
pytest -m "not network"    # offline
pytest -m network          # loads real flows and a river map
```
