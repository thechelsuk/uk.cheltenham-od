#!/usr/bin/env python3
"""Interactively build a draft issue of The Cheltenham Week Ahead newsletter.

You run this yourself, whenever you want to prepare an issue — there's no
schedule. You usually run it on Sunday or Monday for a Monday issue, so the
issue covers the 7-day week starting on Monday and is dated to publish that
Monday at 08:45. Every section (weather, roadworks, title, front matter) is
anchored to that one issue date. Most sections read data the site's own fetchers already
maintain (weather, roadworks, the news archive) plus the hand-picked venue
shortlist in newsletter-venues.json. "What's On" reuses
_python/tools/event-roundup.py's own fetch/dedupe/review pipeline (loaded
directly, not reimplemented — it already does real text-based event-date
extraction, fuzzy deduplication across feeds and a proper terminal checkbox
review) to fetch _data/event-sources.yml live and ask you which events to
include, formatting your picks into the issue instead of writing its usual
_events/*.md post. Events the feeds miss go in _data/candidate-events.json,
one of those sources; each run first removes any that have already ended.

Nothing is published automatically. This writes the complete issue to
_newsletters/<monday>.md and to _data/newsletter-draft.json — a scratch slot
which the "Newsletter" tab in the studio app (uk.cheltenham-od.studio) shows
with a one-click copy. The JSON file is gitignored; the Markdown file is ready
for review and commit. If a Markdown file for that date already exists, the
script refuses to overwrite it. Nothing reaches the public /newsletter archive
until you have reviewed the issue and committed and pushed it.

    python3 _python/weekly-newsletter.py                        # draft this/next Monday's issue
    python3 _python/weekly-newsletter.py --for-date 2026-10-05  # draft the issue for a specific date
    python3 _python/weekly-newsletter.py --days 45              # widen the events search window
"""
import argparse
import importlib.util
import json
import random
import re
import os
import sys
from datetime import date, datetime, time, timedelta, timezone
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")))
import helper

ROOT = helper.repo_root()
DATA = ROOT / "_data"
OUT_DIR = ROOT / "_newsletters"
DRAFT_PATH = DATA / "newsletter-draft.json"
CANDIDATES_PATH = DATA / "candidate-events.json"  # hand-added events our feeds miss; past ones prune themselves
SITE_URL = helper.site_url()             # links in the draft must resolve outside the site, e.g. in an email

TOP_STORIES = 4
MAX_ROADWORKS = 5
MAX_STREET_WORKS = 8                     # local street works lines, closures first
STREET_WORKS_MIN_DAYS = 3                # lane closures and traffic control shorter than this are left out
STREET_WORKS_EFFECTS = {                 # Street Manager traffic management type -> what drivers see
    "lane closure": "lane closed",
    "two-way signals": "temporary traffic lights",
    "multi-way signals": "temporary traffic lights",
    "stop/go boards": "traffic control",
    "convoy workings": "traffic control",
}
EFFECT_ORDER = ["road closed", "lane closed", "temporary traffic lights", "traffic control"]
EVENT_DAYS_AHEAD = 28                    # a weekly issue doesn't need event-roundup's own 60-day default
VENUE_REPEAT_GAP = 8                     # issues to avoid repeating a venue within
PUBLISH_TIME = time(8, 45)               # issues go out at 08:45 on their issue date


