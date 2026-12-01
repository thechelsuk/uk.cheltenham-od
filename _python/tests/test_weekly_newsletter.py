"""Offline tests for the weekly newsletter draft (local/weekly-newsletter.py).
The issue is pasted into Buttondown, so every link has to work off the site.

Run from the repository root:
    .venv/bin/python -m pytest _python/tests
"""
import importlib.util
import pathlib
import pytest

SPEC = importlib.util.spec_from_file_location(
    "weekly_newsletter", pathlib.Path(__file__).resolve().parents[1] / "local" / "weekly-newsletter.py"
)
assert SPEC is not None and SPEC.loader is not None
newsletter = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(newsletter)


def test_default_issue_date_is_monday_when_run_on_sunday_or_monday():
    assert newsletter.default_issue_date(newsletter.date(2026, 11, 15)) == newsletter.date(2026, 11, 16)
    assert newsletter.default_issue_date(newsletter.date(2026, 11, 16)) == newsletter.date(2026, 11, 16)


def test_save_issue_file_uses_issue_date_and_preserves_existing_file(tmp_path, monkeypatch):
    monkeypatch.setattr(newsletter, "OUT_DIR", tmp_path)
    issue_date = newsletter.date(2026, 11, 16)
    path = newsletter.save_issue_file(issue_date, "review this issue\n")
    assert path == tmp_path / "2026-11-16.md"
    assert path.read_text(encoding="utf-8") == "review this issue\n"

    with pytest.raises(FileExistsError, match="Refusing to overwrite existing newsletter issue"):
        newsletter.save_issue_file(issue_date, "replacement issue\n")
    assert path.read_text(encoding="utf-8") == "review this issue\n"


def test_top_stories_leave_out_our_own_posts(monkeypatch):
    # Our posts are already in "New on Cheltenham Open Data". They are spotted by
    # link, not source name: the name changed once and they slipped through,
    # with site-relative links that broke in Buttondown.
    archive = {"items": [
        {"title": "Growth Mapped", "link": "/news/cheltenham-growth-added.html",
         "source": "Cheltenham Open Data News"},
        {"title": "Energy Mapped", "link": "https://example.org/news/energy.html", "source": "Anything"},
        {"title": "BBC Story", "link": "https://www.bbc.co.uk/news/x", "source": "BBC News"},
    ]}
    monkeypatch.setattr(newsletter, "load", lambda name: archive)
    monkeypatch.setattr(newsletter, "SITE_URL", "https://example.org")
    section = newsletter.top_stories_section()
    assert "BBC Story" in section
    assert "Growth Mapped" not in section and "Energy Mapped" not in section


def works(street, tm, start, end, ward="Lansdown", kind="Planned", promoter="Severn Trent Water"):
    return {"street": street, "ward": ward, "ward_slug": ward.lower().replace(" ", "-") if ward else "",
            "kind": kind, "traffic_management": tm, "start": start, "end": end, "promoter": promoter}


WEEK = (newsletter.date(2026, 11, 2), newsletter.date(2026, 11, 8))


def test_local_works_keep_closures_and_longer_traffic_control_in_the_borough():
    items = [
        works("Hall Road", "Road closure", "2026-11-03", "2026-11-03"),
        works("Queens Road", "Multi-way signals", "2026-11-02", "2026-11-05"),
        works("Short Lights", "Two-way signals", "2026-11-04", "2026-11-05"),       # under 3 days
        works("Pavement Only", "Some carriageway incursion", "2026-11-02", "2026-11-20"),
        works("Outside Town", "Road closure", "2026-11-03", "2026-11-04", ward=""),  # no ward
        works("Already Started", "Road closure", "2026-10-20T08:00", "2026-11-04"),
        works("Next Week", "Road closure", "2026-11-09", "2026-11-10"),
        works("Burst Main", "Road closure", "2026-11-03", "2026-11-04", kind="Unplanned"),
        works("Odd Spelling", "lane_closure", "2026-11-06", "2026-11-09"),
    ]
    picked = newsletter.local_street_works(items, *WEEK)
    assert [p["street"] for p in picked] == ["Hall Road", "Odd Spelling", "Queens Road"]


