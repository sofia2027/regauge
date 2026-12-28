# Example data

`potomac.csv` is the daily mean flow at four gauges in the USA from 1985 to 2009, in m³/s. The
gauge at Shepherdstown did not measure from 30 September 1994 to 30 September 2000, and closed on
29 September 2004. The other three went on.

| column | station | what it is |
|---|---|---|
| `shepherdstown` | `01618000` | Potomac River at Shepherdstown, West Virginia |
| `hancock` | `01613000` | Potomac River at Hancock, Maryland, further up |
| `point_of_rocks` | `01638500` | Potomac River at Point of Rocks, Maryland, further down |
| `shenandoah` | `01636500` | Shenandoah River at Millville, West Virginia, a side river |

Source: U.S. Geological Survey, National Water Information System,
https://doi.org/10.5066/F7P55KJN, read on 28 December 2026 through
[RivRetrieve](https://rivretrieve.github.io/) 0.3.2, converted from ft³/s and rounded to four
digits. [Public domain](https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits).
