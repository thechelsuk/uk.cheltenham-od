"""Tests for _python/local/process-mobile-coverage.py."""
import importlib.util
import pathlib

SPEC = importlib.util.spec_from_file_location(
    "process_mobile_coverage",
    pathlib.Path(__file__).resolve().parents[1] / "local" / "process-mobile-coverage.py",
)
assert SPEC is not None and SPEC.loader is not None
pmc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pmc)


def _row(services):
    row = {"parl_const_name": "Cheltenham", "prem_count": "100"}
    for key in services:
        for kind in ("prem_out", "prem_in", "geo_out"):
            row[f"{key}_{kind}_0"] = "2"
            row[f"{key}_{kind}_4"] = "90"
    return row


def test_service_missing_from_release_is_left_out():
    # Connected Nations 2026 dropped 3G (all 3G networks switched off).
    row = _row(["2G", "4G", "Voice"])
    keys = [s["key"] for s in pmc.build_services(row)]
    assert "3G" not in keys
    assert keys[:3] == ["2G", "4G", "Voice"]


def test_service_present_is_reported_from_zero_operator_share():
    row = _row(["4G"])
    (service,) = pmc.build_services(row)
    assert service["outdoor_at_least_one"] == 98.0
    assert service["outdoor_none"] == 2.0
    assert service["outdoor_all_operators"] == 90.0
    assert service["indoor_at_least_one"] == 98.0
