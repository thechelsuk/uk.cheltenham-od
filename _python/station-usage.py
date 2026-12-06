#!/usr/bin/env python3
"""Fetch Cheltenham Spa's passenger numbers from the Office of Rail and Road's
"estimates of station usage" and write _data/station-usage.json.

Two tables from the same annual release:
- Table 1410 (CSV): the latest year in detail, by ticket type, with the
  station's national rank and its busiest origin or destination.
- Table 1415 (ODS): entries and exits, and interchanges, for every year from
  April 1997 to March 1998 on, for the chart and the year-by-year table.

ORR's Data API (api.dataportal.orr.gov.uk) carries only performance and
passenger revenue tables so far, not station usage, so both tables are still
read from the statistics page. Each table has its own page there with a
download link whose media ID changes every release, so the links are scraped
rather than hardcoded. Runs monthly, which is plenty for figures published once
a year (each November).
"""
import csv
import io
import os
import re
from datetime import datetime, timezone

import pandas as pd

import helper

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "_data", "station-usage.json")

PAGE_URL = "https://dataportal.orr.gov.uk/statistics/usage/estimates-of-station-usage"
BASE_URL = "https://dataportal.orr.gov.uk"
LICENCE = "Open Government Licence v3.0"

CRS = "CNM"   # Cheltenham Spa

SHEET_ENTRIES_EXITS = "1415a_Entries_and_Exits"
SHEET_INTERCHANGES = "1415b_Interchanges"

YEAR_PATTERN = re.compile(r"^Apr (\d{4}) to Mar (\d{4})")


def table_pages(page_html, table):
    """Absolute links to every page for the given table number on the
    statistics page (Table 1410 has one page per download format)."""
    hrefs = re.findall(rf'href="([^"]*/table-{table}-[^"]*)"', page_html)
    return [h if h.startswith("http") else BASE_URL + h for h in dict.fromkeys(hrefs)]


def download_link(page_html, ext):
    """The /media/ download of the given format on a table page, without the
    cache-busting query string, or None."""
    match = re.search(rf'href="(/media/[^"?]*\.{ext})(?:\?[^"]*)?"', page_html)
    return BASE_URL + match.group(1) if match else None


def find_download(table, ext):
    resp = helper.get(PAGE_URL, timeout=30)
    resp.raise_for_status()
    for page in table_pages(resp.text, table):
        page_resp = helper.get(page, timeout=30)
        page_resp.raise_for_status()
        link = download_link(page_resp.text, ext)
        if link:
            return link
    raise ValueError(f"No Table {table} .{ext} download found from {PAGE_URL} — page markup may have changed.")


def to_int(value):
    """'2,418,292' -> 2418292; '[z]' (not applicable) or blank -> None."""
    digits = re.sub(r"[^\d]", "", value or "")
    return int(digits) if digits else None


def display(n):
    """2418292 -> '2,418,292' (empty string when the source had no figure).
    Layouts print these *_display fields rather than formatting in Liquid."""
    return f"{n:,}" if n is not None else ""


def parse_row(rows, crs):
    """Return the Table 1410 row for the station with the given three-letter
    code, keyed by its (whitespace-tidied) column headings. Older releases had
    a title row above the headings; the header row is found either way."""
    header_index = next(i for i, r in enumerate(rows) if r and r[0].strip() == "Station name")
    header = [re.sub(r"\s+", " ", h).strip() for h in rows[header_index]]
    for row in rows[header_index + 1:]:
        record = dict(zip(header, row))
        if record.get("Three Letter Code (TLC)") == crs:
            return record
    raise ValueError(f"Station {crs} not found in the ORR table")


def year_label(heading):
    """'Apr 2025 to Mar 2026' -> ('2025-26', 'April 2025 to March 2026');
    any trailing marker such as '[b]' (break in series) is ignored. None for
    a column that isn't a year."""
    match = YEAR_PATTERN.match(str(heading).strip())
    if not match:
        return None
    start, end = match.groups()
    return f"{start}-{end[2:]}", f"April {start} to March {end}"


def cell_int(value):
    """A Table 1415 cell: a number (sometimes fractional) or a shorthand such
    as '[x]' (not available) or '[z]' (not applicable)."""
    if isinstance(value, (int, float)) and not pd.isna(value):
        return int(round(value))
    return None


