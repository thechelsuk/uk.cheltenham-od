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


def has_ring(weapon, ring_id):
    return any(r["ring"] == ring_id for r in weapon["radii"])


def haversine_km(lat1, lon1, lat2, lon2):
    rad = math.pi / 180
    d_lat = (lat2 - lat1) * rad
    d_lon = (lon2 - lon1) * rad
    a = math.sin(d_lat / 2) ** 2 + math.cos(lat1 * rad) * math.cos(lat2 * rad) * math.sin(d_lon / 2) ** 2
    return 6371.0088 * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


RINGS = {r["id"]: r for r in DATA["rings"]}
SCALED = [(w, r) for w in DATA["weapons"] for r in DATA["rings"] if r["scaling"] != "chart" and has_ring(w, r["id"])]


@pytest.mark.parametrize("weapon,ring", SCALED, ids=lambda x: item_id(x))
def test_radius_follows_scaling(weapon, ring):
    reference = ring["reference_ft_1kt"][weapon["burst"]]
    exponent = ring.get("exponent", 1 / 3)
    expected = reference * FEET_TO_KM * weapon["yield_kt"] ** exponent
    stored = radius(weapon, ring["id"])
    assert stored["radius_km_unrounded"] == pytest.approx(expected, abs=0.001)
    assert stored["radius_km"] == round(expected, 1)
    assert stored["radius_miles"] == pytest.approx(expected * KM_TO_MILES, abs=0.05)


def test_fireball_grows_faster_than_blast():
    assert RINGS["fireball"]["exponent"] == 0.4
    assert RINGS["fireball"]["reference_ft_1kt"] == {"air": 220, "ground": 290}


def test_burns_ring_is_ground_distance_from_slant_range():
    for weapon in DATA["weapons"]:
        if not has_ring(weapon, "burns"):
            continue
        r = radius(weapon, "burns")
        expected = math.sqrt(r["slant_km"] ** 2 - r["burst_height_km"] ** 2)
        assert r["radius_km_unrounded"] == pytest.approx(expected, abs=0.001)
        assert r["burst_height_km"] == pytest.approx(200 * weapon["yield_kt"] ** 0.4 * FEET_TO_KM, abs=0.001)
        assert r["radius_km"] == round(expected, 1)


def test_burns_only_where_two_sources_agree():
    assert [w["id"] for w in DATA["weapons"] if has_ring(w, "burns")] == ["kt15-air"]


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


def test_every_weapon_has_core_rings_and_a_cross_check_for_each():
    core = {"fireball", "severe", "heavy", "light"}
    known = {s["id"] for s in DATA["sources"]}
    for weapon in DATA["weapons"]:
        rings = {r["ring"] for r in weapon["radii"]}
        assert core <= rings <= set(RINGS)
        assert {r["ring"] for r in weapon["cross_check"]} == rings
        assert {r["source"] for r in weapon["cross_check"]} <= known


def test_rings_listed_from_inside_out_for_every_weapon():
    order = [r["id"] for r in DATA["rings"]]
    for weapon in DATA["weapons"]:
        present = [i for i in order if has_ring(weapon, i)]
        distances = [radius(weapon, i)["radius_km_unrounded"] for i in present]
        assert distances == sorted(distances)
        assert [r["ring"] for r in weapon["radii"]] == present


def test_ring_styles_use_existing_shades():
    for ring in DATA["rings"]:
        assert ring["shade"] in range(6)
        assert ring["line"] in {"solid", "dashed", "dotted"}
    assert len({(r["shade"], r["line"]) for r in DATA["rings"]}) == len(DATA["rings"])


def test_one_default_weapon():
    assert sum(1 for w in DATA["weapons"] if w.get("default")) == 1


def test_higher_pressure_reaches_less_far():
    blast = sorted([r for r in DATA["rings"] if r["psi"]], key=lambda r: -r["psi"])
    for weapon in DATA["weapons"]:
        distances = [radius(weapon, r["id"])["radius_km"] for r in blast]
        assert distances == sorted(distances)
        assert len(set(distances)) == len(distances)


def test_ground_burst_blast_reaches_less_far_than_air_burst():
    for ground in [w for w in DATA["weapons"] if w["burst"] == "ground"]:
        airs = [w for w in DATA["weapons"] if w["burst"] == "air" and w["yield_kt"] == ground["yield_kt"]]
        for air in airs:
            for ring in [r for r in DATA["rings"] if r["psi"]]:
                assert radius(ground, ring["id"])["radius_km"] < radius(air, ring["id"])["radius_km"]


def test_ground_bursts_carry_crater_and_fallout_effect():
    for weapon in DATA["weapons"]:
        assert bool(weapon["extra_effects"]) == (weapon["burst"] == "ground")


