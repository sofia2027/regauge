"""Which places in the Netherlands have a daily flow?

RivRetrieve lists 689 of them, but most only measure the water level. This asks every place for
its flow since 1900, one request per second, which takes about an hour, and writes the places that
have a daily flow and the number of days to a file. Copy those with a hundred days or more to
_DUTCH in src/regauge/loading.py.

    python tools/dutch_gauges.py dutch.txt
"""

import sys

import rivretrieve as rr

PERIODS = (
    ("2015-01-01", "2024-12-28"),
    ("2005-01-01", "2014-12-29"),
    ("1900-01-01", "2004-12-31"),
)


def main(path: str) -> None:
    found = rr.find(provider="nl_rws", quantity="discharge", frequency="P1D", statistic="mean")
    places = sorted(rr.metadata(found)["station_id"])
    with_flow: dict[str, int] = {}
    for start, end in PERIODS:
        left = [place for place in places if place not in with_flow]
        for i in range(0, len(left), 25):
            some = rr.pick(found, station=left[i : i + 25], on_issue="ignore")
            rows = rr.fetch(some, start=start, end=end, on_issue="ignore").to_polars()
            if rows.height:
                rows = rows.filter(rows["value"].is_not_null())
                with_flow |= dict(rows.group_by("station_id").len().rows())
            print(f"{start[:4]}: {min(i + 25, len(left))} of {len(left)}, {len(with_flow)} found")
            with open(path, "w", encoding="utf-8") as file:
                file.writelines(f"{place}\t{with_flow[place]}\n" for place in sorted(with_flow))


if __name__ == "__main__":
    main(sys.argv[1])
