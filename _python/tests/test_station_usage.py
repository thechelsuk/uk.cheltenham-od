"""Offline tests for the station usage fetcher (station-usage.py): finding
ORR's Table 1410 CSV and Table 1415 spreadsheet from the statistics page,
reading Cheltenham Spa's latest breakdown and its time series back to 1997-98,
and refusing a release whose two tables disagree.

Run from the repository root:
    .venv/bin/python -m pytest _python/tests
"""
import importlib.util
import io
import json
import pathlib

import pandas as pd
import pytest

SPEC = importlib.util.spec_from_file_location(
    "station_usage", pathlib.Path(__file__).resolve().parents[1] / "station-usage.py")
assert SPEC is not None and SPEC.loader is not None
su = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(su)

STATS_PAGE = """
<a href="/statistics/usage/estimates-of-station-usage/table-1410-passenger-entries-and-exits-and-interchanges-by-station/">Table 1410</a>
<a href="/statistics/usage/estimates-of-station-usage/table-1410-passenger-entries-and-exits-and-interchanges-by-station-1/">Table 1410 (csv)</a>
<a href="/statistics/usage/estimates-of-station-usage/table-1415-time-series-of-passenger-entries-and-exits-and-interchanges-by-station/">Table 1415</a>
<a href="/media/msigcn24/station-usage-2024-25-statistical-release.pdf">Release</a>
"""
PAGE_1410_ODS = '<a href="/media/1907/table-1410-passenger-entries-and-exits-and-interchanges-by-station.ods?cb=abc">Download</a>'
PAGE_1410_CSV = '<a href="/media/1909/table-1410-passenger-entries-and-exits-and-interchanges-by-station.csv?cb=def">Download</a>'
PAGE_1415 = '<a href="/media/1908/table-1415-time-series-of-passenger-entries-and-exits-and-interchanges-by-station.ods?cb=ghi">Download</a>'

CSV_HEADER = ('﻿Station name,"Entries and exits: \nFull price tickets"," Entries and exits: \nReduced price tickets",'
              '"Entries and exits:\nSeason tickets","Entries and exits:\nAll tickets","Entries and exits:\nRank",'
              'Interchanges,Main origin or destination station,'
              'Number of journeys to or from main origin or destination station,Data source or adjustments,'
              'Estimates supplemented by local ticketing data or by retailing organisation,Quality limitations,'
              'Additional information,National Location Code (NLC),"Three Letter Code\n(TLC)",Region,'
              'Station facility owner,Station group\n')
CSV_ROWS = (
    'Abbey Wood,"4,334,666","6,912,094","2,005,250","13,252,016",50,"97,790",London Liverpool Street,"1,000",'
    '[z],[z],[z],[z],5131,ABW,London,Elizabeth line,[z]\n'
    'Cheltenham Spa,"562,898","1,972,580","61,002","2,596,480",230,"306,934",Bristol Temple Meads,"364,162",'
    '[z],[z],[z],[z],4731,CNM,South West,Great Western Railway,[z]\n'
)
CSV_TEXT = CSV_HEADER + CSV_ROWS

YEARS = ["Apr 2002 to Mar 2003", "Apr 2003 to Mar 2004", "Apr 2019 to Mar 2020", "Apr 2020 to Mar 2021",
         "Apr 2022 to Mar 2023 [b]", "Apr 2025 to Mar 2026"]
CNM_EE = [881062, "[x]", 2590718, 462294, 1965252, 2596480]
CNM_INT = ["[x]", "[x]", 240837, 41713.4, 221843, 306934]


def sheet(title, values):
    """A 1415 worksheet as ORR lays it out: a title row, two note rows, then a
    header row and one row per station."""
    head = ["Sort", "Station name", "Three Letter Code\n(TLC)", "National Location Code (NLC)", "Region",
            "Local authority: district or unitary"] + YEARS
    rows = [
        [title] + [None] * (len(head) - 1),
        ["This worksheet contains one table."] + [None] * (len(head) - 1),
        ["Some shorthand is used in this table, [x] = data not available"] + [None] * (len(head) - 1),
        head,
        [1, "Abbey Wood", "ABW", 5131, "London", "Greenwich"] + [1, 2, 3, 4, 5, 6],
        [522, "Cheltenham Spa", "CNM", 4731, "South West", "Cheltenham"] + values,
    ]
    return pd.DataFrame(rows)


