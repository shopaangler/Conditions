"""Save the current Virginia DWR daily trout stocking table as CSV."""

import csv
from datetime import datetime
from io import StringIO
from pathlib import Path
from urllib.request import Request, urlopen

from lxml import html


SOURCE_URL = "https://dwr.virginia.gov/fishing/trout-stocking-schedule/"
CSV_PATH = Path(__file__).resolve().parents[1] / "data" / "trout_stocking.csv"
SOURCE_HEADERS = ("Date", "County", "Waterbody", "Category", "Species Stocked")
CSV_HEADERS = ("date", "county", "waterbody", "category", "species_stocked")


def cell_text(element):
    return " ".join(element.text_content().split())


def parse_stockings(page):
    tables = html.fromstring(page).xpath('//table[@id="stocking-table"]')
    if len(tables) != 1:
        raise ValueError("Expected one DWR stocking table. Existing CSV was preserved.")

    table = tables[0]
    headers = tuple(cell_text(cell) for cell in table.xpath("./thead/tr/th"))
    if headers != SOURCE_HEADERS:
        raise ValueError(f"Unexpected DWR stocking columns: {headers!r}")

    rows = []
    for row in table.xpath("./tbody/tr"):
        cells = row.xpath("./td")
        if len(cells) != len(CSV_HEADERS):
            raise ValueError("Unexpected number of cells in a DWR stocking row.")

        date, county, waterbody, category, species = cells
        stocking_date = datetime.strptime(cell_text(date), "%B %d, %Y").date()
        county_name = cell_text(county)
        waterbody_name = cell_text(waterbody).replace("[", " [")
        waterbody_name = " ".join(waterbody_name.split())
        if not county_name or not waterbody_name:
            raise ValueError("A DWR stocking row is missing its county or waterbody.")
        species_names = [cell_text(item) for item in species.xpath(".//li")]
        rows.append((
            stocking_date.isoformat(), county_name, waterbody_name,
            cell_text(category), "; ".join(species_names) if species_names else cell_text(species),
        ))

    if not rows:
        raise ValueError("The DWR stocking table is empty. Existing CSV was preserved.")
    return rows


def main():
    request = Request(SOURCE_URL, headers={"User-Agent": "Conditions-DWR-Stocking-CSV/1.0"})
    with urlopen(request, timeout=30) as response:
        rows = parse_stockings(response.read())

    output = StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(CSV_HEADERS)
    writer.writerows(rows)

    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    pending_path = CSV_PATH.with_suffix(".csv.tmp")
    pending_path.write_text(output.getvalue(), encoding="utf-8", newline="")
    pending_path.replace(CSV_PATH)
    print(f"Saved {len(rows)} Virginia DWR stocking records.")


if __name__ == "__main__":
    main()
