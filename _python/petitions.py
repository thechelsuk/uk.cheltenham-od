#!/usr/bin/env python3
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import requests

import config
import helper

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "_data", "petitions.json")

SOURCE_URL = "https://petition.parliament.uk/"
LIST_URL = "https://petition.parliament.uk/petitions.json?state=open&page={page}"
DETAIL_URL = "https://petition.parliament.uk/petitions/{id}.json"
PETITION_URL = "https://petition.parliament.uk/petitions/{id}"

MIN_SIGNATURES = 500
MIN_LOCAL = 50
MIN_MULTIPLE = 1.5
TOP_LOCAL = 25
OVER_REPRESENTED = 25
THROTTLE_SECONDS = 0.5
WORKERS = 4


def display(n):
    return f"{n:,}"


def join_names(names):
    return ", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else "".join(names)


def status(attrs):
    debate = attrs.get("debate")
    if debate and debate.get("debated_on"):
        return f"Debated {debate['debated_on'][:10]}"
    if attrs.get("scheduled_debate_date"):
        return f"Debate scheduled {attrs['scheduled_debate_date'][:10]}"
    if attrs.get("government_response"):
        return "Government responded"
    return f"Closes {(attrs.get('closing_date') or '')[:10]}".strip()


def normalise(petition_id, attrs):
    rows = attrs["signatures_by_constituency"]
    by_code = {row["ons_code"]: row["signature_count"] for row in rows}
    areas = []
    for code, name in config.POSTCODE_CONSTITUENCIES:
        count = by_code.get(code, 0)
        areas.append({"name": name, "signatures": count, "signatures_display": display(count)})
    local = sum(area["signatures"] for area in areas)

    in_constituencies = sum(by_code.values())
    expected_share = len(config.POSTCODE_CONSTITUENCIES) / config.UK_CONSTITUENCIES
    multiple = round(local / in_constituencies / expected_share, 1) if in_constituencies else 0

    first_code = config.POSTCODE_CONSTITUENCIES[0][0]
    first_count = by_code.get(first_code, 0)
    rank = 1 + sum(1 for count in by_code.values() if count > first_count)

    total = attrs["signature_count"]
    return {
        "id": petition_id,
        "action": attrs["action"],
        "url": PETITION_URL.format(id=petition_id),
        "opened": (attrs.get("opened_at") or "")[:10],
        "status": status(attrs),
        "total": total,
        "total_display": display(total),
        "local": local,
        "local_display": display(local),
        "areas": areas,
        "multiple": multiple,
        "multiple_display": f"{multiple:.1f}×",
        "rank": rank,
        "rank_of": config.UK_CONSTITUENCIES,
    }


def top_local(items, limit):
    return sorted(items, key=lambda i: i["local"], reverse=True)[:limit]


def over_represented(items, min_local, min_multiple, limit):
    eligible = [i for i in items if i["local"] >= min_local and i["multiple"] >= min_multiple]
    return sorted(eligible, key=lambda i: i["multiple"], reverse=True)[:limit]


def fetch_detail(petition_id):
    try:
        payload = helper.get(DETAIL_URL.format(id=petition_id)).json()
    except requests.HTTPError as error:
        if error.response is not None and error.response.status_code in (404, 410):
            return None
        raise
    return payload["data"]["attributes"]


def fetch_all():
    listed, page_number = [], 1
    while True:
        payload = helper.get(LIST_URL.format(page=page_number)).json()
        listed.extend((p["id"], p["attributes"]["signature_count"]) for p in payload["data"])
        if not payload["links"].get("next"):
            break
        page_number += 1
        time.sleep(THROTTLE_SECONDS)

    wanted = [petition_id for petition_id, count in listed if count >= MIN_SIGNATURES]
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        fetched = list(pool.map(fetch_detail, wanted))
    details = [(petition_id, found) for petition_id, found in zip(wanted, fetched) if found is not None]
    return len(listed), details


def build_output(open_count, details):
    items = [normalise(petition_id, attrs) for petition_id, attrs in details]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": "UK Parliament petitions",
        "source_url": SOURCE_URL,
        "licence": "Open Government Licence v3.0",
        "open_petitions": open_count,
        "open_petitions_display": display(open_count),
        "petitions_checked": len(items),
        "petitions_checked_display": display(len(items)),
        "min_signatures": MIN_SIGNATURES,
        "min_signatures_display": display(MIN_SIGNATURES),
        "min_local": MIN_LOCAL,
        "min_multiple": MIN_MULTIPLE,
        "constituency_names": join_names([name for _, name in config.POSTCODE_CONSTITUENCIES]),
        "constituencies": [{"ons_code": code, "name": name} for code, name in config.POSTCODE_CONSTITUENCIES],
        "top_local": top_local(items, TOP_LOCAL),
        "over_represented": over_represented(items, MIN_LOCAL, MIN_MULTIPLE, OVER_REPRESENTED),
    }


def main():
    open_count, details = fetch_all()
    output = build_output(open_count, details)
    helper.write_json(OUT, output)
    print(f"Wrote {len(output['top_local'])} top and {len(output['over_represented'])} "
          f"over-represented petitions, from {output['petitions_checked']} checked of {open_count} open, to {OUT}")


if __name__ == "__main__":
    main()
