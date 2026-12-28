# How good are the estimates?

Measured on 28 December 2026 with regauge 0.1.0, gaugelink 0.3.0, RivRetrieve 0.3.2 and
HydroRIVERS v1.0, at 170 gauges in 16 countries.

**None of the tested gauges played a part in making the method.** It was made with 80 gauges in
Britain and 60 in the United States. [known_gauges.txt](known_gauges.txt) names them, their
helpers, and all others that were looked at on the way, and [looked_at.txt](looked_at.txt) the ones
that were looked at later. When the method was fixed, the gauges for this page were drawn at random,
and tested once. Nothing in the method was changed afterwards, and the failures are shown as well.

How far off a day is, is the difference between the estimate and the real flow, in percent of the
real flow. For each gauge, the tables use its typical day: half of the days are closer, half are
further off. Each number in a table is the middle one of its gauges.

## As if the gauge had closed at the end of 2014

Everything that the gauge measured since 2015 is hidden, and `complete()` estimates it.

|  | gauges | regauge | expected | nearest gauge | usual flow of the day | range holds |
|---|---|---|---|---|---|---|
| Australia | 10 | 52% | 44% | 76% | 83% | 92% |
| Austria | 10 | 10% | 11% | 26% | 34% | 90% |
| Belgium (Wallonia) | 10 | 10% | 9% | 30% | 50% | 85% |
| Britain | 9 | 15% | 15% | 36% | 44% | 90% |
| Colombia | 9 | 21% | 22% | 34% | 37% | 91% |
| Czechia | 9 | 15% | 12% | 32% | 58% | 88% |
| Estonia | 9 | 26% | 21% | 29% | 45% | 93% |
| Finland | 8 | 15% | 18% | 35% | 44% | 90% |
| France | 9 | 15% | 15% | 43% | 74% | 90% |
| Germany (Bavaria) | 10 | 16% | 15% | 34% | 49% | 89% |
| Germany (other states) | 10 | 15% | 12% | 23% | 55% | 85% |
| Ireland | 10 | 13% | 13% | 25% | 47% | 84% |
| Italy (Emilia-Romagna) | 10 | 42% | 36% | 61% | 54% | 79% |
| Slovenia | 10 | 13% | 16% | 30% | 45% | 92% |
| Sweden | 9 | 22% | 21% | 41% | 32% | 91% |
| Switzerland | 10 | 18% | 21% | 31% | 45% | 92% |
| United States | 8 | 21% | 21% | 46% | 53% | 92% |
| **All** | 160 | 17% | 16% | 34% | 48% | 90% |

- **Expected** is what regauge itself says before it sees the hidden days: `record.error`.
- **Nearest gauge** is the flow of the nearest gauge that went on measuring, scaled to the same
  average.
- **Usual flow of the day** is the middle flow around that day of the year, from the years before.
- **Range holds** is the share of the days on which the real flow lies between `low` and `high`.
  It should be 90%.

Half of the gauges lie between 10% and 27%. regauge was closer than the nearest gauge at 134 of 156 gauges,
and closer than the usual flow of the day at 153 of 160. Averaged over all gauges, the range holds the real
flow on 87% of the days.

**It knows how sure it is.** The more error it expected, the more there was:

| regauge expected | gauges | really off by |
|---|---|---|
| less than 10% | 35 | 7% |
| 10 to 20% | 61 | 14% |
| 20 to 30% | 30 | 23% |
| more than 30% | 34 | 41% |

**The larger the river, the better:**

| land that drains to the gauge | gauges | off by |
|---|---|---|
| less than 100 km² | 28 | 21% |
| 100 to 1,000 km² | 67 | 15% |
| 1,000 to 10,000 km² | 20 | 9% |
| more than 10,000 km² | 5 | 4% |

## Holes in a record that goes on

Here 90 days are missing 6 times, 30 days 12 times, 15 days 20 times, 7 days 30 times, 3 days 50
times and one day 100 times, all at once.