def load_event_roundup():
    """_python/tools/event-roundup.py, imported by path — its filename has a hyphen, so it can't
    be a normal `import`."""
    import sys

    path = ROOT / "_python" / "tools" / "event-roundup.py"
    spec = importlib.util.spec_from_file_location("event_roundup", path)
    module = importlib.util.module_from_spec(spec)
    # dataclasses looks itself up via sys.modules[cls.__module__] while the class body runs, so
    # the module must be registered before exec_module(), not after.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def load(name):
    path = DATA / name
    if not path.exists():
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def iso_date(value):
    """'2026-09-22T14:00:00' / '2026-09-22' -> date(2026, 9, 22); None on anything else."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def md_escape(text):
    return re.sub(r"([|_*\[\]])", r"\\\1", text or "")


def trim(text, limit=170):
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(",.;: ") + "…"


def clean_prose(text):
    """md_escape, plus wrapping any bare URL in <angle brackets> (markdownlint's no-bare-urls
    rule) — done via placeholders so escaping punctuation elsewhere in the text can never land
    inside a URL and corrupt it."""
    urls = []

    def stash(match):
        urls.append(match.group(0))
        return f"\x00{len(urls) - 1}\x00"

    text = re.sub(r"(?<![(<\[])\bhttps?://\S+", stash, text or "")
    text = md_escape(text)
    return re.sub(r"\x00(\d+)\x00", lambda m: f"<{urls[int(m.group(1))]}>", text)


def section(heading, content):
    """One '## Heading' block, or None if there's nothing to say — content is trimmed so every
    block joins cleanly with exactly one blank line around it, never two."""
    if not content:
        return None
    return f"## {heading}\n\n{content.strip()}"


def default_issue_date(run_date):
    """Use today when run on Monday; otherwise keep the existing tomorrow default."""
    return run_date if run_date.weekday() == 0 else run_date + timedelta(days=1)


def issue_file_path(issue_date):
    return OUT_DIR / f"{issue_date.isoformat()}.md"


def save_issue_file(issue_date, content):
    path = issue_file_path(issue_date)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as f:
            f.write(content)
    except FileExistsError:
        raise FileExistsError(f"Refusing to overwrite existing newsletter issue: {path}") from None
    return path


# --------------------------------------------------------------------------
# Existing issues, for the "new on the site" window and repeat-venue avoidance
# --------------------------------------------------------------------------

def existing_issues():
    """[{path, issue_date, venue}], oldest first."""
    issues = []
    if not OUT_DIR.exists():
        return issues
    for path in sorted(OUT_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        front = text.split("---", 2)[1] if text.startswith("---") else ""
        issue_date = re.search(r'^issue_date:\s*"?([\d-]+)"?', front, re.M)
        venue = re.search(r'^venue:\s*"(.*)"', front, re.M)
        issues.append({
            "path": path,
            "issue_date": issue_date.group(1) if issue_date else None,
            "venue": venue.group(1) if venue else None,
        })
    issues.sort(key=lambda i: i["issue_date"] or "")
    return issues


# --------------------------------------------------------------------------
# Sections
# --------------------------------------------------------------------------

def weather_section(today):
    """The next 7 days from `today` — weather.json only looks ~10 days ahead, so this stays
    within its range regardless of which day of the week you run this on."""
    data = load("weather.json")
    if not data:
        return None
    forecast_end = today + timedelta(days=6)
    days = [d for d in data["days"] if today <= iso_date(d["date"]) <= forecast_end]
    if not days:
        return None
    lines = []
    for d in days:
        label = iso_date(d["date"]).strftime("%a %-d %b")
        pop = round((d.get("pop") or 0) * 100)
        rain = f", {pop}% chance of rain" if pop >= 20 else ""
        lines.append(
            f"- **{label}:** {d['desc'].capitalize()}, high {round(d['max'])}°C, "
            f"low {round(d['min'])}°C{rain}."
        )
    return "\n".join(lines)


def date_span(start, end):
    """'2026-11-02', '2026-11-05' -> '2 to 5 November'; one day -> '3 November'."""
    first, last = iso_date(start), iso_date(end)
    if not last:
        return f"from {first.day} {first:%B}"
    if first == last:
        return f"{first.day} {first:%B}"
    if (first.year, first.month) == (last.year, last.month):
        return f"{first.day} to {last.day} {last:%B}"
    return f"{first.day} {first:%B} to {last.day} {last:%B}"


def street_works_effect(traffic_management, days):
    """What the works mean for drivers, or None when they aren't worth a line: road closures
    always count, lane closures and traffic control only when they last 3 days or more."""
    kind = (traffic_management or "").replace("_", " ").lower()
    if kind == "road closure":
        return "road closed"
    effect = STREET_WORKS_EFFECTS.get(kind)
    return effect if effect and days >= STREET_WORKS_MIN_DAYS else None


def local_street_works(items, week_start, week_end):
    """Planned Street Manager works in a Cheltenham ward that start this week and disrupt
    traffic, one entry per street, closures first. Unplanned works are left out: they only
    appear once they've started, so they can't be known when the issue is drafted."""
    streets = {}
    for w in items:
        start, end = iso_date(w.get("start")), iso_date(w.get("end"))
        if w.get("kind") != "Planned" or not w.get("ward_slug") or not start:
            continue
        if not week_start <= start <= week_end:
            continue
        effect = street_works_effect(w.get("traffic_management"), ((end or start) - start).days + 1)
        if not effect:
            continue
        line = streets.setdefault((w["street"], w["ward"]), {
            "street": w["street"], "ward": w["ward"], "effect": effect,
            "start": start.isoformat(), "end": end.isoformat() if end else None, "promoters": [],
        })
        if EFFECT_ORDER.index(effect) < EFFECT_ORDER.index(line["effect"]):
            line["effect"] = effect
        line["start"] = min(line["start"], start.isoformat())
        if end and (not line["end"] or end.isoformat() > line["end"]):
            line["end"] = end.isoformat()
        if w.get("promoter") and w["promoter"] not in line["promoters"]:
            line["promoters"].append(w["promoter"])
    picked = sorted(streets.values(), key=lambda s: (EFFECT_ORDER.index(s["effect"]), s["start"], s["street"]))
    return picked[:MAX_STREET_WORKS]


def roadworks_section(week_start, week_end):
    """National Highways works on the motorways and trunk roads, then the town's own streets."""
    roadworks = load("roadworks.json") or {}
    active = [
        r for r in roadworks.get("items") or []
        if iso_date(r["start"]) and iso_date(r["start"]) <= week_end
        and (not iso_date(r.get("end")) or iso_date(r["end"]) >= week_start)
    ]
    active.sort(key=lambda r: r.get("distance_miles", 99))
    lines = []
    for r in active[:MAX_ROADWORKS]:
        roads = "/".join(r.get("roads") or []) or "Nearby road"
        lines.append(f"- **{md_escape(roads)}** — {clean_prose(trim(r['description'], 140))}")
    for s in local_street_works((load("street-works.json") or {}).get("items") or [], week_start, week_end):
        who = " and ".join(md_escape(p) for p in s["promoters"])
        lines.append(f"- **{md_escape(s['street'])}, {md_escape(s['ward'])}:** {s['effect']}, "
                     f"{date_span(s['start'], s['end'])}" + (f" ({who})." if who else "."))
    if not lines:
        return "No roadworks are expected to affect Cheltenham this week."
    lines.append(f"\nSee [roadworks]({SITE_URL}/cheltenham-roadworks) and [street works]({SITE_URL}/cheltenham-street-works) "
                 "for the full picture, including anything that comes up at shorter notice during the week.")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Events — event-roundup.py's own fetch/dedupe/review pipeline, reused as-is
