import json
import math
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA = json.loads((ROOT / "_data" / "blast-radius.json").read_text())
FEET_TO_KM = 0.3048 / 1000
KM_TO_MILES = 1 / 1.609344


def item_id(item):
    return item.get("id") or item.get("name")


def radius(weapon, ring_id):
    return next(r for r in weapon["radii"] if r["ring"] == ring_id)


def haversine_km(lat1, lon1, lat2, lon2):
    rad = math.pi / 180
    d_lat = (lat2 - lat1) * rad
    d_lon = (lon2 - lon1) * rad
    a = math.sin(d_lat / 2) ** 2 + math.cos(lat1 * rad) * math.cos(lat2 * rad) * math.sin(d_lon / 2) ** 2
    return 6371.0088 * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


@pytest.mark.parametrize("weapon", DATA["weapons"], ids=item_id)
@pytest.mark.parametrize("ring", DATA["rings"], ids=item_id)
def test_radius_follows_cube_root_scaling(weapon, ring):
    reference = ring["reference_ft_1kt"][weapon["burst"]]
    expected = reference * FEET_TO_KM * weapon["yield_kt"] ** (1 / 3)
    stored = radius(weapon, ring["id"])
    assert stored["radius_km_unrounded"] == pytest.approx(expected, abs=0.001)
    assert stored["radius_km"] == round(expected, 1)
    assert stored["radius_miles"] == pytest.approx(expected * KM_TO_MILES, abs=0.05)


@pytest.mark.parametrize("weapon", DATA["weapons"], ids=item_id)
def test_cross_check_agrees_closely(weapon):
    for row in weapon["cross_check"]:
        if weapon["burst"] == "air" and row["ring"] == "light":
            continue
        stored = radius(weapon, row["ring"])["radius_km"]
        assert abs(stored - row["distance_km"]) <= max(0.3, stored * 0.06)


def test_air_burst_light_ring_cross_check_is_lower():
    for weapon in [w for w in DATA["weapons"] if w["burst"] == "air"]:
        row = next(r for r in weapon["cross_check"] if r["ring"] == "light")
        assert row["distance_km"] < radius(weapon, "light")["radius_km"]


def test_every_weapon_has_every_ring_and_cross_check():
    ring_ids = {r["id"] for r in DATA["rings"]}
    for weapon in DATA["weapons"]:
        assert {r["ring"] for r in weapon["radii"]} == ring_ids
        assert {r["ring"] for r in weapon["cross_check"]} == ring_ids


def test_one_default_weapon():
    assert sum(1 for w in DATA["weapons"] if w.get("default")) == 1


def test_heavier_blast_reaches_less_far():
    for weapon in DATA["weapons"]:
        assert radius(weapon, "heavy")["radius_km"] < radius(weapon, "light")["radius_km"]


def test_ground_burst_reaches_less_far_than_air_burst():
    for ground in [w for w in DATA["weapons"] if w["burst"] == "ground"]:
        airs = [w for w in DATA["weapons"] if w["burst"] == "air" and w["yield_kt"] == ground["yield_kt"]]
        for air in airs:
            for ring in DATA["rings"]:
                assert radius(ground, ring["id"])["radius_km"] < radius(air, ring["id"])["radius_km"]


def test_ground_bursts_carry_crater_and_fallout_effect():
    for weapon in DATA["weapons"]:
        assert bool(weapon["extra_effects"]) == (weapon["burst"] == "ground")


def test_every_claim_has_two_sources():
    claims = [e for ring in DATA["rings"] for e in ring["effects"]] + DATA["fallout"]["points"]
    claims += [e for w in DATA["weapons"] for e in w["extra_effects"]]
    claims += [{"sources": w["yield_sources"]} for w in DATA["weapons"]]
    known = {s["id"] for s in DATA["sources"]}
    for claim in claims:
        assert len({s["source"] for s in claim["sources"]}) >= 2
        assert {s["source"] for s in claim["sources"]} <= known


@pytest.mark.parametrize("place", DATA["places"], ids=item_id)
def test_place_distance_is_unrounded_haversine(place):
    centre = DATA["centre"]
    expected = haversine_km(centre["lat"], centre["lon"], place["lat"], place["lon"])
    assert place["distance_km"] == pytest.approx(expected, abs=0.001)
    assert place["distance_km_display"] == f"{expected:.1f}"
    assert place["distance_miles_display"] == f"{expected * KM_TO_MILES:.1f}"


def test_borderline_place_falls_outside_on_unrounded_figures():
    places = {p["name"]: p for p in DATA["places"]}
    kt15_air = next(w for w in DATA["weapons"] if w["id"] == "kt15-air")
    ring = radius(kt15_air, "light")
    assert places["Charlton Kings"]["distance_km_display"] == f"{ring['radius_km']:.1f}"
    assert places["Charlton Kings"]["distance_km"] > ring["radius_km_unrounded"]


def test_centre_is_in_cheltenham():
    centre = DATA["centre"]
    assert 51.88 < centre["lat"] < 51.92
    assert -2.15 < centre["lon"] < -2.10
