#!/usr/bin/env python3
"""Spot months of Cheltenham crime data that police.uk has since filled in.

From February 2026 Gloucestershire Constabulary's new records system sent
police.uk only a handful of crimes a month, so those months were saved
nearly empty. The force backfilled crime in December 2026 but not
anti-social behaviour (ASB), so the two are checked separately: a saved
month is short when either its crime (everything but ASB) or its ASB is far
below the usual count. For each short month the check asks police.uk again
for one neighbourhood (the town centre, the busiest) and lists the month if
any type that was short is back to normal there, so the workflow can
re-fetch it in full with `crime.py --date YYYY-MM --overwrite`. A month
still short of the other type stays short and is checked again next run.

It reads the saved month files, makes no API calls when no saved month is
short, and one per short month otherwise.

Run from the repository root:
    .venv/bin/python _python/crime-backfill-check.py

In GitHub Actions the months found are written to $GITHUB_OUTPUT as
`months`, space separated.
"""
import json
import os
import statistics

import crime

INDEX = crime.OUTPUT_DIR / "index.json"
CHECK_NEIGHBOURHOOD = "Cheltenham Town Centre"
ASB = "anti-social-behaviour"
TYPES = ("crime", "asb")
LABELS = {"crime": "crime", "asb": "ASB"}
# A saved count under a quarter of the usual one was published short.
SHORT_SHARE = 0.25
# The town centre back to at least half its usual count means police.uk
# now has that type properly for the month.
BACKFILLED_SHARE = 0.5


def split(crimes):
    asb = sum(1 for record in crimes if record.get("category") == ASB)
    return {"crime": len(crimes) - asb, "asb": asb}


def saved_crimes(file):
    return json.loads((crime.OUTPUT_DIR / file).read_text())["crimes"]


def month_counts(index, name=None):
    """Crime and ASB per month, for every neighbourhood or just `name`."""
    counts = {}
    for month in index["months"]:
        total = {kind: 0 for kind in TYPES}
        for neighbourhood in month["neighbourhoods"]:
            if name is None or neighbourhood["name"] == name:
                for kind, count in split(saved_crimes(neighbourhood["file"])).items():
                    total[kind] += count
        counts[month["month"]] = total
    return counts


def short_months(counts):
    usual = statistics.median(counts.values())
    return sorted(month for month, count in counts.items() if count < usual * SHORT_SHARE)


def neighbourhood_files(index, name):
    return {
        month["month"]: neighbourhood["file"]
        for month in index["months"]
        for neighbourhood in month["neighbourhoods"]
        if neighbourhood["name"] == name
    }


def backfilled_months(index):
    counts = month_counts(index)
    short = {kind: short_months({m: c[kind] for m, c in counts.items()}) for kind in TYPES}
    months = sorted(set(short["crime"]) | set(short["asb"]))
    if not months:
        print("No saved month is short of crime or ASB; nothing to check.")
        return []

    centre = month_counts(index, CHECK_NEIGHBOURHOOD)
    usual_centre = {kind: statistics.median(c[kind] for c in centre.values()) for kind in TYPES}
    files = neighbourhood_files(index, CHECK_NEIGHBOURHOOD)
    found = []
    for month in months:
        saved = json.loads((crime.OUTPUT_DIR / files[month]).read_text())
        now = split(crime.fetch_neighbourhood_data(saved["neighbourhood"], saved["boundary"], month)["crimes"])
        back = False
        for kind in TYPES:
            if month in short[kind]:
                print(f"{month}: saved {counts[month][kind]} {LABELS[kind]} in total; {CHECK_NEIGHBOURHOOD} "
                      f"now {now[kind]} on police.uk (usually about {usual_centre[kind]:.0f})")
                back = back or now[kind] >= usual_centre[kind] * BACKFILLED_SHARE
        if back:
            found.append(month)
    return found


def main():
    index = json.loads(INDEX.read_text())
    found = backfilled_months(index)
    if found:
        print(f"Backfilled on police.uk, re-fetch: {' '.join(found)}")
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as f:
            f.write(f"months={' '.join(found)}\n")


if __name__ == "__main__":
    main()