# --------------------------------------------------------------------------

def prune_candidate_events(today, path=CANDIDATES_PATH):
    """Drop hand-added candidate events that ended before `today`, so the file never needs
    tidying by hand. Returns how many went; the file is only rewritten when some did."""
    if not path.exists():
        return 0
    payload = json.loads(path.read_text(encoding="utf-8"))
    kept = []
    for item in payload.get("events", []):
        try:
            last = date.fromisoformat(item.get("end_date") or item["date"])
        except (KeyError, TypeError, ValueError):
            kept.append(item)  # malformed: leave it for a person to fix, the reader skips it
            continue
        if last >= today:
            kept.append(item)
    dropped = len(payload.get("events", [])) - len(kept)
    if dropped:
        payload["events"] = kept
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return dropped


def pick_events(days_ahead):
    """Run event-roundup's fetch → dedupe → terminal checkbox review, then format whatever you
    selected as 'What's On' markdown. Returns None if you selected nothing."""
    event_roundup = load_event_roundup()

    sources = event_roundup.load_sources(DATA / "event-sources.yml")
    print(f"{len(sources)} event source(s) loaded.\n")
    print("Fetching feeds:")
    raw_events = event_roundup.fetch_events(sources, days_ahead)
    print(f"\n{len(raw_events)} total candidate(s) before dedupe.")

    unique_events, flagged = event_roundup.dedupe(raw_events)
    print(f"{len(unique_events)} unique event(s) after fuzzy dedupe.")
    event_roundup.show_flagged(flagged)

    selected = event_roundup.review_events(unique_events)
    if not selected:
        return None

    lines = []
    for ev in sorted(selected, key=lambda e: (e.event_date or date.max, e.title)):
        bit = f"- **{ev.date_label()}:** {md_escape(ev.title)}"
        detail = []
        if ev.venue:
            detail.append(md_escape(ev.venue))
        if ev.description:
            detail.append(clean_prose(trim(ev.description, 120)))
        if detail:
            bit += " — " + "; ".join(detail)
        if ev.link:
            source_name = event_roundup.extract_source_name(ev.link, ev.source_id)
            bit += f" ([{md_escape(source_name)}]({ev.link}))"
        lines.append(bit)
    return "\n".join(lines)


