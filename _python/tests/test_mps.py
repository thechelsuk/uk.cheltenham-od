import pytest

import mps

ME = 1


def member(member_id, party="LD"):
    return {"MemberId": member_id, "PartyAbbreviation": party}


def division(ayes=(), noes=(), aye_tellers=(), no_tellers=(), absent=(), **kw):
    raw = {
        "DivisionId": 10, "Date": "2026-12-16T16:14:00", "Number": 169, "Title": " A  Bill: New Clause 1 ",
        "AyeCount": len(ayes), "NoCount": len(noes), "Ayes": list(ayes), "Noes": list(noes),
        "AyeTellers": list(aye_tellers), "NoTellers": list(no_tellers), "NoVoteRecorded": list(absent),
    }
    raw.update(kw)
    return raw


@pytest.mark.parametrize("lists,vote", [
    ({"ayes": [member(ME)]}, "aye"),
    ({"noes": [member(ME)]}, "no"),
    ({"absent": [member(ME)]}, "none"),
    ({"ayes": [member(ME)], "noes": [member(ME)]}, "both"),
    ({"no_tellers": [member(ME)]}, "no"),
])
def test_the_mps_vote_is_read_from_whichever_list_they_are_in(lists, vote):
    assert mps.normalise(division(**lists), ME, "LD")["vote"] == vote


def test_a_division_without_the_mp_counts_as_no_vote():
    assert mps.normalise(division(ayes=[member(2)]), ME, "LD")["vote"] == "none"


def test_with_party_compares_with_the_majority_of_the_other_party_members():
    with_them = division(ayes=[member(ME), member(2), member(3)], noes=[member(4)])
    against = division(ayes=[member(ME)], noes=[member(2), member(3)])
    assert mps.normalise(with_them, ME, "LD")["with_party"] is True
    row = mps.normalise(against, ME, "LD")
    assert row["with_party"] is False
    assert (row["party_vote"], row["party_ayes"], row["party_noes"]) == ("no", 0, 2)


def test_a_party_tie_or_a_missed_vote_is_neither_with_nor_against():
    tie = mps.normalise(division(ayes=[member(ME), member(2)], noes=[member(3)]), ME, "LD")
    assert tie["party_vote"] == "split" and tie["with_party"] is None
    missed = mps.normalise(division(ayes=[member(2)], absent=[member(ME)]), ME, "LD")
    assert missed["with_party"] is None


def test_participation_counts_tellers_and_everyone_with_no_vote():
    row = mps.normalise(division(ayes=[member(ME)], noes=[member(5, "Con")], aye_tellers=[member(2)],
                                 absent=[member(3), member(6, "Con")]), ME, "LD")
    assert (row["party_voted"], row["party_size"], row["all_voted"], row["all_size"]) == (2, 3, 3, 5)


def test_the_row_holds_a_clean_title_an_iso_date_and_a_link():
    row = mps.normalise(division(ayes=[member(ME)]), ME, "LD")
    assert row["title"] == "A Bill: New Clause 1"
    assert row["date"] == "2026-12-16"
    assert row["url"].endswith("/division/10")


def row(date, vote, with_party=None):
    return {"date": date, "vote": vote, "with_party": with_party,
            "party_voted": 3, "party_size": 4, "all_voted": 50, "all_size": 100}


def test_summary_counts_votes_overall_and_by_year():
    summary = mps.summarise([row("2026-01-01", "aye", True), row("2026-02-01", "none"), row("2025-01-01", "no", False),
                             row("2025-01-02", "both")])
    assert (summary["voted"], summary["divisions"], summary["pct"]) == (3, 4, 75.0)
    assert (summary["with_party"], summary["against_party"]) == (1, 1)
    assert (summary["party_pct"], summary["all_pct"]) == (75.0, 50.0)
    assert [(y["year"], y["voted"], y["divisions"]) for y in summary["years"]] == [("2025", 2, 2), ("2026", 1, 2)]


def test_only_new_or_changed_divisions_are_fetched_again():
    known = {1: {"ayes": 5, "noes": 6}, 2: {"ayes": 5, "noes": 6}}
    listed = [{"DivisionId": 1, "AyeCount": 5, "NoCount": 6}, {"DivisionId": 2, "AyeCount": 5, "NoCount": 7},
              {"DivisionId": 3, "AyeCount": 1, "NoCount": 1}]
    assert mps.to_fetch(listed, known) == [2, 3]


def test_an_empty_division_list_stops_the_run_rather_than_wiping_the_record(monkeypatch):
    monkeypatch.setattr(mps, "listed_divisions", lambda since, until: [])
    with pytest.raises(ValueError):
        mps.votes({"id": ME, "from": "2024-07-04", "to": None}, "LD", {"votes": [row("2026-01-01", "aye")]})


def test_profiles_are_kept_for_the_current_mp_and_finished_once_they_leave():
    history = [{"slug": "new", "from": "2029-05-01", "to": None}, {"slug": "max", "from": "2024-07-04", "to": "2029-04-01"},
               {"slug": "alex", "from": "2015-05-07", "to": "2024-05-30"}]
    assert [m["slug"] for m in mps.due(history, {"max": {"to": None}})] == ["new", "max"]
    assert [m["slug"] for m in mps.due(history, {"max": {"to": "2029-04-01"}, "new": {"to": None}})] == ["new"]


