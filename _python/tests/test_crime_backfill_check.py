"""Offline tests for the crime backfill check (crime-backfill-check.py),
with police.uk replaced by a stub.

Run from the repository root:
    .venv/bin/python -m pytest _python/tests
"""
import importlib.util
import json
import pathlib

SPEC = importlib.util.spec_from_file_location(
    "crime_backfill_check", pathlib.Path(__file__).resolve().parents[1] / "crime-backfill-check.py"
)
assert SPEC is not None and SPEC.loader is not None
check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check)

ASB = "anti-social-behaviour"


def crimes(other, asb):
    return [{"category": "burglary"}] * other + [{"category": ASB}] * asb


def saved(tmp_path, months):
    """Saved month files and their index.json. `months` maps a month to
    (other crimes, ASB) for each of the town centre and Hesters Way."""
    index = {"months": []}
    for month, ((centre_other, centre_asb), (other, asb)) in months.items():
        (tmp_path / month).mkdir()
        neighbourhoods = []
        for code, name, counts in (("AB2", "Cheltenham Town Centre", (centre_other, centre_asb)),
                                   ("AA1", "Hesters Way", (other, asb))):
            records = crimes(*counts)
            (tmp_path / month / f"{code}.json").write_text(json.dumps(
                {"neighbourhood": {"id": code}, "boundary": [], "crimes": records}))
            neighbourhoods.append({"id": code, "name": name, "crime_count": len(records),
                                   "file": f"{month}/{code}.json"})
        index["months"].append({"month": month, "neighbourhoods": neighbourhoods})
    return index


NORMAL = ((400, 100), (400, 100))


def test_short_months_are_those_far_below_the_usual_count():
    counts = {"2026-01": 1000, "2025-12": 980, "2025-11": 1020, "2026-02": 6, "2026-03": 300}
    assert check.short_months(counts) == ["2026-02"]


def test_counts_crime_and_asb_separately(monkeypatch, tmp_path):
    monkeypatch.setattr(check.crime, "OUTPUT_DIR", tmp_path)
    index = saved(tmp_path, {"2026-01": ((40, 10), (30, 5))})
    assert check.month_counts(index) == {"2026-01": {"crime": 70, "asb": 15}}


def test_no_api_calls_when_nothing_is_short(monkeypatch, tmp_path):
    monkeypatch.setattr(check.crime, "OUTPUT_DIR", tmp_path)

    def fail(*args):
        raise AssertionError("police.uk should not be called")
    monkeypatch.setattr(check.crime, "fetch_neighbourhood_data", fail)
    index = saved(tmp_path, {"2025-11": NORMAL, "2025-12": NORMAL, "2026-01": NORMAL})
    assert check.backfilled_months(index) == []


def test_lists_only_months_police_uk_has_filled_in(monkeypatch, tmp_path):
    monkeypatch.setattr(check.crime, "OUTPUT_DIR", tmp_path)
    index = saved(tmp_path, {"2025-11": NORMAL, "2025-12": NORMAL, "2026-01": NORMAL,
                             "2026-02": ((3, 0), (3, 0)), "2026-03": ((2, 0), (2, 0))})
    upstream = {"2026-02": crimes(380, 90), "2026-03": crimes(2, 0)}
    monkeypatch.setattr(check.crime, "fetch_neighbourhood_data",
                        lambda neighbourhood, boundary, month: {"crimes": upstream[month]})
    assert check.backfilled_months(index) == ["2026-02"]


def test_a_month_short_only_of_asb_is_checked(monkeypatch, tmp_path):
    """Crime back to normal but ASB still missing, as after the first
    backfill: the month is short, and is re-fetched once ASB returns."""
    monkeypatch.setattr(check.crime, "OUTPUT_DIR", tmp_path)
    index = saved(tmp_path, {"2025-11": NORMAL, "2025-12": NORMAL, "2026-01": NORMAL,
                             "2026-02": ((380, 2), (380, 1)), "2026-03": ((380, 2), (380, 1))})
    upstream = {"2026-02": crimes(380, 95), "2026-03": crimes(380, 3)}
    monkeypatch.setattr(check.crime, "fetch_neighbourhood_data",
                        lambda neighbourhood, boundary, month: {"crimes": upstream[month]})
    assert check.backfilled_months(index) == ["2026-02"]


def test_refetches_when_any_short_type_is_back(monkeypatch, tmp_path):
    """Both types saved short; police.uk has crime again but not ASB. The
    month is re-fetched for the crime, and stays short of ASB, so later
    runs keep checking it."""
    monkeypatch.setattr(check.crime, "OUTPUT_DIR", tmp_path)
    index = saved(tmp_path, {"2025-11": NORMAL, "2025-12": NORMAL, "2026-01": NORMAL,
                             "2026-02": ((3, 0), (3, 0))})
    monkeypatch.setattr(check.crime, "fetch_neighbourhood_data",
                        lambda neighbourhood, boundary, month: {"crimes": crimes(380, 2)})
    assert check.backfilled_months(index) == ["2026-02"]
