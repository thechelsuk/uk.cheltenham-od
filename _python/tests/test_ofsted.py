"""Offline tests for ofsted.py's reading of Ofsted's monthly management
information (MI) rows.

Run from the repository root:
    .venv/bin/python -m pytest _python/tests
"""
import importlib.util
import pathlib

import pytest

SPEC = importlib.util.spec_from_file_location(
    "ofsted", pathlib.Path(__file__).resolve().parents[1] / "ofsted.py")
assert SPEC is not None and SPEC.loader is not None
ofsted = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ofsted)


# Ofsted dropped "the" from this column in the October 2026 file.
@pytest.mark.parametrize("urn_column", [
    "URN at time of the ungraded inspection",
    "URN at time of ungraded inspection",
])
def test_ungraded_urn_is_read_under_either_column_name(urn_column):
    row = {
        "Ungraded inspection overall outcome": "School remains Good",
        "Date of latest ungraded inspection": "15/05/2024",
        urn_column: "137271",
    }
    _, _, ungraded = ofsted.mi_summary(row)
    assert ungraded == {"date": "2024-05-15", "outcome": "Remains Good", "urn": "137271"}


def test_mi_value_takes_the_first_column_present():
    row = {"New name": "  42 "}
    assert ofsted.mi_value(row, "Old name", "New name") == "42"
    assert ofsted.mi_value(row, "Old name") is None
    assert ofsted.mi_value({"Old name": "NULL", "New name": "7"}, "Old name", "New name") == "7"


def full_header(ungraded_urn="URN at time of ungraded inspection"):
    header = [names[0] for names in ofsted.MI_COLUMNS if names != ofsted.UNGRADED_URN_COLUMNS]
    return header + [ungraded_urn]


@pytest.mark.parametrize("urn_column", ofsted.UNGRADED_URN_COLUMNS)
def test_check_mi_columns_accepts_either_ungraded_urn_name(urn_column):
    ofsted.check_mi_columns(full_header(urn_column))


def test_check_mi_columns_fails_on_a_renamed_column():
    header = full_header("URN when ungraded")
    with pytest.raises(ValueError, match="URN at time of ungraded inspection"):
        ofsted.check_mi_columns(header)


def test_check_mi_columns_fails_on_a_dropped_column():
    header = [h for h in full_header() if h != "Latest OEIF overall effectiveness"]
    with pytest.raises(ValueError, match="Latest OEIF overall effectiveness"):
        ofsted.check_mi_columns(header)
