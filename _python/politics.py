#!/usr/bin/env python3
"""Fetch Cheltenham's MPs and general election results since 1974 and write
_data/politics.json. MPs and results since 2010 come from the UK Parliament
Members API (no key needed); earlier results come from the House of Commons
Library figures in _data/election-results.json.

The API holds a Cheltenham constituency record for each set of boundaries:
641 (1974-1983), 642 (1983-1997), 643 (1997-2010), 3406 (2010-2024) and 3976
(created by the 2024 boundary review). All are read for the list of MPs, but
only the last two have election results. If the boundaries are redrawn again,
add the new constituency ID to both lists in config.py.

MPs only change at elections and by-elections, so a monthly refresh is plenty.
"""
import json
import os
import re
import unicodedata
from datetime import datetime, timezone

import config
import helper

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "_data", "politics.json")
RESULTS = os.path.join(HERE, "..", "_data", "election-results.json")

API = "https://members-api.parliament.uk/api"

TITLES = r"^(?:(?:Rt Hon|Sir|Dame|Mr|Mrs|Ms|Miss|Dr) )+"
PROFILE_URL = "https://members.parliament.uk/member/{id}/contact"


def get(path):
    resp = helper.get(f"{API}/{path}", timeout=30)
    resp.raise_for_status()
    return resp.json()["value"]


def display(n):
    """7210 -> '7,210'. Layouts print *_display fields rather than formatting in Liquid."""
    return f"{n:,}" if n is not None else ""


def iso_date(text):
    """'2024-07-04T00:00:00' -> '2024-07-04' (None stays None)."""
    return text[:10] if text else None


def strip_html(text):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", text or "")).strip()


def mp_for(date, terms):
    """The MP whose term covers an election date (terms are ISO date strings)."""
    for term in terms:
        if term["from"] <= date and (term["to"] is None or date <= term["to"]):
            return term
    return None


def slugify(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower().replace("'", "")
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def commons_name(biography, fallback):
    commons = [m for m in biography.get("houseMemberships", []) if m["house"] == 1 and m.get("additionalInfo")]
    if not commons:
        return re.sub(TITLES, "", fallback)
    return re.sub(TITLES, "", max(commons, key=lambda m: m["startDate"])["additionalInfo"])


def fetch_terms():
    terms = []
    for constituency_id in config.MP_CONSTITUENCY_IDS:
        for rep in get(f"Location/Constituency/{constituency_id}/Representations"):
            member, span = rep["member"]["value"], rep["representation"]
            terms.append({
                "id": member["id"],
                "name": member["nameDisplayAs"],
                "party": member["latestParty"]["name"],
                "from": iso_date(span["membershipStartDate"]),
                "to": iso_date(span.get("membershipEndDate")),
            })
    return terms


def mp_history(terms, names):
    history = {}
    for term in terms:
        mp = history.setdefault(term["id"], {
            "id": term["id"],
            "slug": slugify(names[term["id"]]),
            "name": names[term["id"]],
            "party": term["party"],
            "from": term["from"],
            "to": term["to"],
        })
        mp["from"] = min(mp["from"], term["from"])
        mp["to"] = None if None in (mp["to"], term["to"]) else max(mp["to"], term["to"])
    return sorted(history.values(), key=lambda m: m["from"], reverse=True)


def fetch_history(terms):
    fallback = {t["id"]: t["name"] for t in terms}
    names = {i: commons_name(get(f"Members/{i}/Biography"), name) for i, name in fallback.items()}
    return mp_history(terms, names)


def majority_of(parties):
    ranked = sorted((p for p in parties if p["votes"]), key=lambda p: p["votes"], reverse=True)
    if len(ranked) < 2 or "oth" in (ranked[0]["id"], ranked[1]["id"]):
        return None
    return ranked[0]["votes"] - ranked[1]["votes"]


def earlier_elections(items, mps, before):
    items = sorted(items, key=lambda i: i["date"], reverse=True)
    first = min(m["from"] for m in mps)
    rows = []
    for item, previous in zip(items, items[1:] + [None]):
        if not first <= item["date"] < before:
            continue
        mp, majority = mp_for(item["date"], mps), majority_of(item["parties"])
        outcome = "" if previous is None else "Hold" if previous["winner"] == item["winner"] else "Gain"
        rows.append({
            "date": item["date"],
            "title": f"{item['date'][:4]} General Election",
            "mp": mp["name"] if mp else "",
            "party": item["winner"],
            "result": outcome,
            "majority": majority,
            "majority_display": display(majority),
            "electorate": item["electorate"],
            "electorate_display": item["electorate_display"],
            "votes_cast": item["total_votes"],
            "votes_cast_display": display(item["total_votes"]),
            "turnout_pct": item["turnout_pct"],
            "turnout_display": item["turnout_display"],
        })
    return rows


def main():
    terms, results = fetch_terms(), []
    mps = fetch_history(terms)
    for constituency_id in config.ELECTION_CONSTITUENCY_IDS:
        results.extend(get(f"Location/Constituency/{constituency_id}/ElectionResults"))

    elections = []
    for result in results:
        if not result.get("isGeneralElection"):
            continue
        date = iso_date(result["electionDate"])
        electorate, votes_cast = result.get("electorate"), result.get("turnout")
        turnout_pct = round(votes_cast / electorate * 100, 1) if electorate and votes_cast else None
        mp = mp_for(date, mps)
        elections.append({
            "date": date,
            "title": result["electionTitle"],
            "mp": mp["name"] if mp else "",
            "party": result["winningParty"]["name"],
            "result": result.get("result", ""),
            "majority": result.get("majority"),
            "majority_display": display(result.get("majority")),
            "electorate": electorate,
            "electorate_display": display(electorate),
            "votes_cast": votes_cast,
            "votes_cast_display": display(votes_cast),
            "turnout_pct": turnout_pct,
            "turnout_display": f"{turnout_pct}%" if turnout_pct is not None else "",
        })
    with open(RESULTS, encoding="utf-8") as f:
        elections.extend(earlier_elections(json.load(f)["items"], mps, min(e["date"] for e in elections)))
    elections.sort(key=lambda e: e["date"], reverse=True)

    current = next(t for t in terms if t["to"] is None)
    member = get(f"Members/{current['id']}")
    synopsis = strip_html(get(f"Members/{current['id']}/Synopsis"))

    output = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": "UK Parliament Members API",
        "source_url": "https://members-api.parliament.uk/",
        "licence": "Open Parliament Licence v3.0",
        "current_mp": {
            "id": current["id"],
            "name": member["nameDisplayAs"],
            "party": member["latestParty"]["name"],
            "constituency": member["latestHouseMembership"]["membershipFrom"],
            "since": current["from"],
            "synopsis": synopsis,
            "profile_url": PROFILE_URL.format(id=current["id"]),
        },
        "mps": mps,
        "elections": elections,
    }

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    helper.write_json(OUT, output)

    print(f"Wrote current MP {member['nameDisplayAs']} and {len(elections)} elections to {OUT}")


if __name__ == "__main__":
    main()
