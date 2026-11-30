"""Offline tests for the UK Parliament petitions fetcher (petitions.py).

Run from the repository root:
    .venv/bin/python -m pytest _python/tests
"""
import importlib.util
import pathlib

import pytest
import requests

import config


def _load(name, relative):
    spec = importlib.util.spec_from_file_location(name, pathlib.Path(__file__).resolve().parents[1] / relative)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


petitions = _load("petitions", "petitions.py")

CODES = [code for code, _ in config.POSTCODE_CONSTITUENCIES]


def constituencies(local=(0, 0, 0), others=647, other_count=1):
    rows = [{"ons_code": code, "name": name, "signature_count": count}
            for (code, name), count in zip(config.POSTCODE_CONSTITUENCIES, local)]
    rows += [{"ons_code": f"E{i:08d}", "name": f"Elsewhere {i}", "signature_count": other_count}
             for i in range(others)]
    return rows


def attrs(**kw):
    base = {
        "action": "Do something", "state": "open", "signature_count": 1000,
        "closing_date": "2027-05-01", "opened_at": "2026-06-11T14:14:46.005Z",
        "government_response": None, "debate": None, "scheduled_debate_date": None,
        "creator_name": "A Person",
        "signatures_by_constituency": constituencies((10, 20, 30)),
    }
    base.update(kw)
    return base


def test_the_config_names_three_constituencies():
    assert [name for _, name in config.POSTCODE_CONSTITUENCIES] == ["Cheltenham", "Tewkesbury", "North Cotswolds"]


def test_status_prefers_a_debate_then_a_scheduled_debate_then_a_response_then_the_closing_date():
    held = attrs(debate={"debated_on": "2026-10-05"}, government_response={"responded_on": "2026-09-01"})
    assert petitions.status(held) == "Debated 2026-10-05"
    scheduled = attrs(scheduled_debate_date="2027-01-11", government_response={"responded_on": "2026-09-01"})
    assert petitions.status(scheduled) == "Debate scheduled 2027-01-11"
    assert petitions.status(attrs(government_response={"responded_on": "2026-09-01"})) == "Government responded"
    assert petitions.status(attrs()) == "Closes 2027-05-01"


def test_normalise_gives_each_area_its_count_and_never_keeps_the_creator():
    item = petitions.normalise(123, attrs(signatures_by_constituency=constituencies((1234, 20, 30))))
    assert [a["name"] for a in item["areas"]] == ["Cheltenham", "Tewkesbury", "North Cotswolds"]
    assert [a["signatures"] for a in item["areas"]] == [1234, 20, 30]
    assert item["areas"][0]["signatures_display"] == "1,234"
    assert item["local"] == 1284 and item["local_display"] == "1,284"
    assert item["opened"] == "2026-06-11"
    assert item["url"] == "https://petition.parliament.uk/petitions/123"
    assert "creator_name" not in item and "A Person" not in str(item)


def test_rank_is_cheltenhams_place_among_all_constituencies_by_signatures():
    item = petitions.normalise(1, attrs(signatures_by_constituency=constituencies((5, 0, 0), other_count=1)))
    assert item["rank"] == 1 and item["rank_of"] == 650
    item = petitions.normalise(1, attrs(signatures_by_constituency=constituencies((1, 0, 0), other_count=2)))
    assert item["rank"] == 648


def test_equal_counts_share_a_rank():
    item = petitions.normalise(1, attrs(signatures_by_constituency=constituencies((2, 0, 0), other_count=2)))
    assert item["rank"] == 1


def test_multiple_compares_the_local_share_with_three_constituencies_in_650():
    rows = constituencies((30, 30, 30), others=647, other_count=10)
    item = petitions.normalise(1, attrs(signatures_by_constituency=rows))
    total = 90 + 6470
    expected = (90 / total) / (3 / 650)
    assert item["multiple"] == pytest.approx(round(expected, 1))
    assert item["multiple_display"] == f"{round(expected, 1):.1f}×"


def test_constituencies_with_no_signatures_still_count_towards_650():
    rows = constituencies((30, 30, 30), others=97, other_count=10)
    item = petitions.normalise(1, attrs(signatures_by_constituency=rows))
    expected = (90 / (90 + 970)) / (3 / 650)
    assert item["rank_of"] == 650
    assert item["multiple"] == pytest.approx(round(expected, 1))


def test_a_petition_with_no_constituency_signatures_has_no_multiple():
    rows = constituencies((0, 0, 0), others=647, other_count=0)
    item = petitions.normalise(1, attrs(signatures_by_constituency=rows))
    assert item["multiple"] == 0