def test_departments_are_counted_most_asked_first():
    questions = [{"answeringBodyName": n} for n in ("Home Office", "Treasury", "Home Office ")]
    assert mps.departments(questions) == [
        {"name": "Home Office", "questions": 2}, {"name": "Treasury", "questions": 1}]


def interest(**fields):
    return {"category": {"name": "Gifts"}, "registrationDate": "2026-08-14",
            "fields": [{"name": k, "value": v} for k, v in fields.items()]}


def test_interests_keep_the_donor_and_value_but_never_an_address():
    item = mps.interest(interest(DonorName="Acme Ltd", DonorPublicAddress="1 High Street", Value="584.40",
                                 PaymentDescription="Venue hire", PaymentType="In kind"))
    assert item == {"registered": "2026-08-14", "category": "Gifts", "from": "Acme Ltd", "details": "Venue hire",
                    "value": 584.4, "value_display": "£584.40"}
    assert "High Street" not in str(item)


def test_an_interest_with_no_donor_or_value_falls_back_to_its_summary():
    raw = interest()
    raw["summary"] = "Councillor, Cheltenham Borough Council"
    item = mps.interest(raw)
    assert item["from"] == "" and item["value"] is None
    assert item["details"] == "Councillor, Cheltenham Borough Council"


def test_roles_are_listed_newest_first():
    posts = [{"name": "Old", "startDate": "2024-09-18T00:00:00", "endDate": "2025-10-01T00:00:00"},
             {"name": "New", "startDate": "2025-10-01T00:00:00", "endDate": None}]
    assert mps.dated(posts) == [{"name": "New", "from": "2025-10-01", "to": None},
                                {"name": "Old", "from": "2024-09-18", "to": "2025-10-01"}]


def test_summary_counts_missed_votes_the_whole_party_sat_out():
    rows = [{**row("2026-01-01", "none"), "party_vote": "none"}, {**row("2026-01-02", "none"), "party_vote": "aye"},
            {**row("2026-01-03", "aye"), "party_vote": "none"}]
    summary = mps.summarise(rows)
    assert (summary["missed"], summary["missed_with_party"]) == (2, 1)


def bill_vote(date, title, vote="aye", **kw):
    return {"date": date, "title": title, "vote": vote, "party_vote": "aye", "party_ayes": 5, "party_noes": 0,
            "url": f"https://example.org/{date}", **kw}


BILLS = [
    {"topic": "Health", "name": "Care Bill (2024)", "match": "Care Bill", "until": "2025-12-31", "id": 1},
    {"topic": "Health", "name": "Care Bill (2026)", "match": "Care Bill", "since": "2026-01-01", "id": 2},
    {"topic": "Transport", "name": "Bus Bill", "match": "Bus Bill", "id": 3},
]


def test_topics_group_second_and_third_readings_under_their_bill():
    rows = [bill_vote("2026-02-01", "Care Bill: Second Reading"),
            bill_vote("2025-03-01", "Care Bill [Lords]: Third Reading", "no"),
            bill_vote("2024-11-01", "Care Bill Second Reading")]
    topics = mps.votes_by_topic(rows, BILLS)
    assert [t["name"] for t in topics] == ["Health"]
    first, second = topics[0]["bills"]
    assert (first["name"], first["second"]["vote"], first["third"]["vote"]) == ("Care Bill (2024)", "aye", "no")
    assert (second["name"], second["second"]["date"], second["third"]) == ("Care Bill (2026)", "2026-02-01", None)
    assert first["url"] == "https://bills.parliament.uk/bills/1"


def test_topics_leave_out_amendments_and_other_votes():
    rows = [bill_vote("2025-01-01", "Bus Bill: Reasoned Amendment to Second Reading"),
            bill_vote("2025-01-02", "Bus Bill: New Clause 1"), bill_vote("2025-01-03", "Opposition day: Buses")]
    assert mps.votes_by_topic(rows, BILLS) == []


def test_a_bill_without_a_topic_goes_last_under_other():
    rows = [bill_vote("2025-01-01", "Bees Bill [HL]: Second Reading"), bill_vote("2025-01-02", "Bus Bill: Third Reading")]
    topics = mps.votes_by_topic(rows, BILLS)
    assert [t["name"] for t in topics] == ["Transport", "Other"]
    assert (topics[1]["bills"][0]["name"], topics[1]["bills"][0]["url"]) == ("Bees Bill", "")


def test_bill_votes_are_counted():
    rows = [bill_vote("2025-01-01", "Bus Bill: Second Reading"),
            bill_vote("2025-01-02", "Bus Bill: Third Reading", "none", party_vote="none"),
            bill_vote("2025-01-03", "Bees Bill: Second Reading", "none")]
    assert mps.bill_summary(rows) == {"total": 3, "aye": 1, "no": 0, "none": 2, "none_with_party": 1}