| days | regauge | straight line | regauge was closer at |
|---|---|---|---|
| 1 | 3.2% | 4.1% | 91 of 155 gauges |
| 3 | 4.4% | 7.1% | 108 of 155 gauges |
| 7 | 6.0% | 13.1% | 129 of 155 gauges |
| 15 | 7.5% | 17.9% | 138 of 155 gauges |
| 30 | 8.9% | 26.6% | 146 of 155 gauges |
| 90 | 11.5% | 39.1% | 150 of 155 gauges |

The range held the real flow on 91% of these days.

## As if there had never been a gauge

The whole record is hidden, and `at()` estimates 2010 to 2019 from the position and the published
land area alone.

|  | gauges | regauge | expected | nearest gauge by land | range holds |
|---|---|---|---|---|---|
| Australia | 8 | 52% | 43% |  | 85% |
| Austria | 10 | 13% | 17% | 33% | 99% |
| Belgium (Wallonia) | 10 | 23% | 14% | 51% | 94% |
| Britain | 10 | 45% | 24% | 56% | 91% |
| Colombia | 10 | 51% | 40% |  | 97% |
| Czechia | 10 | 21% | 25% | 48% | 92% |
| Estonia | 9 | 26% | 24% | 27% | 96% |
| Finland | 8 | 42% | 52% |  | 97% |
| France | 10 | 26% | 31% | 67% | 97% |
| Germany (Bavaria) | 10 | 21% | 18% | 48% | 92% |
| Germany (other states) | 10 | 19% | 19% | 23% | 93% |
| Ireland | 10 | 18% | 20% | 25% | 94% |
| Italy (Emilia-Romagna) | 9 | 31% | 53% |  | 98% |
| Slovenia | 10 | 18% | 28% | 52% | 99% |
| Sweden | 7 | 47% | 31% | 36% | 74% |
| Switzerland | 10 | 30% | 33% | 50% | 96% |
| United States | 9 | 32% | 30% | 52% | 96% |
| **All** | 160 | 27% | 27% | 42% | 96% |

**Nearest gauge by land** is the flow of the nearest gauge, scaled by the land that drains to both.

regauge was closer than that at 89 of 120 gauges. Some agencies don't say how much land drains to a gauge, so
there is nothing to compare with.

The range is less reliable here. At most gauges it is too wide, but at 23 of 160 it held the real flow on
less than 70% of the days. Some of these are canals, or lie below a dam or a place where water is taken
out. Nothing in the position of a gauge tells that. The worst one is the lower Gila River in Arizona:
149,831 km² of land drain to it, but so little water arrives that the estimates were more than 150 times
too high. At 9 gauges, `at()` found no river on the map that fits, and said so.

## Where it failed

**At 10 of the 170 gauges, no neighbour could help**, and regauge left the days empty:

- Aguaclara in Colombia lies below a hydropower dam
- Zlín svod in Czechia is listed with 0 km² of land that drains to it
- Rannu-Jõesuu in Estonia is where a river leaves a large lake
- Permantokoski in Finland is a hydropower station
- Päijännetunneli in Finland is a water tunnel
- The Canal d'Asté in France is a canal
- Seitevare in Sweden is a hydropower station
- St Johns Beck in Britain lies right below a reservoir
- Fish Creek in the United States follows the season so closely that no neighbour knew more than its usual flow
- The Reservation Main Canal in the United States is a canal

If these counted as the worst of all, the middle gauge would be 18% off instead of 17%.

**Rivers with nearly no water, and canals.** Australia (52%) and Emilia-Romagna (42%) have the worst numbers.
Six of the ten Australian rivers had next to no water on 47 to 92% of the days from 2016 to 2019, and two other
gauges stand at a canal and at a conduit. In Emilia-Romagna, four rivers were that low on 12 to 30% of the days,
and one gauge stands at a canal. In Austria and Slovenia, this hardly ever happened. Next to no water means less
than 5% of the average flow. A few litres are a large percentage then.