def test_local_works_on_one_street_share_a_line():
    items = [
        works("Church Road", "Two-way signals", "2026-11-02", "2026-11-04", ward="Leckhampton"),
        works("Church Road", "Road closure", "2026-11-03", "2026-11-07", ward="Leckhampton",
              promoter="Gloucestershire County Council"),
    ]
    [line] = newsletter.local_street_works(items, *WEEK)
    assert line["effect"] == "road closed"
    assert (line["start"], line["end"]) == ("2026-11-02", "2026-11-07")
    assert line["promoters"] == ["Severn Trent Water", "Gloucestershire County Council"]


def test_local_works_put_closures_first_and_stop_at_the_cap():
    items = [works(f"Lights {n}", "Multi-way signals", "2026-11-02", "2026-11-06") for n in range(10)]
    items.append(works("Closed Road", "Road closure", "2026-11-08", "2026-11-08"))
    picked = newsletter.local_street_works(items, *WEEK)
    assert len(picked) == newsletter.MAX_STREET_WORKS
    assert picked[0]["street"] == "Closed Road"


def test_roadworks_section_lists_local_works_after_national_highways(monkeypatch):
    data = {
        "roadworks.json": {"items": [{"roads": ["M5"], "description": "Lane closed at junction 11.",
                                      "start": "2026-11-01", "end": "2026-11-20", "distance_miles": 3}]},
        "street-works.json": {"items": [
            works("Queens Road", "Multi-way signals", "2026-11-02", "2026-11-05"),
            works("Hall Road", "Road closure", "2026-11-03", "2026-11-03", ward="Leckhampton",
                  promoter="Gloucestershire County Council"),
            works("Long Job", "Two-way signals", "2026-10-30", "2026-12-04", ward="Park"),
        ]},
    }
    monkeypatch.setattr(newsletter, "load", data.get)
    section = newsletter.roadworks_section(*WEEK)
    lines = section.splitlines()
    assert lines[0].startswith("- **M5**")
    assert "- **Hall Road, Leckhampton:** road closed, 3 November (Gloucestershire County Council)." in lines
    assert "- **Queens Road, Lansdown:** temporary traffic lights, 2 to 5 November (Severn Trent Water)." in lines
    assert "Long Job" not in section
    assert "/cheltenham-street-works" in section


def test_works_dates_read_naturally_across_months():
    assert newsletter.date_span("2026-11-03", "2026-11-03") == "3 November"
    assert newsletter.date_span("2026-11-30", "2026-12-02") == "30 November to 2 December"
    assert newsletter.date_span("2026-11-03", None) == "from 3 November"


def test_roadworks_section_says_so_when_nothing_is_planned(monkeypatch):
    monkeypatch.setattr(newsletter, "load", {"roadworks.json": {"items": []},
                                             "street-works.json": {"items": []}}.get)
    assert newsletter.roadworks_section(*WEEK) == "No roadworks are expected to affect Cheltenham this week."


def test_prune_candidate_events_drops_only_past_ones(tmp_path):
    # Hand-added candidate events tidy themselves: anything that ended before the
    # issue date goes, a multi-day event stays until its last day has passed.
    path = tmp_path / "candidate-events.json"
    path.write_text(newsletter.json.dumps({"source": "x", "events": [
        {"title": "Gone", "date": "2026-11-01", "link": "https://example.org/a"},
        {"title": "Still running", "date": "2026-11-01", "end_date": "2026-11-20", "link": "https://example.org/b"},
        {"title": "Today", "date": "2026-11-16", "link": "https://example.org/c"},
        {"title": "Later", "date": "2026-12-01", "link": "https://example.org/d"},
    ]}), encoding="utf-8")
    dropped = newsletter.prune_candidate_events(newsletter.date(2026, 11, 16), path)
    assert dropped == 1
    titles = [e["title"] for e in newsletter.json.loads(path.read_text(encoding="utf-8"))["events"]]
    assert titles == ["Still running", "Today", "Later"]