def series(frame, crs):
    """{'1997-98': (period, n), ...} for the station's row of one Table 1415
    worksheet, oldest first, with None for years ORR has no figure for."""
    rows = frame.values.tolist()
    header_index = next(i for i, r in enumerate(rows) if "Station name" in [str(c).strip() for c in r])
    header = [re.sub(r"\s+", " ", str(h)).strip() for h in rows[header_index]]
    crs_col = header.index("Three Letter Code (TLC)")
    for row in rows[header_index + 1:]:
        if str(row[crs_col]).strip() == crs:
            out = {}
            for heading, value in zip(header, row):
                label = year_label(heading)
                if label:
                    out[label[0]] = (label[1], cell_int(value))
            return out
    raise ValueError(f"Station {crs} not found in Table 1415")


def history(ods_content, crs):
    sheets = pd.read_excel(io.BytesIO(ods_content), engine="odf", header=None,
                           sheet_name=[SHEET_ENTRIES_EXITS, SHEET_INTERCHANGES])
    ee = series(sheets[SHEET_ENTRIES_EXITS], crs)
    interchanges = series(sheets[SHEET_INTERCHANGES], crs)
    out = []
    for year, (period, n) in ee.items():
        i = interchanges.get(year, (period, None))[1]
        out.append({
            "year": year,
            "period": period,
            "entries_exits": n,
            "entries_exits_display": display(n),
            "interchanges": i,
            "interchanges_display": display(i),
        })
    return out


def summarise(years):
    """The busiest year and the change on the year before the latest."""
    known = [y for y in years if y["entries_exits"] is not None]
    peak = max(known, key=lambda y: y["entries_exits"])
    latest, previous = known[-1], known[-2]
    pct = round((latest["entries_exits"] - previous["entries_exits"]) / previous["entries_exits"] * 100, 1)
    return {
        "first_year": known[0]["year"],
        "peak": {"year": peak["year"], "entries_exits": peak["entries_exits"],
                 "entries_exits_display": peak["entries_exits_display"]},
        "change": {"from_year": previous["year"], "percent": abs(pct), "percent_display": f"{abs(pct):.1f}",
                   "direction": "up" if pct >= 0 else "down"},
    }


def main():
    csv_url = find_download("1410", "csv")
    resp = helper.get(csv_url, timeout=60)
    resp.raise_for_status()
    rows = list(csv.reader(io.StringIO(resp.content.decode("utf-8-sig"))))
    record = parse_row(rows, CRS)

    history_url = find_download("1415", "ods")
    resp = helper.get(history_url, timeout=120)
    resp.raise_for_status()
    years = history(resp.content, CRS)
    latest = years[-1]

    entries_exits = {
        "all": to_int(record.get("Entries and exits: All tickets")),
        "full_price": to_int(record.get("Entries and exits: Full price tickets")),
        "reduced_price": to_int(record.get("Entries and exits: Reduced price tickets")),
        "season": to_int(record.get("Entries and exits: Season tickets")),
    }
    # Both tables come from the same release, so the latest year must match:
    # a mismatch means one download is stale or a column has moved.
    if entries_exits["all"] != latest["entries_exits"]:
        raise ValueError(f"Tables 1410 and 1415 disagree for {CRS} in {latest['year']}: "
                         f"{entries_exits['all']} vs {latest['entries_exits']}")
    rank = to_int(record.get("Entries and exits: Rank"))
    interchanges = to_int(record.get("Interchanges"))
    main_journeys = to_int(record.get("Number of journeys to or from main origin or destination station"))

    output = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": "Office of Rail and Road, estimates of station usage",
        "source_url": PAGE_URL,
        "licence": LICENCE,
        "csv_url": csv_url,
        "history_url": history_url,
        "period": latest["period"],
        "year": latest["year"],
        "station": {
            "name": record["Station name"],
            "crs": CRS,
            "region": record.get("Region", ""),
            "facility_owner": record.get("Station facility owner", ""),
            "entries_exits": entries_exits,
            "entries_exits_display": {k: display(v) for k, v in entries_exits.items()},
            "rank": rank,
            "rank_display": display(rank),
            "interchanges": interchanges,
            "interchanges_display": display(interchanges),
            "main_destination": record.get("Main origin or destination station", ""),
            "main_destination_journeys": main_journeys,
            "main_destination_journeys_display": display(main_journeys),
        },
        **summarise(years),
        "history": years,
    }

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    helper.write_json(OUT, output)

    print(f"Wrote {latest['period']} usage and {len(years)} years of history for {record['Station name']} to {OUT}")


if __name__ == "__main__":
    main()