def post_datetime(path, text):
    """The post's `date:` front matter (e.g. 2026-10-27 08:30), falling back to midnight on
    the filename date — so scheduled posts can be compared to the issue's send time."""
    m = re.search(r"^date:\s*\"?(\d{4}-\d{2}-\d{2})(?:[ T](\d{2}):(\d{2}))?", text, re.M)
    if m:
        hour, minute = (int(m.group(2)), int(m.group(3))) if m.group(2) else (0, 0)
        return datetime.combine(date.fromisoformat(m.group(1)), time(hour, minute))
    return datetime.combine(date.fromisoformat(path.name[:10]), time())


def new_on_site_section(since, until, min_items=3):
    """Everything posted after the last issue went out (`since`) and live by the time this
    one does (`until`) — scheduled posts that aren't published yet are left out. If a quiet
    week leaves fewer than min_items, keep going back further rather than publish a thin
    (or empty) section."""
    posts_dir = ROOT / "_posts"
    all_posts = []
    for path in sorted(posts_dir.glob("*.md")):
        m = re.match(r"(\d{4}-\d{2}-\d{2})-(.+)\.md$", path.name)
        if not m:
            continue
        text = path.read_text(encoding="utf-8")
        posted = post_datetime(path, text)
        if posted > until:
            continue
        title = re.search(r'^title:\s*"?(.*?)"?\s*$', text, re.M)
        all_posts.append((posted, title.group(1) if title else m.group(2), f"{SITE_URL}/news/{m.group(2)}"))
    if not all_posts:
        return None
    all_posts.sort(reverse=True)

    items = [p for p in all_posts if p[0] > since]
    if len(items) < min_items:
        items = all_posts[:min_items]
    return "\n".join(f"- [{md_escape(title)}]({link})" for _, title, link in items)


def own_post(link):
    """Our posts are already in "New on Cheltenham Open Data". The archive keeps them
    site-relative; matching on the link, not the source name, survives a rename."""
    return link.startswith("/") or link.startswith(SITE_URL + "/")


def top_stories_section():
    archive = load("news-archive.json")
    if not archive:
        return None
    items = [i for i in archive["items"] if not own_post(i["link"])][:TOP_STORIES]
    if not items:
        return None
    blocks = []
    for i in items:
        block = f"### [{md_escape(i['title'])}]({i['link']})"
        # Summary and source share one paragraph — a line that's nothing but *emphasis* reads
        # to markdownlint (MD036) as a heading someone forgot to mark up as one.
        summary = clean_prose(trim(i["summary"], 200)) if i.get("summary") else ""
        source = f"*{md_escape(i['source'])}*" if i.get("source") else ""
        tail = " — ".join(p for p in (summary, source) if p)
        if tail:
            block += f"\n\n{tail}"
        blocks.append(block)
    return "\n\n".join(blocks)


def paid_sponsor(issue_date):
    sponsor = load("newsletter-sponsor.json") or {}
    if sponsor.get("name") and sponsor.get("url") and sponsor.get("issue_date") == issue_date.isoformat():
        return sponsor
    return None


def sponsor_block(issue_date, rng=random):
    sponsor = paid_sponsor(issue_date)
    heading, lead = "Sponsor", "Sponsored by "
    if not sponsor:
        apps = (load("newsletter-apps.json") or {}).get("apps") or []
        if not apps:
            return None, None
        sponsor = rng.choice(apps)
        heading, lead = "From the Editor", ""
    advert = f"> {lead}**[{md_escape(sponsor['name'])}]({sponsor['url']})** — {clean_prose(sponsor['line'])}"
    invite = f"> Want your name here? [Sponsor this newsletter]({SITE_URL}/sponsor)."
    return heading, f"{advert}\n>\n{invite}"


def venue_section(recent_venues):
    data = load("newsletter-venues.json")
    if not data:
        return None, None
    pool = [v for v in data["venues"] if not v.get("exclude") and v["name"] not in recent_venues]
    if not pool:
        pool = [v for v in data["venues"] if not v.get("exclude")]
    if not pool:
        return None, None
    venue = random.choice(pool)
    maps_url = f"https://www.google.com/maps/search/?api=1&query={venue['lat']},{venue['lon']}"
    body = (
        "Each week we pick a local eatery at random from around the area. "
        f"This week, why not try **[{md_escape(venue['name'])}]({maps_url})**, located at "
        f"{md_escape(venue['address'])}. [Check for opening hours]({maps_url})."
    )
    return body, venue["name"]


