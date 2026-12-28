"""In which years did a gauge measure the flow? Writes src/regauge/years.csv.

Some agencies list gauges that never measured a flow, or that closed long ago, and RivRetrieve's
list doesn't say so. Without knowing it, regauge would ask these gauges for help in vain. Four of
the agencies can tell the years of all their gauges in a few questions:

    python tools/years_of_flow.py

This takes about twelve minutes. Do it again before a release. A gauge without a first year never
measured a flow, and one without a last year still does, or did so in the last five years.
"""

import csv
import json
import time
import urllib.parse
import urllib.request
from collections.abc import Iterable, Iterator
from pathlib import Path

import rivretrieve as rr

FILE = Path(__file__).parents[1] / "src" / "regauge" / "years.csv"
NOW = time.localtime().tm_year
#: Some agencies take years to check their values before they publish them. A gauge without any
#: news for less than five years may go on, so it counts as open.
STILL_OPEN = NOW - 5


def ask(url: str, *, question: dict | None = None, body: dict | None = None) -> dict | list:
    """Ask a web service, politely: once a second."""
    time.sleep(1)
    if question:
        url += "?" + urllib.parse.urlencode(question)
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    data = json.dumps(body).encode() if body else None
    with urllib.request.urlopen(urllib.request.Request(url, data, headers), timeout=120) as answer:
        return json.loads(answer.read() or "{}")


def netherlands(places: list[str]) -> Iterator[tuple[str, int]]:
    """Places and years with at least two days of flow. Most places only measure the level."""
    url = "https://ddapi20-waterwebservices.rijkswaterstaat.nl"
    # Measured flow in surface water (OW), as the average of a day (GEM24H).
    flow = {"Compartiment": {"Code": "OW"}, "Grootheid": {"Code": "Q"}, "ProcesType": "meting"}
    flow["WaardeBewerkingsMethode"] = {"Code": "GEM24H"}
    for first in range(0, len(places), 50):
        question = {
            "AquoMetadataLijst": [flow],
            "Groeperingsperiode": "Jaar",
            "LocatieLijst": [{"Code": place} for place in places[first : first + 50]],
            "Periode": {
                "Begindatumtijd": "1900-01-01T00:00:00.000+01:00",
                "Einddatumtijd": f"{NOW}-12-31T00:00:00.000+01:00",
            },
        }
        answer = ask(f"{url}/ONLINEWAARNEMINGENSERVICES/OphalenAantalWaarnemingen", body=question)
        for series in answer.get("AantalWaarnemingenPerPeriodeLijst", []):
            for part in series["AantalMetingenPerPeriodeLijst"]:
                if part["AantalMetingen"] > 1:
                    yield series["Locatie"]["Code"], part["Groeperingsperiode"]["Jaarnummer"]


def australia() -> Iterator[tuple[str, int]]:
    """The first and the last year of every gauge. The list also has groundwater bores."""
    question = {
        "service": "kisters",
        "type": "queryServices",
        "request": "getTimeseriesList",
        "datasource": "0",
        "format": "json",
        "parametertype_name": "Water Course Discharge",
        "ts_name": "DMQaQc.Merged.DailyMean.24HR",
        "returnfields": "station_no,coverage",
    }
    _, *rows = ask("https://www.bom.gov.au/waterdata/services", question=question)
    for station, first, last in rows:
        if first and last:
            yield station, int(first[:4])
            yield station, min(int(last[:4]), NOW)


def united_states() -> Iterator[tuple[str, int]]:
    """The first and the last year of every gauge."""
    question = {
        "f": "json",
        "parameter_code": "00060",
        "statistic_id": "00003",
        "properties": "monitoring_location_id,begin,end",
        "skipGeometry": "true",
        "limit": "10000",
    }
    url = "https://api.waterdata.usgs.gov/ogcapi/v1/collections/time-series-metadata/items"
    page = ask(url, question=question)
    while True:
        for series in page["features"]:
            about = series["properties"]
            if about["begin"] and about["end"]:
                station = about["monitoring_location_id"].removeprefix("USGS-")
                yield station, int(about["begin"][:4])
                yield station, int(about["end"][:4])
        links = [link["href"] for link in page["links"] if link["rel"] == "next"]
        if not links or not page["features"]:
            break
        page = ask(links[0])


def finland() -> Iterator[tuple[str, int]]:
    """Who measured on the first of January or the first of July, year by year."""
    url = "https://rajapinnat.ymparisto.fi/api/Hydrologiarajapinta/1.1/odata/Virtaama"
    for year in range(1847, NOW + 1):
        for day in ("01-01", "07-01"):
            page = {"value": range(500)}
            skip = 0
            while len(page["value"]) == 500:
                when = f"Aika eq datetime'{year}-{day}T00:00:00'"
                question = {"$filter": when, "$select": "Paikka_Id", "$skip": skip}
                page = ask(url, question=question)
                for row in page["value"]:
                    yield str(row["Paikka_Id"]), year
                skip += 500


def main() -> None:
    def listed(provider: str) -> list[str]:
        found = rr.find(provider=provider, quantity="discharge", frequency="P1D")
        return sorted(rr.metadata(found)["station_id"].to_list())

    services: dict[str, Iterable[tuple[str, int]]] = {
        "au_bom": australia(),
        "fi_syke": finland(),
        "nl_rws": netherlands(listed("nl_rws")),
        "usgs_nwis": united_states(),
    }
    with FILE.open("w", encoding="utf-8", newline="") as file:
        table = csv.writer(file, lineterminator="\n")
        table.writerow(["gauge", "first", "last"])
        for provider, found in services.items():
            years: dict[str, list[int]] = {}
            for station, year in found:
                years.setdefault(station, []).append(year)
            names = listed(provider)
            for station in names:
                first, last = min(years.get(station, [""])), max(years.get(station, [""]))
                still_open = last != "" and last >= STILL_OPEN
                table.writerow([f"{provider}:{station}", first, "" if still_open else last])
            print(provider, len(names), "listed,", len(set(names) & set(years)), "with a flow")


if __name__ == "__main__":
    main()
