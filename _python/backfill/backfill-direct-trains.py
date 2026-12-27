#!/usr/bin/env python3
"""Fill _data/direct-trains.json for the last 28 days from the versions of
_data/rail-times.json in git history. Running it again is safe: it rebuilds
the file.

  python _python/backfill/backfill-direct-trains.py
"""
import importlib.util
import json
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import helper  # noqa: E402

SPEC = importlib.util.spec_from_file_location(
    "direct_trains", Path(__file__).resolve().parents[1] / "pi" / "direct-trains.py")
assert SPEC is not None and SPEC.loader is not None
dt = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(dt)

BOARD_PATH = "_data/rail-times.json"


def git(*args, stdin=None):
    return subprocess.run(["git", "-C", str(helper.repo_root()), *args], input=stdin, capture_output=True, check=True).stdout


def boards(since):
    commits = git("log", "--reverse", f"--since={since}", "--format=%H", "--", BOARD_PATH).decode().split()
    out = git("cat-file", "--batch", stdin="\n".join(f"{c}:{BOARD_PATH}" for c in commits).encode())
    position = 0
    while position < len(out):
        end = out.index(b"\n", position)
        size = int(out[position:end].split()[-1])
        yield json.loads(out[end + 1:end + 1 + size])
        position = end + 2 + size


def main():
    current_day = dt.today()
    first_day = (date.fromisoformat(current_day) - timedelta(days=dt.WINDOW_DAYS)).isoformat()
    since = (date.fromisoformat(first_day) - timedelta(days=1)).isoformat()
    stops = [d["name"] for d in dt.load_routes()["destinations"]]
    pending, board = {}, None
    for board in boards(since):
        pending = dt.record(pending, board.get("departures", []), stops)
    if board is None:
        sys.exit(f"No versions of {BOARD_PATH} since {since}")
    days, pending = dt.close_days([], pending, current_day)
    helper.write_json(dt.OUT, dt.payload(board, days, pending, stops))
    print(f"Wrote {len(days)} days of direct trains to {dt.OUT}")


if __name__ == "__main__":
    main()