def test_prune_candidate_events_leaves_the_file_alone_when_nothing_has_passed(tmp_path):
    path = tmp_path / "candidate-events.json"
    original = '{"events": [{"title": "Later", "date": "2026-12-01", "link": "https://example.org/d"}]}'
    path.write_text(original, encoding="utf-8")
    assert newsletter.prune_candidate_events(newsletter.date(2026, 11, 16), path) == 0
    assert path.read_text(encoding="utf-8") == original


def test_prune_candidate_events_without_a_file(tmp_path):
    assert newsletter.prune_candidate_events(newsletter.date(2026, 11, 16), tmp_path / "missing.json") == 0


APPS = {"apps": [
    {"name": "Opiuml", "line": "A podcast player.", "url": "https://apps.apple.com/gb/app/a/id1"},
    {"name": "Unsettled", "line": "A spy puzzle game.", "url": "https://apps.apple.com/gb/app/b/id2"},
    {"name": "ShortKeys", "line": "A text expansion keyboard.", "url": "https://apps.apple.com/gb/app/c/id3"},
]}
PAID = {"name": "Acme Bakery", "line": "Fresh bread daily.", "url": "https://acme.example/", "issue_date": "2026-12-07"}
ISSUE = newsletter.date(2026, 12, 7)


class FixedRng:
    def __init__(self, index):
        self.index = index

    def choice(self, items):
        return items[self.index]


def fake_data(monkeypatch, apps=APPS, sponsor=None):
    files = {"newsletter-apps.json": apps, "newsletter-sponsor.json": sponsor}
    monkeypatch.setattr(newsletter, "load", lambda name: files.get(name))
    monkeypatch.setattr(newsletter, "SITE_URL", "https://example.org")


def test_sponsor_defaults_to_an_app_advert_picked_by_the_rng(monkeypatch):
    fake_data(monkeypatch)
    heading, block = newsletter.sponsor_block(ISSUE, FixedRng(1))
    assert block.splitlines()[0] == "> **[Unsettled](https://apps.apple.com/gb/app/b/id2)** — A spy puzzle game."
    assert "Opiuml" not in block and "ShortKeys" not in block


def test_app_advert_sits_under_from_the_editor(monkeypatch):
    fake_data(monkeypatch)
    assert newsletter.sponsor_block(ISSUE, FixedRng(0))[0] == "From the Editor"


def test_paid_sponsor_sits_under_sponsor(monkeypatch):
    fake_data(monkeypatch, sponsor=PAID)
    assert newsletter.sponsor_block(ISSUE, FixedRng(0))[0] == "Sponsor"


def test_every_app_can_be_picked(monkeypatch):
    fake_data(monkeypatch)
    names = {newsletter.sponsor_block(ISSUE, FixedRng(i))[1].split("[")[1].split("]")[0] for i in range(3)}
    assert names == {"Opiuml", "Unsettled", "ShortKeys"}


def test_sponsor_block_is_one_quote_with_a_sponsor_invitation(monkeypatch):
    fake_data(monkeypatch)
    lines = newsletter.sponsor_block(ISSUE, FixedRng(0))[1].splitlines()
    assert all(line.startswith(">") for line in lines)
    assert lines[-1] == "> Want your name here? [Sponsor this newsletter](https://example.org/sponsor)."


def test_paid_sponsor_for_the_issue_replaces_the_app_advert(monkeypatch):
    fake_data(monkeypatch, sponsor=PAID)
    heading, block = newsletter.sponsor_block(ISSUE, FixedRng(0))
    assert "Sponsored by **[Acme Bakery](https://acme.example/)** — Fresh bread daily." in block
    assert "Opiuml" not in block
    assert block.count("Sponsor this newsletter") == 1


def test_paid_sponsor_for_another_issue_is_ignored(monkeypatch):
    fake_data(monkeypatch, sponsor=dict(PAID, issue_date="2026-11-30"))
    heading, block = newsletter.sponsor_block(ISSUE, FixedRng(0))
    assert "Acme Bakery" not in block and "Opiuml" in block


