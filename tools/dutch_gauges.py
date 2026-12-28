"""Which places in the Netherlands have a daily flow, and in which years?

RivRetrieve lists 689 places, but most of them only measure the water level. The agency can count
the days with a flow at many places at once, so this takes about a minute:

    python tools/dutch_gauges.py

It prints the places with a hundred days or more, with the first and the last year. Copy them to
_DUTCH in src/regauge/loading.py.
"""

import json
import time
import urllib.request

import rivretrieve as rr

URL = (
    "https://ddapi20-waterwebservices.rijkswaterstaat.nl"
    "/ONLINEWAARNEMINGENSERVICES/OphalenAantalWaarnemingen"
)
#: Measured flow in surface water (OW), as the average of a day (GEM24H).
WHAT = {
    "Compartiment": {"Code": "OW"},
    "Grootheid": {"Code": "Q"},
    "ProcesType": "meting",
    "WaardeBewerkingsMethode": {"Code": "GEM24H"},
}
AT_ONCE = 50


def count(places: list[str], first: int, last: int) -> dict[str, dict[int, int]]:
    """The number of days with a flow, by place and year."""
    question = {
        "AquoMetadataLijst": [WHAT],
        "Groeperingsperiode": "Jaar",
        "LocatieLijst": [{"Code": place} for place in places],
        "Periode": {
            "Begindatumtijd": f"{first}-01-01T00:00:00.000+01:00",
            "Einddatumtijd": f"{last}-12-31T00:00:00.000+01:00",
        },
    }
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    request = urllib.request.Request(URL, json.dumps(question).encode(), headers)
    with urllib.request.urlopen(request, timeout=120) as answer:
        text = answer.read()
    found: dict[str, dict[int, int]] = {}
    for series in json.loads(text)["AantalWaarnemingenPerPeriodeLijst"] if text else []:
        days = found.setdefault(series["Locatie"]["Code"], {})
        for part in series["AantalMetingenPerPeriodeLijst"]:
            year = part["Groeperingsperiode"]["Jaarnummer"]
            days[year] = max(days.get(year, 0), part["AantalMetingen"])
    return found


def main() -> None:
    listed = rr.find(provider="nl_rws", quantity="discharge", frequency="P1D", on_issue="ignore")
    places = sorted(rr.metadata(listed)["station_id"].to_list())
    found = {}
    for first in range(0, len(places), AT_ONCE):
        found |= count(places[first : first + AT_ONCE], 1900, time.localtime().tm_year)
        time.sleep(1)
    for place, days in sorted(found.items()):
        if sum(days.values()) >= 100:
            years = [year for year, number in days.items() if number > 1]
            print(f'    "{place}": ({min(years)}, {max(years)}),  # {sum(days.values())} days')


if __name__ == "__main__":
    main()
