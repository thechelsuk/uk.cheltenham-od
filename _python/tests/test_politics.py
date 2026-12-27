import politics


def term(member, start, end, name="A Person", party="Conservative"):
    return {"id": member, "name": name, "party": party, "from": start, "to": end}


def biography(*memberships):
    return {"houseMemberships": [{"house": house, "additionalInfo": name, "startDate": start}
                                 for house, name, start in memberships]}


def test_commons_name_uses_the_name_from_the_commons_not_a_later_title():
    jones = biography((2, "Lord Jones of Cheltenham", "2005-06-20"), (1, "Mr Nigel Jones", "1992-04-09"))
    assert politics.commons_name(jones, "Lord Jones of Cheltenham") == "Nigel Jones"
    assert politics.commons_name(biography((1, "Sir Charles Irving", "1974-10-10")), "x") == "Charles Irving"


def test_commons_name_falls_back_when_the_biography_has_none():
    assert politics.commons_name(biography(), "Max Wilkinson") == "Max Wilkinson"


def test_history_joins_back_to_back_terms_and_puts_the_current_mp_first():
    terms = [
        term(2, "2010-05-06", "2015-03-30"), term(2, "2005-05-05", "2010-05-06"), term(3, "2024-07-04", None),
    ]
    history = politics.mp_history(terms, {2: "Martin Horwood", 3: "Max Wilkinson"})
    assert [(m["name"], m["from"], m["to"]) for m in history] == [
        ("Max Wilkinson", "2024-07-04", None), ("Martin Horwood", "2005-05-05", "2015-03-30")]
    assert history[0]["slug"] == "max-wilkinson"


def test_slugify_drops_punctuation():
    assert politics.slugify("Siân O'Neill-Smith") == "sian-oneill-smith"


def result(date, winner, **votes):
    return {"date": date, "winner": winner, "electorate": 1000, "electorate_display": "1,000", "turnout_pct": 70.0,
            "turnout_display": "70.0%", "total_votes": 700,
            "parties": [{"id": k, "name": k, "votes": v} for k, v in votes.items()]}


MPS = politics.mp_history(
    [term(1, "2005-05-05", None), term(2, "1992-04-09", "2005-05-05"), term(3, "1974-10-10", "1992-04-09")],
    {1: "New Person", 2: "Middle Person", 3: "Old Person"})


def test_earlier_elections_fill_the_gap_between_the_first_mp_and_the_api():
    items = [result("2010-05-06", "Liberal Democrat", lib=400, con=300),
             result("2005-05-05", "Liberal Democrat", lib=390, con=310),
             result("1992-04-09", "Liberal Democrat", lib=350, con=340, oth=None),
             result("1974-10-10", "Conservative", con=500, lib=200),
             result("1974-02-28", "Conservative", con=450, lib=250)]
    rows = politics.earlier_elections(items, MPS, "2010-05-06")
    assert [(r["date"], r["mp"], r["result"], r["majority"]) for r in rows] == [
        ("2005-05-05", "New Person", "Hold", 80), ("1992-04-09", "Middle Person", "Gain", 10),
        ("1974-10-10", "Old Person", "Hold", 300)]
    assert rows[0]["majority_display"] == "80"


def test_earlier_elections_leave_out_a_majority_over_the_combined_others_group():
    items = [result("1992-04-09", "Conservative", con=400, oth=300, lib=100)]
    assert politics.earlier_elections(items, MPS, "2010-05-06")[0]["majority"] is None