# --------------------------------------------------------------------------

def build(today, since_date, event_days_ahead):
    """`today` is the Monday issue date: the day it goes out and the first day of its 7-day
    week — every section (weather, roadworks, title, front matter) is anchored to this one
    date, so they can never drift apart the way they did when the title used a different date
    than the content."""
    issue_path = issue_file_path(today)
    if issue_path.exists():
        raise FileExistsError(f"Refusing to overwrite existing newsletter issue: {issue_path}")

    week_end = today + timedelta(days=6)
    publish_at = datetime.combine(today, PUBLISH_TIME)
    issues = existing_issues()
    recent_venues = {i["venue"] for i in issues[-VENUE_REPEAT_GAP:] if i["venue"]}

    dropped = prune_candidate_events(today)
    if dropped:
        print(f"Removed {dropped} past event(s) from {CANDIDATES_PATH.name}.")
    whats_on = pick_events(event_days_ahead)
    venue_body, venue_name = venue_section(recent_venues)

    date_range = f"{today.strftime('%-d')} to {week_end.strftime('%-d %B %Y')}" \
        if today.month == week_end.month else f"{today.strftime('%-d %B')} to {week_end.strftime('%-d %B %Y')}"
    title = f"The Cheltenham Week Ahead: {date_range}"
    seo = f"This week in Cheltenham, {date_range}: weather, roadworks, events and the week's top local stories."

    blocks = [
        f"Good morning! Here's what's happening in Cheltenham from {date_range}.",
        section("Weather for the Next 7 Days", weather_section(today)),
        section("Roadworks", roadworks_section(today, week_end)),
        section("What's On", whats_on),
        section(*sponsor_block(today)),
        section("New on Cheltenham Open Data", new_on_site_section(datetime.combine(since_date, PUBLISH_TIME), publish_at)),
        section("This Week's Top Stories", top_stories_section()),
        section("Somewhere to Eat", venue_body),
        f"---\n\nThat's the week ahead. Missed an issue? The [newsletter archive]({SITE_URL}/newsletter) has "
        f"every one, and you can read the day's headlines any time on [Cheltenham Open Data]({SITE_URL}/).",
    ]
    body = "\n\n".join(b for b in blocks if b) + "\n"

    # This is the complete, valid issue file, including its front matter.
    full_file = "\n".join([
        "---",
        "layout: site/newsletter-issue",
        f'title: "{title}"',
        f'seo: "{seo[:160]}"',
        f'description: "This week in Cheltenham ({date_range}): weather, roadworks, events, what\'s new on the site and the top local stories."',
        # `future: false` in _config.yml keeps the issue off the site until this time.
        f"date: {publish_at.strftime('%Y-%m-%d %H:%M')}",
        f"issue_date: {today.isoformat()}",
        f"week_start: {today.isoformat()}",
        f"week_end: {week_end.isoformat()}",
        f'venue: "{venue_name or ""}"',
        'type: "cod"',
        "---",
        "",
        body,
    ])

    draft = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "issue_date": today.isoformat(),
        "title": title,
        "filename": f"{today.isoformat()}.md",
        "save_as": f"_newsletters/{today.isoformat()}.md",
        "content": full_file,
    }
    saved_issue = save_issue_file(today, full_file)
    DATA.mkdir(exist_ok=True)
    with open(DRAFT_PATH, "w", encoding="utf-8") as f:
        json.dump(draft, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(f"\nWrote {saved_issue.relative_to(ROOT)} and {DRAFT_PATH.relative_to(ROOT)} — "
          "review the Markdown issue before committing and pushing")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--for-date", help="draft the issue going out on this date (YYYY-MM-DD) "
                                            "instead of the default date")
    parser.add_argument("--days", type=int, default=EVENT_DAYS_AHEAD,
                         help=f"how many days ahead to search for events (default {EVENT_DAYS_AHEAD})")
    args = parser.parse_args()

    today = date.fromisoformat(args.for_date) if args.for_date else default_issue_date(date.today())

    # An issue already saved for this date isn't "the last issue" — it's the one being redrafted.
    issues = [i for i in existing_issues() if i["issue_date"] != today.isoformat()]
    since_date = date.fromisoformat(issues[-1]["issue_date"]) if issues else today - timedelta(days=7)

    build(today, since_date, args.days)


if __name__ == "__main__":
    main()