def test_every_claim_has_two_sources_or_one_official_source():
    claims = [e for ring in DATA["rings"] for e in ring["effects"]] + DATA["fallout"]["points"]
    claims += [e for w in DATA["weapons"] for e in w["extra_effects"]]
    claims += [{"sources": w["yield_sources"]} for w in DATA["weapons"]]
    claims += DATA["warheads"]["items"]
    known = {s["id"] for s in DATA["sources"]}
    official = {s["id"] for s in DATA["sources"] if s.get("official")}
    for claim in claims:
        used = {s["source"] for s in claim["sources"]}
        assert len(used) >= 2 or used & official
        assert used <= known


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


def test_warheads_cover_sizes_and_point_at_real_choices():
    items = DATA["warheads"]["items"]
    weapon_ids = {w["id"] for w in DATA["weapons"]}
    assert items
    for item in items:
        assert item["choice"] in weapon_ids
        assert "closest" not in item
        assert 1945 <= item["year"] <= 2026
        assert item["owner"]
    assert [i["yield_kt"] for i in items] == sorted(i["yield_kt"] for i in items)
    assert len({i["choice"] for i in items}) == len(items)


@pytest.mark.parametrize("item", DATA["warheads"]["items"], ids=item_id)
def test_warhead_yield_display_matches_kilotons(item):
    kt = item["yield_kt"]
    expected = f"{kt / 1000:g} Mt" if kt >= 1000 else f"{kt:g} kt"
    assert item["yield_display"] == expected


WEAPONS = {w["id"]: w for w in DATA["weapons"]}
CHOSEN = [(i, WEAPONS[i["choice"]]) for i in DATA["warheads"]["items"]]


@pytest.mark.parametrize("item,weapon", CHOSEN, ids=lambda x: item_id(x))
def test_each_table_row_has_its_own_choice(item, weapon):
    assert weapon["yield_kt"] == item["yield_kt"]
    assert item["name"].split(",")[0].split(" (")[0] in weapon["label"]


@pytest.mark.parametrize("item,weapon", CHOSEN, ids=lambda x: item_id(x))
def test_each_choice_burst_type_is_sourced(item, weapon):
    known = {s["id"] for s in DATA["sources"]}
    official = {s["id"] for s in DATA["sources"] if s.get("official")}
    used = {s["source"] for s in weapon["burst_sources"]}
    assert used <= known
    assert len(used) >= 2 or used & official
    assert all(s["locator"] for s in weapon["burst_sources"])


@pytest.mark.parametrize("weapon", DATA["weapons"], ids=item_id)
def test_label_names_the_burst_and_size(weapon):
    word = "air burst" if weapon["burst"] == "air" else ("ground burst", "surface burst")
    assert weapon["label"].endswith(word)
    kt = weapon["yield_kt"]
    unit = "megaton" if kt >= 1000 else "kiloton"
    number = kt / 1000 if kt >= 1000 else kt
    assert weapon["size"] == f"{number:g} {unit}" + ("" if number == 1 else "s")
    assert weapon["size"] in weapon["label"]


@pytest.mark.parametrize("weapon", DATA["weapons"], ids=item_id)
def test_radii_are_cube_root_scaled_from_1kt_references(weapon):
    for rid in ["severe", "heavy", "light"]:
        reference = RINGS[rid]["reference_ft_1kt"][weapon["burst"]] * FEET_TO_KM
        assert radius(weapon, rid)["radius_km_unrounded"] / weapon["yield_kt"] ** (1 / 3) == pytest.approx(reference, abs=0.002)
    fireball = RINGS["fireball"]["reference_ft_1kt"][weapon["burst"]] * FEET_TO_KM
    assert radius(weapon, "fireball")["radius_km_unrounded"] / weapon["yield_kt"] ** 0.4 == pytest.approx(fireball, abs=0.002)


def test_examples_and_choices_ordered_by_size():
    yields = [w["yield_kt"] for w in DATA["weapons"]]
    assert yields == sorted(yields)


def test_map_view_is_fixed_to_an_existing_choice_and_zoomed_in():
    view = DATA["map"]
    assert view["fit_weapon"] in WEAPONS
    assert view["zoom_in"] == 1


MAP_SCRIPT = (ROOT / "assets" / "scripts" / "blast-radius-map.js").read_text()


def test_map_script_does_not_write_html_into_the_page():
    assert "innerHTML =" not in MAP_SCRIPT.replace("return div.innerHTML", "")


def test_map_script_escapes_every_ring_field_it_prints():
    assert "escapeHtml(ring.psi)" in MAP_SCRIPT
