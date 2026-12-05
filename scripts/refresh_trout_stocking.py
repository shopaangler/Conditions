"""Save the current Virginia DWR daily trout stocking table as CSV and HTML."""

import csv
from datetime import datetime
from html import escape
from io import StringIO
from pathlib import Path
from urllib.request import Request, urlopen

from lxml import html


SOURCE_URL = "https://dwr.virginia.gov/fishing/trout-stocking-schedule/"
CSV_PATH = Path(__file__).resolve().parents[1] / "data" / "trout_stocking.csv"
HTML_PATH = CSV_PATH.with_suffix(".html")
PUBLIC_DATA_URL = "https://raw.githubusercontent.com/shopaangler/Conditions/main/data"
SOURCE_HEADERS = ("Date", "County", "Waterbody", "Category", "Species Stocked")
CSV_HEADERS = ("date", "county", "waterbody", "category", "species_stocked")


def cell_text(element):
    return " ".join(element.text_content().split())


def parse_stockings(page):
    tables = html.fromstring(page).xpath('//table[@id="stocking-table"]')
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


def render_html(rows):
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
    <p><a href="{SOURCE_URL}">Virginia DWR source</a> ·
      <a href="{PUBLIC_DATA_URL}/{CSV_PATH.name}">View CSV</a></p>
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
        const rows = parsed.querySelectorAll("#stocking-rows > tr");
        if (!rows.length) return;
        const replacement = document.createDocumentFragment();
        for (const row of rows) {{
          const newRow = replacement.appendChild(document.createElement("tr"));
          for (const cell of row.cells) {{
            newRow.insertCell().textContent = cell.textContent;
          }}
        }}
        document.getElementById("stocking-rows").replaceChildren(replacement);
      }})
      .catch(() => {{ /* The embedded table remains readable if the request fails. */ }});
  </script>
</body>
</html>
"""


def main():
    request = Request(SOURCE_URL, headers={"User-Agent": "Conditions-DWR-Stocking-CSV/1.0"})
    with urlopen(request, timeout=30) as response:
        rows = parse_stockings(response.read())

    output = StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(CSV_HEADERS)
    writer.writerows(rows)

    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    outputs = ((CSV_PATH, output.getvalue()), (HTML_PATH, render_html(rows)))
    for path, content in outputs:
        path.with_suffix(path.suffix + ".tmp").write_text(content, encoding="utf-8", newline="")
    for path, _ in outputs:
        path.with_suffix(path.suffix + ".tmp").replace(path)
    print(f"Saved {len(rows)} Virginia DWR stocking records to CSV and HTML.")


if __name__ == "__main__":
    main()
