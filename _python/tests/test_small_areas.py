"""Offline tests for small-areas.py: LSOA boundaries come from the ONS
full-extent layer, simplified by ArcGIS to about 20 metres so the map
stays light.

Run from the repository root:
    .venv/bin/python -m pytest _python/tests
"""
import importlib.util
import pathlib

SPEC = importlib.util.spec_from_file_location(
    "small_areas", pathlib.Path(__file__).resolve().parents[1] / "small-areas.py")
assert SPEC is not None and SPEC.loader is not None
sa = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sa)


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload


def test_boundaries_use_a_public_ons_layer():
    # The generalised (BGC) V5 layer now answers "Token Required".
    assert "BGC_V5" not in sa.BOUNDARIES_URL
    assert sa.BOUNDARIES_URL.startswith(sa.ARCGIS + "/LSOA_2021_EW_BFE_V10_RUC/FeatureServer/")


def test_fetch_boundaries_asks_for_simplified_geometry_and_flips_to_lat_lon(monkeypatch):
    calls = []

    def fake_get(url, timeout=None, params=None):
        calls.append((url, params))
        return FakeResponse({"features": [{
            "attributes": {"LSOA21CD": "E01000001"},
            "geometry": {"rings": [[[-2.0712345, 51.8998765], [-2.07, 51.9], [-2.0712345, 51.8998765]]]},
        }]})

    monkeypatch.setattr(sa.helper, "get", fake_get)
    boundaries = sa.fetch_boundaries({"E01000001": None})

    url, params = calls[0]
    assert url == sa.BOUNDARIES_URL
    assert params["outSR"] == 4326
    assert params["maxAllowableOffset"] == sa.SIMPLIFY_DEGREES
    assert params["where"] == "LSOA21CD IN ('E01000001')"
    assert boundaries == {"E01000001": [[[51.89988, -2.07123], [51.9, -2.07], [51.89988, -2.07123]]]}