def test_over_represented_needs_the_local_floor_and_a_high_multiple_and_sorts_by_multiple():
    def item(i, local, multiple):
        return {"id": i, "local": local, "multiple": multiple}
    found = petitions.over_represented(
        [item(1, 49, 9.0), item(2, 60, 1.9), item(3, 60, 3.0), item(4, 500, 5.0)],
        min_local=50, min_multiple=2.0, limit=10)
    assert [i["id"] for i in found] == [4, 3]
    assert [i["id"] for i in petitions.over_represented(
        [item(3, 60, 3.0), item(4, 500, 5.0)], min_local=50, min_multiple=2.0, limit=1)] == [4]


def test_top_local_sorts_by_local_signatures():
    items = [{"id": 1, "local": 5}, {"id": 2, "local": 50}, {"id": 3, "local": 20}]
    assert [i["id"] for i in petitions.top_local(items, 2)] == [2, 3]


def page(ids, nxt):
    return {"links": {"next": nxt}, "data": [
        {"id": i, "attributes": {"signature_count": count}} for i, count in ids]}


class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload, self.status_code = payload, status

    def json(self):
        return self.payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(response=self)


def fake_get(routes, calls):
    def get(url, **kwargs):
        calls.append(url)
        response = routes[url]
        response.raise_for_status()
        return response
    return get


def test_fetch_all_follows_the_next_links_and_only_asks_for_detail_over_the_threshold(monkeypatch):
    base = petitions.LIST_URL
    routes = {
        base.format(page=1): FakeResponse(page([(1, 600), (2, 499)], "next")),
        base.format(page=2): FakeResponse(page([(3, 500)], None)),
        petitions.DETAIL_URL.format(id=1): FakeResponse({"data": {"attributes": attrs()}}),
        petitions.DETAIL_URL.format(id=3): FakeResponse({"data": {"attributes": attrs()}}),
    }
    calls = []
    monkeypatch.setattr(petitions.helper, "get", fake_get(routes, calls))
    monkeypatch.setattr(petitions.time, "sleep", lambda s: None)
    open_count, details = petitions.fetch_all()
    assert open_count == 3
    assert [pid for pid, _ in details] == [1, 3]
    assert petitions.DETAIL_URL.format(id=2) not in calls


def test_fetch_all_skips_a_petition_that_has_gone_but_not_other_errors(monkeypatch):
    base = petitions.LIST_URL
    routes = {
        base.format(page=1): FakeResponse(page([(1, 600), (2, 700)], None)),
        petitions.DETAIL_URL.format(id=1): FakeResponse({}, status=404),
        petitions.DETAIL_URL.format(id=2): FakeResponse({"data": {"attributes": attrs()}}),
    }
    monkeypatch.setattr(petitions.helper, "get", fake_get(routes, []))
    monkeypatch.setattr(petitions.time, "sleep", lambda s: None)
    _, details = petitions.fetch_all()
    assert [pid for pid, _ in details] == [2]
    routes[petitions.DETAIL_URL.format(id=2)] = FakeResponse({}, status=500)
    with pytest.raises(requests.HTTPError):
        petitions.fetch_all()


def test_fetch_all_asks_for_details_in_parallel_without_waiting_between_them(monkeypatch):
    import threading
    base = petitions.LIST_URL
    barrier = threading.Barrier(2, timeout=2)
    routes = {
        base.format(page=1): FakeResponse(page([(1, 600), (2, 700)], None)),
        petitions.DETAIL_URL.format(id=1): FakeResponse({"data": {"attributes": attrs()}}),
        petitions.DETAIL_URL.format(id=2): FakeResponse({"data": {"attributes": attrs()}}),
    }
    plain = fake_get(routes, [])

    def get(url, **kwargs):
        if "/petitions/" in url and "page=" not in url:
            barrier.wait()
        return plain(url, **kwargs)

    sleeps = []
    monkeypatch.setattr(petitions.helper, "get", get)
    monkeypatch.setattr(petitions.time, "sleep", sleeps.append)
    _, details = petitions.fetch_all()
    assert [pid for pid, _ in details] == [1, 2]
    assert sleeps == []


def test_build_output_has_the_standard_fields_and_the_page_figures():
    details = [(1, attrs(signatures_by_constituency=constituencies((500, 100, 100), others=647, other_count=10))),
               (2, attrs(signatures_by_constituency=constituencies((1, 1, 1), others=647, other_count=10)))]
    out = petitions.build_output(2177, details)
    assert out["source"] == "UK Parliament petitions"
    assert out["licence"] == "Open Government Licence v3.0"
    assert out["open_petitions"] == 2177 and out["open_petitions_display"] == "2,177"
    assert out["petitions_checked"] == 2
    assert out["min_signatures"] == 500
    assert out["min_local"] == petitions.MIN_LOCAL
    assert out["constituency_names"] == "Cheltenham, Tewkesbury and North Cotswolds"
    assert [c["name"] for c in out["constituencies"]] == ["Cheltenham", "Tewkesbury", "North Cotswolds"]
    assert out["top_local"][0]["id"] == 1
    assert [i["id"] for i in out["over_represented"]] == [1]
    assert "creator_name" not in str(out)