def test_sponsor_text_is_escaped(monkeypatch):
    fake_data(monkeypatch, sponsor=dict(PAID, name="A_B [Ltd]"))
    assert "[A\\_B \\[Ltd\\]](https://acme.example/)" in newsletter.sponsor_block(ISSUE, FixedRng(0))[1]


def test_no_sponsor_data_means_no_block(monkeypatch):
    fake_data(monkeypatch, apps=None)
    assert newsletter.sponsor_block(ISSUE, FixedRng(0)) == (None, None)
    fake_data(monkeypatch, apps={"apps": []})
    assert newsletter.sponsor_block(ISSUE, FixedRng(0)) == (None, None)


def test_committed_data_files_are_valid():
    apps = newsletter.json.loads((newsletter.DATA / "newsletter-apps.json").read_text(encoding="utf-8"))["apps"]
    assert {a["name"] for a in apps} == {"Opiuml", "Unsettled", "ShortKeys"}
    assert all(a["url"].startswith("https://apps.apple.com/") and a["line"] for a in apps)
    sponsor = newsletter.json.loads((newsletter.DATA / "newsletter-sponsor.json").read_text(encoding="utf-8"))
    assert set(sponsor) == {"name", "line", "url", "issue_date"}


def test_paid_issue_is_headed_sponsor(tmp_path, monkeypatch):
    fake_data(monkeypatch, sponsor=PAID)
    monkeypatch.setattr(newsletter, "OUT_DIR", tmp_path)
    monkeypatch.setattr(newsletter, "DRAFT_PATH", tmp_path / "draft.json")
    monkeypatch.setattr(newsletter, "DATA", tmp_path)
    monkeypatch.setattr(newsletter, "ROOT", tmp_path)
    monkeypatch.setattr(newsletter, "prune_candidate_events", lambda today: 0)
    monkeypatch.setattr(newsletter, "pick_events", lambda days: None)
    for name in ("weather_section", "top_stories_section"):
        monkeypatch.setattr(newsletter, name, lambda *a: None)
    monkeypatch.setattr(newsletter, "roadworks_section", lambda a, b: None)
    monkeypatch.setattr(newsletter, "new_on_site_section", lambda a, b: None)
    monkeypatch.setattr(newsletter, "venue_section", lambda recent: (None, None))
    newsletter.build(ISSUE, newsletter.date(2026, 11, 30), 28)
    text = (tmp_path / "2026-12-07.md").read_text(encoding="utf-8")
    assert "## Sponsor\n\n> Sponsored by" in text and "From the Editor" not in text


def test_sponsor_block_comes_before_the_news_sections(tmp_path, monkeypatch):
    fake_data(monkeypatch)
    monkeypatch.setattr(newsletter, "OUT_DIR", tmp_path)
    monkeypatch.setattr(newsletter, "DRAFT_PATH", tmp_path / "draft.json")
    monkeypatch.setattr(newsletter, "DATA", tmp_path)
    monkeypatch.setattr(newsletter, "ROOT", tmp_path)
    monkeypatch.setattr(newsletter, "prune_candidate_events", lambda today: 0)
    monkeypatch.setattr(newsletter, "pick_events", lambda days: "- an event")
    monkeypatch.setattr(newsletter, "weather_section", lambda today: "- sunny")
    monkeypatch.setattr(newsletter, "roadworks_section", lambda a, b: "- none")
    monkeypatch.setattr(newsletter, "new_on_site_section", lambda a, b: "- a post")
    monkeypatch.setattr(newsletter, "top_stories_section", lambda: "### story")
    monkeypatch.setattr(newsletter, "venue_section", lambda recent: ("eat here", "Venue"))
    newsletter.build(ISSUE, newsletter.date(2026, 11, 30), 28)
    text = (tmp_path / "2026-12-07.md").read_text(encoding="utf-8")
    assert text.index("## What's On") < text.index("## From the Editor") < text.index("## New on Cheltenham Open Data")
    assert "## Sponsor" not in text and text.count("## From the Editor") == 1
