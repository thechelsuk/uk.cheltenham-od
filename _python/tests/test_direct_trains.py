"""Offline tests for the direct trains tally (pi/direct-trains.py).

Run from the repository root:
    .venv/bin/python -m pytest _python/tests
"""
import importlib.util
import json
import pathlib

SPEC = importlib.util.spec_from_file_location(
    "direct_trains", pathlib.Path(__file__).resolve().parents[1] / "pi" / "direct-trains.py")
assert SPEC is not None and SPEC.loader is not None
dt = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(dt)

STOPS = ["Leeds", "Wakefield Westgate", "Weston-super-Mare"]


def train(time="2026-12-10T09:00", destination="Leeds", calling_at=("Derby", "Wakefield Westgate", "Leeds"), **extra):
    return {"scheduled": time, "destination": destination, "status": "On time", "mode": "train",
            "calling_at": list(calling_at), **extra}


def test_a_train_seen_on_several_runs_counts_once():
    pending = dt.record({}, [train()], STOPS)
    pending = dt.record(pending, [train(status="Delayed")], STOPS)
    days, _ = dt.close_days([], pending, "2026-12-11")
    assert days == [{"date": "2026-12-10", "trains": 1, "stops": {"Leeds": 1, "Wakefield Westgate": 1}}]


def test_a_train_cancelled_after_it_was_first_seen_is_not_counted():
    pending = dt.record({}, [train(), train("2026-12-10T10:00")], STOPS)
    pending = dt.record(pending, [train(status="Cancelled")], STOPS)
    days, _ = dt.close_days([], pending, "2026-12-11")
    assert days[0]["trains"] == 1


def test_a_replacement_bus_is_not_counted():
    assert dt.record({}, [train(mode="bus")], STOPS) == {}


def test_today_stays_open_and_a_train_after_midnight_belongs_to_the_next_day():
    pending = dt.record({}, [train("2026-12-10T23:50"), train("2026-12-11T00:10")], STOPS)
    days, still_open = dt.close_days([], pending, "2026-12-11")
    assert [d["date"] for d in days] == ["2026-12-10"]
    assert list(still_open) == ["2026-12-11"]


def test_a_late_sighting_of_a_closed_day_does_not_reopen_it():
    closed = [{"date": "2026-12-10", "trains": 150, "stops": {"Leeds": 14}}]
    days, still_open = dt.close_days(closed, dt.record({}, [train()], STOPS), "2026-12-11")
    assert days == closed and still_open == {}


def test_days_older_than_the_window_are_dropped():
    old = [{"date": "2026-11-01", "trains": 1, "stops": {}}, {"date": "2026-12-01", "trains": 1, "stops": {}}]
    days, _ = dt.close_days(old, {}, "2026-12-11")
    assert [d["date"] for d in days] == ["2026-12-01"]


def test_the_usual_day_is_the_median_so_a_closure_does_not_skew_it():
    days = [{"date": f"2026-12-{n:02}", "trains": 9, "stops": {"Leeds": c}} for n, c in enumerate([14, 14, 13, 0], 1)]
    usual = dt.usual_day(days, ["Leeds"])
    assert usual["Leeds"] == {"trains": 14, "display": "14"}


def test_a_stop_without_a_train_most_days_shows_as_under_one():
    days = [{"date": "2026-12-01", "trains": 9, "stops": {}}]
    assert dt.usual_day(days, ["Weston-super-Mare"])["Weston-super-Mare"] == {"trains": 0, "display": "Under 1"}


def test_no_days_yet_gives_no_figures():
    assert dt.usual_day([], ["Leeds"]) == {}


def test_main_adds_to_the_file_and_leaves_it_alone_when_nothing_is_new(tmp_path, monkeypatch):
    board, out = tmp_path / "rail-times.json", tmp_path / "direct-trains.json"
    board.write_text(json.dumps({"source": "RDG", "source_url": "https://raildata.org.uk/", "licence": "Open",
                                 "departures": [train()]}))
    monkeypatch.setattr(dt, "BOARD", board)
    monkeypatch.setattr(dt, "OUT", out)
    monkeypatch.setattr(dt, "today", lambda: "2026-12-11")
    dt.main()
    data = json.loads(out.read_text())
    assert data["usual_day"]["Leeds"]["display"] == "1"
    assert (data["from"], data["to"]) == ("2026-12-10", "2026-12-10")
    before = out.read_text()
    dt.main()
    assert out.read_text() == before


def test_every_destination_names_a_known_route():
    config = dt.load_routes()
    keys = {r["key"] for r in config["routes"]}
    assert all(set(d["routes"]) <= keys and d["via"] for d in config["destinations"])
    names = [d["name"] for d in config["destinations"]]
    assert len(names) == len(set(names))
