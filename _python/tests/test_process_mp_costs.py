import importlib.util
import pathlib

import pytest

SPEC = importlib.util.spec_from_file_location(
    "process_mp_costs", pathlib.Path(__file__).resolve().parents[1] / "local" / "process-mp-costs.py")
assert SPEC is not None and SPEC.loader is not None
costs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(costs)

HEADER = ("\ufeff\ufeffMP's name,Constituency,Office budget,Reason for budget set,Office spend,Staffing budget,"
          "Reason for budget set,Staffing spend,Winding-up spend,Accommodation budget,Accommodation spend,"
          "Travel and subsistence (uncapped),Other costs (uncapped),pID\n")
MAX = 'Max,Cheltenham BC,"£35,930.00",x,"£31,496.44","£263,370.00",x,"£259,642.31",N/A,"£39,110.00","£32,977.82","£17,053.97",£967.20,5055\n'
MP = {"id": 5055, "from": "2024-07-04", "to": None}


def write(tmp_path, text, name="totalSpend_25_26.csv"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_a_row_is_found_by_member_id_and_totalled(tmp_path):
    other = MAX.replace("5055", "15055").replace("31,496.44", "1.00")
    year = costs.read_year(write(tmp_path, HEADER + other + MAX), MP)
    assert year["year"] == "2025-26"
    assert year["total"] == 342137.74
    assert year["total_display"] == "£342,138"
    assert [t["name"] for t in year["types"]] == [
        "Staffing", "Office", "Accommodation", "Travel and subsistence", "Other"]
    assert year["staffing_pct"] == 76


def test_a_year_the_mp_joined_part_way_through_says_so(tmp_path):
    assert costs.read_year(write(tmp_path, HEADER + MAX, "totalSpend_24_25.csv"), MP)["part_from"] == "2024-07-04"
    assert costs.read_year(write(tmp_path, HEADER + MAX), MP)["part_from"] is None


def test_winding_up_costs_are_shown_when_there_are_any(tmp_path):
    year = costs.read_year(write(tmp_path, HEADER + MAX.replace("N/A", '"£1,000.00"')), MP)
    assert "Winding up" in [t["name"] for t in year["types"]]


def test_an_mp_missing_from_a_year_is_skipped(tmp_path):
    assert costs.read_year(write(tmp_path, HEADER), MP) is None


def test_a_file_without_a_spend_column_is_refused(tmp_path):
    with pytest.raises(ValueError):
        costs.read_year(write(tmp_path, HEADER.replace("Staffing spend", "Staff") + MAX), MP)