def ods_bytes(ee=None, interchanges=None):
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="odf") as writer:
        pd.DataFrame([["Table 1415"]]).to_excel(writer, sheet_name="Cover_sheet", header=False, index=False)
        sheet("Table 1415a", ee or CNM_EE).to_excel(
            writer, sheet_name="1415a_Entries_and_Exits", header=False, index=False)
        sheet("Table 1415b", interchanges or CNM_INT).to_excel(
            writer, sheet_name="1415b_Interchanges", header=False, index=False)
    return buf.getvalue()


class FakeResponse:
    def __init__(self, text="", content=None):
        self.text = text
        self.content = content if content is not None else text.encode("utf-8")

    def raise_for_status(self):
        pass


def fake_get(csv_text=CSV_TEXT, ods=None):
    ods = ods if ods is not None else ods_bytes()

    def get(url, **kwargs):
        if url == su.PAGE_URL:
            return FakeResponse(STATS_PAGE)
        if url.endswith("by-station/"):
            return FakeResponse(PAGE_1410_ODS)
        if url.endswith("by-station-1/"):
            return FakeResponse(PAGE_1410_CSV)
        if "table-1415" in url and url.endswith("/"):
            return FakeResponse(PAGE_1415)
        if ".csv" in url:
            return FakeResponse(content=csv_text.encode("utf-8"))
        if ".ods" in url:
            return FakeResponse(content=ods)
        raise AssertionError(f"unexpected URL {url}")
    return get


# Finding the downloads

def test_table_pages_are_found_on_the_statistics_page():
    pages = su.table_pages(STATS_PAGE, "1410")
    assert pages == [
        su.BASE_URL + "/statistics/usage/estimates-of-station-usage/"
        "table-1410-passenger-entries-and-exits-and-interchanges-by-station/",
        su.BASE_URL + "/statistics/usage/estimates-of-station-usage/"
        "table-1410-passenger-entries-and-exits-and-interchanges-by-station-1/",
    ]
    assert len(su.table_pages(STATS_PAGE, "1415")) == 1


def test_download_link_keeps_the_query_string_off():
    assert su.download_link(PAGE_1410_CSV, "csv") == (
        su.BASE_URL + "/media/1909/table-1410-passenger-entries-and-exits-and-interchanges-by-station.csv")
    assert su.download_link(PAGE_1410_CSV, "ods") is None


def test_find_download_walks_each_table_page_until_one_has_the_format(monkeypatch):
    monkeypatch.setattr(su.helper, "get", fake_get())
    assert su.find_download("1410", "csv").endswith("table-1410-passenger-entries-and-exits-and-interchanges-by-station.csv")
    assert su.find_download("1415", "ods").endswith(".ods")


def test_find_download_says_what_went_missing(monkeypatch):
    monkeypatch.setattr(su.helper, "get", fake_get())
    with pytest.raises(ValueError, match="Table 1415 .xlsx"):
        su.find_download("1415", "xlsx")


# Table 1410: the latest year

def test_parse_row_reads_a_csv_without_a_title_row():
    import csv
    rows = list(csv.reader(io.StringIO(CSV_TEXT.lstrip("﻿"))))
    record = su.parse_row(rows, "CNM")
    assert record["Station name"] == "Cheltenham Spa"
    assert record["Entries and exits: All tickets"] == "2,596,480"
    assert record["Entries and exits: Reduced price tickets"] == "1,972,580"


def test_parse_row_still_reads_a_csv_with_a_title_row():
    import csv
    text = "Table 1410: annual data, April 2024 to March 2025\n" + CSV_TEXT.lstrip("﻿")
    rows = list(csv.reader(io.StringIO(text)))
    assert su.parse_row(rows, "CNM")["Interchanges"] == "306,934"


