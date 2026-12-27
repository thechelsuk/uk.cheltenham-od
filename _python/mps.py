#!/usr/bin/env python3
import json
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import helper
import politics
from mp_bills import BILLS

OUT = Path(__file__).resolve().parents[1] / "_data" / "mps"
PROFILES_SINCE = "2024-07-04"

SOURCE_URL = "https://developer.parliament.uk/"
VOTES_API = "https://commonsvotes-api.parliament.uk/data"
QUESTIONS_API = "https://questions-statements-api.parliament.uk/api/writtenquestions/questions"
MOTIONS_API = "https://oralquestionsandmotions-api.parliament.uk/EarlyDayMotions/list"
INTERESTS_API = "https://interests-api.parliament.uk/api/v1/Interests"

DIVISION_URL = "https://votes.parliament.uk/votes/commons/division/{id}"
QUESTION_URL = "https://questions-statements.parliament.uk/written-questions/detail/{date}/{uin}"
DEBATE_URL = "https://hansard.parliament.uk/commons/{date}/debates/{id}/{slug}"
BILL_URL = "https://bills.parliament.uk/bills/{id}"
MOTION_URL = "https://edm.parliament.uk/early-day-motion/{id}"

DIVISIONS_PER_PAGE = 25
DEBATES_PER_PAGE = 20
PER_PAGE = 100
LATEST = 10
OTHER = "Other"
WORKERS = 4


def clean(text):
    return re.sub(r"\s+", " ", text or "").strip()


def display(n):
    return f"{n:,}"


def percent(part, whole):
    return round(100 * part / whole, 1) if whole else None


def due(history, saved):
    return [mp for mp in history
            if mp["from"] >= PROFILES_SINCE and (mp["slug"] not in saved or saved[mp["slug"]]["to"] is None)]


def listed_divisions(since, until):
    params = {"queryParameters.startDate": since, "queryParameters.take": DIVISIONS_PER_PAGE}
    if until:
        params["queryParameters.endDate"] = until
    divisions, skip = {}, 0
    while True:
        page = helper.get(f"{VOTES_API}/divisions.json/search", params={**params, "queryParameters.skip": skip}).json()
        divisions.update({d["DivisionId"]: d for d in page})
        if len(page) < DIVISIONS_PER_PAGE:
            return list(divisions.values())
        skip += DIVISIONS_PER_PAGE


def to_fetch(listed, known):
    return [d["DivisionId"] for d in listed
            if (known.get(d["DivisionId"], {}).get("ayes"), known.get(d["DivisionId"], {}).get("noes"))
            != (d["AyeCount"], d["NoCount"])]


def normalise(raw, member_id, party):
    ayes = {m["MemberId"]: m["PartyAbbreviation"] for k in ("Ayes", "AyeTellers") for m in raw[k] or []}
    noes = {m["MemberId"]: m["PartyAbbreviation"] for k in ("Noes", "NoTellers") for m in raw[k] or []}
    absent = {m["MemberId"]: m["PartyAbbreviation"] for m in raw["NoVoteRecorded"] or []}
    voted = {**ayes, **noes}
    everyone = {**absent, **voted}

    if member_id in ayes and member_id in noes:
        vote = "both"
    elif member_id in ayes:
        vote = "aye"
    elif member_id in noes:
        vote = "no"
    else:
        vote = "none"

    party_ayes = sum(p == party for i, p in ayes.items() if i != member_id)
    party_noes = sum(p == party for i, p in noes.items() if i != member_id)
    if not party_ayes and not party_noes:
        party_vote = "none"
    elif party_ayes == party_noes:
        party_vote = "split"
    else:
        party_vote = "aye" if party_ayes > party_noes else "no"
    comparable = vote in ("aye", "no") and party_vote in ("aye", "no")

    return {
        "id": raw["DivisionId"],
        "date": raw["Date"][:10],
        "number": raw["Number"],
        "title": clean(raw["Title"]),
        "ayes": raw["AyeCount"],
        "noes": raw["NoCount"],
        "vote": vote,
        "party_vote": party_vote,
        "party_ayes": party_ayes,
        "party_noes": party_noes,
        "with_party": vote == party_vote if comparable else None,
        "party_voted": sum(p == party for p in voted.values()),
        "party_size": sum(p == party for p in everyone.values()),
        "all_voted": len(voted),
        "all_size": len(everyone),
        "url": DIVISION_URL.format(id=raw["DivisionId"]),
    }