**It believes what is published.** After a flood in 2016, one gauge in Tasmania published a straight line for
nearly four months. regauge took it for a measured flow. Its neighbour, the Meander River at Deloraine Bridge, was
estimated far too high for as long. This was seen when the test was over, so nothing was changed. Noticing such
lines is a task for a later version.

**Two results are too good.** The flow that is published for S-chanf in Switzerland is exactly 90% of the flow
at the next gauge, and Comblain-au-Pont in Belgium follows its neighbour just as closely. They are in the tables
like all others. Without them, the middle gauge would be 17.5% off instead of 17.1%.

## Which gauges

For each agency, the gauges were taken in random order until ten had at least ten years of
measurements up to 2014 and three years after, or until 60 had been tried. The seed is fixed, so
that everybody gets the same order. If the same gauge has a second name, or a second agency publishes
the same numbers, that one may not help.

| agency | tried | tested |
|---|---|---|
| Australia, `au_bom` | 11 | 10 |
| Austria, `at_ehyd` | 12 | 10 |
| Belgium (Wallonia), `be_wal` | 17 | 10 |
| Britain, `uk_nrfa` | 10 | 10 |
| Colombia, `co_ideam` | 20 | 10 |
| Czechia, `cz_chmi` | 16 | 10 |
| Estonia, `ee_est` | 13 | 10 |
| Finland, `fi_syke` | 10 | 10 |
| France, `fr_hubeau` | 15 | 10 |
| Germany (Bavaria), `de_bayern` | 24 | 10 |
| Germany (other states), `de_niwis` | 10 | 10 |
| Ireland, `ie_opw` | 17 | 10 |
| Italy (Emilia-Romagna), `it_arpae` | 28 | 10 |
| Slovenia, `si_arso` | 28 | 10 |
| Sweden, `se_smhi` | 18 | 10 |
| Switzerland, `ch_foen` | 16 | 10 |
| United States, `usgs_nwis` | 11 | 10 |

One fault turned up on the way. Near a Belgian gauge, a canal in the Netherlands publishes a value
every ten minutes and calls each of them the day's average, and the loading went on without end. The
loading was corrected, and Belgium was tested again from the start. The method stayed as it was.

Bavaria's server refuses for some minutes when it is asked too much at once. That happened at 13
gauges, because several agencies were tested at the same time. The next gauges in the order took their
places.

The other 17 agencies were left out: they want a key, send all their flows as one large file, take
long to answer, or have few long records.

## What was tried before the method was fixed

These numbers come from the 140 known gauges, closed since the end of 2014. They made the choice, so
they are no proof.

| choice | typical day off by | taken |
|---|---|---|
| number of helpers | one 13.5%, two 10.3%, three 10.2%, four 9.5%, all 9.3% | up to four |
| years to learn from | ten 9.8%, fifteen 10.0%, twenty 10.1%, all since 1980 10.5% | fifteen |
| season | without 10.0%, one wave a year 10.0%, two 9.6%, three 9.6% | two waves |
| years on which both measured | two 10.7%, three 10.4%, five 9.9%, ten 9.7%, fifteen 9.6% | at least two |

The rows were measured one after the other, while the rest of the method still changed. So compare
the numbers within a row.

For a place that never had a gauge, nothing can be tested. But at the known gauges, how much the
helpers contradicted each other told how good the estimate was. The typical day was 12% off in the
third of the gauges where they agreed most, 19% in the middle third, and 33% where they agreed least.
That is where `error`, `low` and `high` come from after `at()`.

## Repeat it

[unseen_gauges.py](unseen_gauges.py) does all of this for one agency at a time. The results of
28 December 2026 are in [results](results).

```
pip install regauge
python unseen_gauges.py uk_nrfa results/uk_nrfa.csv
python unseen_gauges.py --tables results/*.csv
```

One gauge takes about 2 minutes for all three tests, most of it for loading. Test one agency after the
other, so that no server is asked too much at once. The agencies correct
their numbers now and then, so the results will not be exactly the same.
