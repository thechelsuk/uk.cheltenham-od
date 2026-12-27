#!/usr/bin/env python3
"""Counts the direct trains from Cheltenham Spa to each destination in
_data/direct-train-routes.yml, from the departures rail-times.py has just
written. Writes _data/direct-trains.json.

  _python/run.sh _python/pi/direct-trains.py
"""
import json
import math
import os
import sys
from datetime import date, datetime, timedelta, timezone
from statistics import median
from zoneinfo import ZoneInfo

import yaml

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")))

import helper  # noqa: E402

BOARD = helper.repo_root() / "_data" / "rail-times.json"
ROUTES = helper.repo_root() / "_data" / "direct-train-routes.yml"
OUT = helper.repo_root() / "_data" / "direct-trains.json"
WINDOW_DAYS = 28


def today():
    return datetime.now(ZoneInfo("Europe/London")).date().isoformat()


def load_routes():
    return yaml.safe_load(ROUTES.read_text())


def record(pending, departures, stops):
    pending = {day: dict(trains) for day, trains in pending.items()}
    for service in departures:
        if service.get("mode") != "train":
            continue
        day, time = service["scheduled"].split("T")
        trains = pending.setdefault(day, {})
        trains[f"{time} {service['destination']}"] = {
            "cancelled": service.get("status") == "Cancelled",
            "stops": [s for s in stops if s in (service.get("calling_at") or [])],
        }
    return pending


def count_day(day, trains):
    running = [t for t in trains.values() if not t["cancelled"]]
    stops = {}
    for train in running:
        for stop in train["stops"]:
            stops[stop] = stops.get(stop, 0) + 1
    return {"date": day, "trains": len(running), "stops": dict(sorted(stops.items()))}


def close_days(days, pending, current_day):
    by_date = {d["date"]: d for d in days}
    for day, trains in pending.items():
        if day < current_day and day not in by_date:
            by_date[day] = count_day(day, trains)
    cutoff = (date.fromisoformat(current_day) - timedelta(days=WINDOW_DAYS)).isoformat()
    kept = [by_date[day] for day in sorted(by_date) if day >= cutoff]
    return kept, {day: trains for day, trains in pending.items() if day >= current_day}


def usual_day(days, stops):
    if not days:
        return {}
    usual = {}
    for stop in stops:
        trains = math.floor(median(d["stops"].get(stop, 0) for d in days) + 0.5)
        usual[stop] = {"trains": trains, "display": str(trains) if trains else "Under 1"}
    return usual


def payload(board, days, pending, stops):
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": board["source"],
        "source_url": board["source_url"],
        "licence": board["licence"],
        "refresh": "every 5 minutes",
        "window_days": WINDOW_DAYS,
        "from": days[0]["date"] if days else None,
        "to": days[-1]["date"] if days else None,
        "usual_day": usual_day(days, stops),
        "days": days,
        "pending": pending,
    }


def main():
    board = json.loads(BOARD.read_text())
    stops = [d["name"] for d in load_routes()["destinations"]]
    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    pending = record(old.get("pending", {}), board.get("departures", []), stops)
    days, pending = close_days(old.get("days", []), pending, today())
    if helper.write_json(OUT, payload(board, days, pending, stops)):
        print(f"Wrote {len(days)} days of direct trains to {OUT}")
    else:
        print("No new trains; leaving _data/direct-trains.json alone")


if __name__ == "__main__":
    main()
