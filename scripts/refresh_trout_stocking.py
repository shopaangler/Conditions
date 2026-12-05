"""Save a rolling two-month Virginia DWR stocking archive as CSV and HTML."""

from calendar import monthrange
import csv
from datetime import datetime
from html import escape
from io import StringIO
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from lxml import html


SOURCE_URL = "https://dwr.virginia.gov/fishing/trout-stocking-schedule/"
CSV_PATH = Path(__file__).resolve().parents[1] / "data" / "trout_stocking.csv"
HTML_PATH = CSV_PATH.with_suffix(".html")
PUBLIC_DATA_URL = "https://raw.githubusercontent.com/shopaangler/Conditions/main/data"
SOURCE_HEADERS = ("Date", "County", "Waterbody", "Category", "Species Stocked")
CSV_HEADERS = ("date", "county", "waterbody", "category", "species_stocked")
EASTERN = ZoneInfo("America/New_York")


def archive_start(end_date):
    year, month_index = divmod(end_date.year * 12 + end_date.month - 1 - 2, 12)
    month = month_index + 1
    return end_date.replace(year=year, month=month, day=min(end_date.day, monthrange(year, month)[1]))


def archive_date(day):
    return f"{day:%B} {day.day}, {day.year}"


def cell_text(element):
    return " ".join(element.text_content().split())


def parse_stockings(page):
    document = html.fromstring(page)
    tables = document.xpath('//table[@id="stocking-table"]')
    if not tables and document.xpath(
        '//p[normalize-space(.)="Sorry, no results found for the criteria specified."]'
    ):
        return []
    if len(tables) != 1:
        raise ValueError("Expected one DWR stocking table. Existing files were preserved.")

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
        raise ValueError("The DWR stocking table is empty. Existing files were preserved.")
    return rows


def render_html(rows, start_label, end_label, archive_url):
    headings = "".join(f'<th scope="col">{escape(label)}</th>' for label in SOURCE_HEADERS)
    body = "\n".join(
        "<tr>" + "".join(f"<td>{escape(value)}</td>" for value in row) + "</tr>"
        for row in rows
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Virginia Trout Stocking</title>
  <style>
    body {{ margin: 2rem auto; max-width: 72rem; padding: 0 1rem; font: 1rem/1.5 system-ui; color: #182b29; }}
    h1 {{ line-height: 1.2; }}
    a {{ color: #075d51; }}
    .table-container {{ overflow-x: auto; }}
    table {{ border-collapse: collapse; width: 100%; }}
    th, td {{ text-align: left; padding: .65rem .8rem; border-bottom: 1px solid #d4e0db; vertical-align: top; }}
    th {{ background: #edf5f1; }}
    td:first-child {{ white-space: nowrap; }}
  </style>
</head>
<body>
  <main>
    <h1 id="stocking-title">Virginia Trout Stocking</h1>
    <p><a id="stocking-source" href="{escape(archive_url)}" target="_blank" rel="noopener">Virginia DWR archive</a> ·
      <a href="{PUBLIC_DATA_URL}/{CSV_PATH.name}" target="_blank" rel="noopener">View CSV</a></p>
    <p id="stocking-window">Stocking records from {start_label} through {end_label}.</p>
    <p id="stocking-empty"{' hidden' if rows else ''}>DWR reported no stockings for this period.</p>
    <div class="table-container" role="region" aria-labelledby="stocking-title" tabindex="0">
      <table>
        <thead><tr>{headings}</tr></thead>
        <tbody id="stocking-rows">
{body}
        </tbody>
      </table>
    </div>
  </main>
  <script>
    // Load the current snapshot even when GitHub Pages has an older deployment.
    fetch("{PUBLIC_DATA_URL}/{HTML_PATH.name}", {{ cache: "no-cache" }})
      .then(response => response.ok ? response.text() : "")
      .then(markup => {{
        if (!markup) return;
        const parsed = new DOMParser().parseFromString(markup, "text/html");
        const windowLabel = parsed.getElementById("stocking-window");
        const archiveLink = parsed.getElementById("stocking-source");
        const tableBody = parsed.getElementById("stocking-rows");
        if (!windowLabel || !archiveLink || !tableBody) return;
        const rows = tableBody.rows;
        const replacement = document.createDocumentFragment();
        for (const row of rows) {{
          const newRow = replacement.appendChild(document.createElement("tr"));
          for (const cell of row.cells) {{
            newRow.insertCell().textContent = cell.textContent;
          }}
        }}
        document.getElementById("stocking-rows").replaceChildren(replacement);
        document.getElementById("stocking-window").textContent = windowLabel.textContent;
        document.getElementById("stocking-source").search = archiveLink.search;
        document.getElementById("stocking-empty").hidden = rows.length > 0;
      }})
      .catch(() => {{ /* The embedded table remains readable if the request fails. */ }});
  </script>
</body>
</html>
"""


def main():
    end_date = datetime.now(EASTERN).date()
    start_date = archive_start(end_date)
    start_label = archive_date(start_date)
    end_label = archive_date(end_date)
    query = urlencode({"start_date": start_label, "end_date": end_label})
    archive_url = f"{SOURCE_URL}?{query}"
    request = Request(archive_url, headers={"User-Agent": "Conditions-DWR-Stocking-CSV/1.0"})
    with urlopen(request, timeout=30) as response:
        rows = parse_stockings(response.read())
    first_day, last_day = start_date.isoformat(), end_date.isoformat()
    if any(not first_day <= row[0] <= last_day for row in rows):
        raise ValueError("DWR returned a stocking outside the requested range. Existing files were preserved.")

    output = StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(CSV_HEADERS)
    writer.writerows(rows)

    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    outputs = (
        (CSV_PATH, output.getvalue()),
        (HTML_PATH, render_html(rows, start_label, end_label, archive_url)),
    )
    for path, content in outputs:
        path.with_suffix(path.suffix + ".tmp").write_text(content, encoding="utf-8", newline="")
    for path, _ in outputs:
        path.with_suffix(path.suffix + ".tmp").replace(path)
    print(f"Saved {len(rows)} Virginia DWR stocking records to CSV and HTML.")


if __name__ == "__main__":
    main()