def tally(rows):
    voted = sum(r["vote"] != "none" for r in rows)
    return {
        "divisions": len(rows),
        "divisions_display": display(len(rows)),
        "voted": voted,
        "voted_display": display(voted),
        "pct": percent(voted, len(rows)),
        "party_pct": percent(sum(r["party_voted"] for r in rows), sum(r["party_size"] for r in rows)),
        "all_pct": percent(sum(r["all_voted"] for r in rows), sum(r["all_size"] for r in rows)),
    }


def summarise(rows):
    years = sorted({r["date"][:4] for r in rows})
    return {
        **tally(rows),
        "with_party": sum(r["with_party"] is True for r in rows),
        "against_party": sum(r["with_party"] is False for r in rows),
        "missed": sum(r["vote"] == "none" for r in rows),
        "missed_with_party": sum(r["vote"] == r.get("party_vote") == "none" for r in rows),
        "years": [{"year": y, **tally([r for r in rows if r["date"][:4] == y])} for y in years],
    }


def reading(title):
    match = re.search(r"\b(second|third) reading\b", title, re.I)
    return match.group(1).lower() if match and not re.search("amendment", title, re.I) else None


def listed_bill(row, bills):
    return next((b for b in bills if row["title"].startswith(b["match"])
                 and b.get("since", "") <= row["date"] <= b.get("until", "9999")), None)


def bill_name(title):
    return clean(re.sub(r"(\[(HL|Lords)\])|(:? *(second|third) reading.*)", "", title, flags=re.I))


def votes_by_topic(rows, bills):
    grouped = {}
    for row in sorted(rows, key=lambda r: r["date"]):
        stage = reading(row["title"])
        if not stage:
            continue
        listed = listed_bill(row, bills)
        name = listed["name"] if listed else bill_name(row["title"])
        bill = grouped.setdefault(listed["topic"] if listed else OTHER, {}).setdefault(name, {
            "name": name, "url": BILL_URL.format(id=listed["id"]) if listed else "", "second": None, "third": None})
        bill[stage] = {k: row[k] for k in ("date", "vote", "party_vote", "party_ayes", "party_noes", "url")}
    order = [*dict.fromkeys(b["topic"] for b in bills), OTHER]
    return [{"name": t, "bills": list(grouped[t].values())} for t in order if t in grouped]


def bill_summary(rows):
    rows = [r for r in rows if reading(r["title"])]
    counts = Counter(r["vote"] for r in rows)
    return {
        "total": len(rows),
        **{v: counts[v] for v in ("aye", "no", "none")},
        "none_with_party": sum(r["vote"] == r["party_vote"] == "none" for r in rows),
    }


def votes(mp, party, saved):
    listed = listed_divisions(mp["from"], mp["to"])
    if not listed:
        raise ValueError(f"no divisions listed since {mp['from']}")
    known = {r["id"]: r for r in saved.get("votes", [])}

    def fetch(division_id):
        raw = helper.get(f"{VOTES_API}/division/{division_id}.json").json()
        return normalise(raw, mp["id"], party)

    with ThreadPoolExecutor(WORKERS) as pool:
        known.update({r["id"]: r for r in pool.map(fetch, to_fetch(listed, known))})
    rows = [known[d["DivisionId"]] for d in listed]
    return sorted(rows, key=lambda r: (r["date"], r["id"]), reverse=True)


def fetch_questions(mp):
    params = {"askingMemberId": mp["id"], "tabledWhenFrom": mp["from"], "take": PER_PAGE}
    if mp["to"]:
        params["tabledWhenTo"] = mp["to"]
    questions = []
    while True:
        page = helper.get(QUESTIONS_API, params={**params, "skip": len(questions)}).json()
        questions += [r["value"] for r in page["results"]]
        if not page["results"] or len(questions) >= page["totalResults"]:
            return questions


def departments(questions):
    counts = Counter(clean(q["answeringBodyName"]) for q in questions)
    return [{"name": n, "questions": c} for n, c in sorted(counts.items(), key=lambda x: (-x[1], x[0]))]


def questions_section(questions):
    latest = sorted(questions, key=lambda q: (q["dateTabled"], q["id"]), reverse=True)[:LATEST]
    return {
        "total": len(questions),
        "total_display": display(len(questions)),
        "departments": departments(questions),
        "latest": [{
            "date": q["dateTabled"][:10],
            "title": clean(q["heading"]),
            "department": clean(q["answeringBodyName"]),
            "url": QUESTION_URL.format(date=q["dateTabled"][:10], uin=q["uin"]),
        } for q in latest],
    }