def test_parse_row_fails_loudly_when_the_station_is_missing():
    import csv
    rows = list(csv.reader(io.StringIO(CSV_HEADER.lstrip("﻿"))))
    with pytest.raises(ValueError, match="CNM"):
        su.parse_row(rows, "CNM")


# Table 1415: the time series

def test_year_labels():
    assert su.year_label("Apr 2025 to Mar 2026") == ("2025-26", "April 2025 to March 2026")
    assert su.year_label("Apr 2022 to Mar 2023 [b]") == ("2022-23", "April 2022 to March 2023")
    assert su.year_label("Apr 1999 to Mar 2000") == ("1999-00", "April 1999 to March 2000")
    assert su.year_label("Region") is None


def test_series_reads_the_stations_row_and_marks_missing_years():
    series = su.series(sheet("Table 1415a", CNM_EE), "CNM")
    assert list(series) == ["2002-03", "2003-04", "2019-20", "2020-21", "2022-23", "2025-26"]
    assert series["2002-03"] == ("April 2002 to March 2003", 881062)
    assert series["2003-04"] == ("April 2003 to March 2004", None)
    assert series["2025-26"] == ("April 2025 to March 2026", 2596480)


def test_series_rounds_fractional_estimates():
    series = su.series(sheet("Table 1415b", CNM_INT), "CNM")
    assert series["2020-21"][1] == 41713


def test_history_joins_the_two_worksheets_oldest_first():
    history = su.history(ods_bytes(), "CNM")
    assert [h["year"] for h in history] == ["2002-03", "2003-04", "2019-20", "2020-21", "2022-23", "2025-26"]
    first, gap, last = history[0], history[1], history[-1]
    assert first == {"year": "2002-03", "period": "April 2002 to March 2003",
                     "entries_exits": 881062, "entries_exits_display": "881,062",
                     "interchanges": None, "interchanges_display": ""}
    assert gap["entries_exits"] is None and gap["entries_exits_display"] == ""
    assert last["interchanges_display"] == "306,934"


# The whole run

def run(monkeypatch, tmp_path, **kwargs):
    out = tmp_path / "station-usage.json"
    monkeypatch.setattr(su, "OUT", str(out))
    monkeypatch.setattr(su.helper, "get", fake_get(**kwargs))
    su.main()
    return json.loads(out.read_text())


def test_main_keeps_the_latest_year_shape_and_adds_the_history(monkeypatch, tmp_path):
    data = run(monkeypatch, tmp_path)
    assert data["period"] == "April 2025 to March 2026"
    assert data["year"] == "2025-26"
    assert data["licence"] == "Open Government Licence v3.0"
    station = data["station"]
    assert station["name"] == "Cheltenham Spa"
    assert station["entries_exits"]["all"] == 2596480
    assert station["entries_exits_display"]["season"] == "61,002"
    assert station["rank_display"] == "230"
    assert station["interchanges_display"] == "306,934"
    assert station["main_destination"] == "Bristol Temple Meads"
    assert station["main_destination_journeys_display"] == "364,162"
    assert data["csv_url"].endswith(".csv")
    assert data["history_url"].endswith(".ods")
    assert len(data["history"]) == 6
    assert data["history"][-1]["year"] == "2025-26"


def test_main_works_out_the_peak_and_the_change_on_the_year_before(monkeypatch, tmp_path):
    data = run(monkeypatch, tmp_path)
    assert data["first_year"] == "2002-03"
    assert data["peak"] == {"year": "2025-26", "entries_exits": 2596480, "entries_exits_display": "2,596,480"}
    # 2022-23 is the row before 2025-26 in the fake table, so the change is against it.
    assert data["change"] == {"from_year": "2022-23", "percent": 32.1, "percent_display": "32.1",
                              "direction": "up"}


def test_main_refuses_tables_that_disagree_on_the_latest_year(monkeypatch, tmp_path):
    ee = CNM_EE[:-1] + [2500000]
    with pytest.raises(ValueError, match="disagree"):
        run(monkeypatch, tmp_path, ods=ods_bytes(ee=ee))
    assert not (tmp_path / "station-usage.json").exists()
