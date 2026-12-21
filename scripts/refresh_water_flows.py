"""Publish streamflow, gage height, and water temperature for the selected USGS sites."""

import csv
from datetime import datetime
from html import escape
from io import StringIO
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo


SITE_IDS = (
    "USGS-02020500", "USGS-02016000", "USGS-02011800", "USGS-02029000",
    "USGS-02031000", "USGS-02032250", "USGS-02032640", "USGS-01665500",
    "USGS-01666500", "USGS-01626850", "USGS-01626000", "USGS-02027500"
)
PARAMETER_CODES = "00065,00060,00010"
API_URL = "https://api.waterdata.usgs.gov/ogcapi/v1/collections"
FAVORITES_URL = (
    "https://waterdata.usgs.gov/favorites/#locationId="
    + ",".join(SITE_IDS)
    + "&amp;continuous="
    + PARAMETER_CODES
)
CSV_PATH = Path(__file__).resolve().parents[1] / "data" / "water_flows.csv"
HTML_PATH = CSV_PATH.with_suffix(".html")
PUBLIC_DATA_URL = "https://raw.githubusercontent.com/shopaangler/Conditions/main/data"
CSV_HEADERS = (
    "site_id", "site_name", "site_type", "discharge_cfs", "discharge_observed_at",
    "gage_height_ft", "gage_height_observed_at", "status",
    "water_temperature_c", "water_temperature_observed_at",
)
HTML_HEADERS = (
    "USGS site", "Location", "Site type", "Flow (cfs)", "Flow observed",
    "Gage height (ft)", "Height observed", "Status",
    "Water temperature (°C)", "Temperature observed",
)
EASTERN = ZoneInfo("America/New_York")


def fetch_properties(collection, **filters):
    query = urlencode({"f": "json", "limit": 100, **filters})
    request = Request(
        f"{API_URL}/{collection}/items?{query}",
        headers={"User-Agent": "Conditions-USGS-Water-Flows/1.0"},
    )
    with urlopen(request, timeout=30) as response:
        data = json.load(response)
    if any(link["rel"] == "next" for link in data["links"]):
        raise ValueError(f"Unexpected additional results for {collection}.")
    return [feature["properties"] for feature in data["features"]]


def build_rows(locations, observations):
    sites = {location["id"]: location for location in locations}
    missing = set(SITE_IDS) - sites.keys()
    if missing:
        raise ValueError(f"USGS did not return metadata for {', '.join(sorted(missing))}.")

    latest = {}
    for reading in observations:
        key = (reading["monitoring_location_id"], reading["parameter_code"])
        observed = datetime.fromisoformat(reading["time"])
        if key not in latest or observed > latest[key][0]:
            latest[key] = (observed, reading)

    rows = []
    for site_id in SITE_IDS:
        site = sites[site_id]
        flow = latest.get((site_id, "00060"))
        height = latest.get((site_id, "00065"))
        temperature = latest.get((site_id, "00010"))
        flow_value, flow_time = measurement_cells(flow)
        height_value, height_time = measurement_cells(height)
        temperature_value, temperature_time = measurement_cells(temperature)
        if site["site_type_code"] == "GW":
            status = "Groundwater well"
        elif not flow_value:
            status = "Flow unavailable"
        elif any(
            item and item[1]["approval_status"] == "Provisional"
            for item in (flow, height, temperature)
        ):
            status = "Provisional"
        else:
            status = flow[1]["approval_status"] or ""
        rows.append((
            site_id, " ".join(site["monitoring_location_name"].split()), site["site_type"],
            flow_value, flow_time, height_value, height_time, status,
            temperature_value, temperature_time,
        ))
    if not any(row[3] or row[5] for row in rows):
        raise ValueError("USGS returned no stream measurements. Existing files were preserved.")
    return rows


def measurement_cells(measurement):
    if not measurement or measurement[1]["value"] is None:
        return "", ""
    observed, reading = measurement
    return reading["value"], observed.astimezone(EASTERN).isoformat()


def display_time(timestamp):
    if not timestamp:
        return "—"
    return datetime.fromisoformat(timestamp).strftime("%b %d, %Y %I:%M %p")


def render_html(rows):
    display_rows = [
        (*row[:3], row[3] or "—", display_time(row[4]),
         row[5] or "—", display_time(row[6]), row[7],
         row[8] or "—", display_time(row[9]))
        for row in rows
    ]
    headings = "".join(f'<th scope="col">{escape(label)}</th>' for label in HTML_HEADERS)
    body = "\n".join(
        "<tr>" + "".join(f"<td>{escape(value)}</td>" for value in row) + "</tr>"
        for row in display_rows
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Virginia Water Flows</title>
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
    <h1 id="flows-title">Virginia Water Flows</h1>
    <p><a href="{FAVORITES_URL}" target="_blank" rel="noopener">USGS monitoring sites</a> ·
      <a href="{PUBLIC_DATA_URL}/{CSV_PATH.name}" target="_blank" rel="noopener">View CSV</a></p>
    <p>Latest USGS readings at each refresh. Observation times are shown in Eastern time.</p>
    <div class="table-container" role="region" aria-labelledby="flows-title" tabindex="0">
      <table>
        <thead><tr>{headings}</tr></thead>
        <tbody id="flow-rows">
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
        const rows = parsed.querySelectorAll("#flow-rows > tr");
        const columns = document.querySelectorAll(".table-container thead th").length;
        if (!rows.length || rows[0].cells.length !== columns) return;
        const replacement = document.createDocumentFragment();
        for (const row of rows) {{
          const newRow = replacement.appendChild(document.createElement("tr"));
          for (const cell of row.cells) {{
            newRow.insertCell().textContent = cell.textContent;
          }}
        }}
        document.getElementById("flow-rows").replaceChildren(replacement);
      }})
      .catch(() => {{ /* The embedded table remains readable if the request fails. */ }});
  </script>
</body>
</html>
"""


def main():
    site_filter = ",".join(SITE_IDS)
    locations = fetch_properties("monitoring-locations", id=site_filter)
    observations = fetch_properties(
        "latest-continuous", monitoring_location_id=site_filter, parameter_code=PARAMETER_CODES,
    )
    rows = build_rows(locations, observations)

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
    print(f"Saved {len(rows)} USGS monitoring sites to CSV and HTML.")


if __name__ == "__main__":
    main()