def debates_section(mp):
    debates, page = {}, 0
    while True:
        body = helper.get(f"{politics.API}/Members/{mp['id']}/ContributionSummary", params={"page": page}).json()
        debates.update({i["value"]["debateWebsiteId"]: i["value"] for i in body["items"]})
        page += 1
        if not body["items"] or page * DEBATES_PER_PAGE >= body["totalResults"] + DEBATES_PER_PAGE:
            break
    rows = [d for d in debates.values() if d["house"] == "Commons"]
    rows.sort(key=lambda d: (d["sittingDate"], d["debateId"]), reverse=True)
    return {
        "total": len(rows),
        "total_display": display(len(rows)),
        "latest": [{
            "date": d["sittingDate"][:10],
            "title": clean(d["debateTitle"]),
            "place": d["section"],
            "url": DEBATE_URL.format(date=d["sittingDate"][:10], id=d["debateWebsiteId"],
                                     slug=politics.slugify(d["debateTitle"])),
        } for d in rows[:LATEST]],
    }


def motions_section(mp):
    motions = []
    while True:
        body = helper.get(MOTIONS_API, params={"parameters.memberId": mp["id"], "parameters.take": PER_PAGE,
                                               "parameters.skip": len(motions)}).json()
        motions += body["Response"]
        if not body["Response"] or len(motions) >= body["PagingInfo"]["Total"]:
            break
    tabled = [m for m in motions if (m["PrimarySponsor"] or {}).get("MnisId") == mp["id"]]
    tabled.sort(key=lambda m: (m["DateTabled"], m["Id"]), reverse=True)
    return {
        "total": len(tabled),
        "total_display": display(len(tabled)),
        "latest": [{
            "date": m["DateTabled"][:10],
            "title": clean(m["Title"]),
            "url": MOTION_URL.format(id=m["Id"]),
        } for m in tabled[:LATEST]],
    }


def interest(raw):
    fields = {f["name"]: f["value"] for f in raw["fields"]}
    value = float(fields["Value"]) if fields.get("Value") else None
    donor = clean(fields.get("DonorName"))
    details = clean(fields.get("PaymentDescription"))
    if not details:
        details = clean(fields.get("PaymentType")) if donor else clean(raw.get("summary"))
    return {
        "registered": raw["registrationDate"][:10],
        "category": raw["category"]["name"],
        "from": donor,
        "details": details,
        "value": value,
        "value_display": f"£{value:,.2f}" if value is not None else "",
    }


def fetch_interests(mp):
    items = []
    while True:
        body = helper.get(INTERESTS_API, params={"MemberId": mp["id"], "Take": 20, "Skip": len(items)}).json()
        items += body["items"]
        if not body["items"] or len(items) >= body["totalResults"]:
            return sorted((interest(i) for i in items), key=lambda i: i["registered"], reverse=True)


def dated(posts):
    rows = [{"name": clean(p["name"]), "from": politics.iso_date(p["startDate"]),
             "to": politics.iso_date(p["endDate"])} for p in posts]
    return sorted(rows, key=lambda r: r["from"], reverse=True)


def profile(mp, saved):
    member = politics.get(f"Members/{mp['id']}")
    biography = politics.get(f"Members/{mp['id']}/Biography")
    party = member["latestParty"]
    rows = votes(mp, party["abbreviation"], saved)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": "UK Parliament",
        "source_url": SOURCE_URL,
        "licence": "Open Parliament Licence v3.0",
        **mp,
        "party": party["name"],
        "profile_url": politics.PROFILE_URL.format(id=mp["id"]),
        "roles": dated(biography["governmentPosts"] + biography["oppositionPosts"]),
        "committees": dated(biography["committeeMemberships"]),
        "votes_summary": summarise(rows),
        "bill_votes": bill_summary(rows),
        "topics": votes_by_topic(rows, BILLS),
        "debates": debates_section(mp),
        "questions": questions_section(fetch_questions(mp)),
        "motions": motions_section(mp),
        "interests": saved.get("interests", []) if mp["to"] else fetch_interests(mp),
        "votes": rows,
    }


def main():
    saved = {p.stem: json.loads(p.read_text()) for p in OUT.glob("*.json")}
    for mp in due(politics.fetch_history(politics.fetch_terms()), saved):
        data = profile(mp, saved.get(mp["slug"], {}))
        helper.write_json(OUT / f"{mp['slug']}.json", data)
        summary = data["votes_summary"]
        for topic in data["topics"]:
            if topic["name"] == OTHER:
                print("::warning::Add a topic in mp_bills.py for: " + "; ".join(b["name"] for b in topic["bills"]))
        print(f"Wrote {mp['name']}: {summary['voted']} of {summary['divisions']} divisions")


if __name__ == "__main__":
    main()
