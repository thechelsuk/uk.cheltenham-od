from dateutil.parser import parse
import csv
import functools
import io
import math
import pathlib
import re
import json
import requests
import time
import urllib.parse
import socket
import sys
import html
from datetime import date, datetime, timedelta, timezone
import xml.etree.ElementTree as ET
from xml.dom import minidom
from zoneinfo import ZoneInfo

import config


def repo_root():
    """Resolve the repository root from within any _python/*.py script."""
    return pathlib.Path(__file__).parent.parent.resolve()


DEAD_WEBSITES_FILE = repo_root() / "_data" / "dead-websites.json"
WEBSITE_CHECKS_DIR = repo_root() / "_data" / "website-checks"
MOVED_WEBSITES_FILE = repo_root() / "_data" / "website-moves.json"
WEBSITE_CHECK_DAYS = 28
DNS_ERROR_PAGE = b"dns resolution error"
WAYBACK_API = "https://archive.org/wayback/available"


def web_address(url):
    """A web address as a register gives it, made usable: a missing scheme
    becomes http:// (a site with HTTPS redirects itself; one without would
    break if forced to https://), and "http:/" gets its second slash."""
    url = (url or "").strip()
    if not url:
        return ""
    url = re.sub(r"^(https?):/(?!/)", r"\1://", url, flags=re.I)
    return url if re.match(r"^https?://", url, re.I) else "http://" + url


def _website_key(url):
    """A web address without its scheme, www., trailing slash or host case."""
    url = re.sub(r"^https?://", "", (url or "").strip(), flags=re.I)
    host, _, path = url.partition("/")
    host = host.lower().removeprefix("www.")
    return f"{host}/{path}".rstrip("/")


@functools.lru_cache(maxsize=None)
def dead_websites():
    """The hand-kept _data/dead-websites.json: addresses that are gone in a way
    a check can't see (an invalid domain, a redirect to an unrelated page),
    as {key: reason}."""
    data = json.loads(pathlib.Path(DEAD_WEBSITES_FILE).read_text())
    return {_website_key(entry["url"]): entry["reason"] for entry in data["websites"]}


@functools.lru_cache(maxsize=None)
def moved_websites():
    """The hand-kept _data/website-moves.json: addresses a register still gives
    that have moved, as {key: new address}."""
    data = json.loads(pathlib.Path(MOVED_WEBSITES_FILE).read_text())
    return {_website_key(entry["url"]): entry["moved_to"] for entry in data["websites"]}


def moved_website(url):
    """The address a website has moved to, or the address itself."""
    return moved_websites().get(_website_key(url), url) if url else url


def is_dead_website(url):
    return bool(url) and _website_key(url) in dead_websites()


def _probe(url):
    """Why a website is gone, or None if it isn't known to be. Only a domain
    that doesn't exist (or has no address), a page that says its own DNS failed
    (Cloudflare's "DNS resolution error", whatever status it comes with) and a
    404 or 410 count: a timeout,
    certificate error, 403 or 5xx may be temporary or a bot block."""
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return "Not a valid web address"
    try:
        socket.getaddrinfo(host, None)
    except socket.gaierror as error:
        gone = {socket.EAI_NONAME, getattr(socket, "EAI_NODATA", socket.EAI_NONAME)}
        return "Domain not found" if error.errno in gone else None
    try:
        response = requests.get(url, headers=config.HEADERS, timeout=20, allow_redirects=True, stream=True)
    except requests.exceptions.RequestException:
        return None
    try:
        start = next(response.iter_content(chunk_size=20000), b"")
    except requests.exceptions.RequestException:
        start = b""
    response.close()
    if DNS_ERROR_PAGE in start.lower():
        return "Page shows a DNS error"
    return {404: "Page not found (404)", 410: "Page gone (410)"}.get(response.status_code)


def _archive(url):
    """The Wayback Machine's latest copy of a dead website, or None. A whole
    site is looked up by its host, so any archived page of it counts."""
    parts = urllib.parse.urlsplit(url)
    target = parts.netloc if parts.path in ("", "/") and not parts.query else url
    try:
        response = requests.get(WAYBACK_API, params={"url": target}, headers=config.HEADERS, timeout=30)
        closest = (response.json().get("archived_snapshots") or {}).get("closest") or {}
    except (requests.exceptions.RequestException, ValueError):
        return None
    if not closest.get("available") or closest.get("status") != "200":
        return None
    return re.sub(r"^http://", "https://", closest["url"])


def check_websites(urls, name, today=None, workers=16):
    """Check each website a register gives once every WEBSITE_CHECK_DAYS, and
    look up a Wayback Machine copy of any that are gone. Results are kept in
    _data/website-checks/<name>.json, so a run only checks new or stale
    addresses and the site build never calls out. Returns
    {url: {"checked", "dead", "archive"}}."""
    today = today or uk_today()
    path = pathlib.Path(WEBSITE_CHECKS_DIR) / f"{name}.json"
    try:
        previous = json.loads(path.read_text()).get("websites", {})
    except (OSError, ValueError):
        previous = {}
    checks, to_check = {}, []
    for url in dict.fromkeys(u for u in urls if u):
        old = previous.get(url)
        if old and (today - date.fromisoformat(old["checked"])).days < WEBSITE_CHECK_DAYS:
            checks[url] = old
        else:
            to_check.append(url)

    def check(url):
        listed = dead_websites().get(_website_key(url))
        dead = listed or _probe(url)
        archive = _archive(url) if dead and dead != "Not a valid web address" else None
        return url, {"checked": today.isoformat(), "dead": dead, "archive": archive}

    if to_check:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=workers) as pool:
            checks.update(pool.map(check, to_check))
    checks = {url: checks[url] for url in sorted(checks)}
    write_json(path, {"generated_at": datetime.now(timezone.utc).isoformat(), "check_days": WEBSITE_CHECK_DAYS, "websites": checks})
    return checks


def website_link(url, checks):
    """(website, archived copy) for a page: the website while it works, or
    None and its Wayback Machine copy (if any) once it's gone."""
    if not url:
        return None, None
    check = checks.get(url) or {}
    if check.get("dead"):
        return None, check.get("archive")
    return url, None


def link_websites(items, name, field="website", empty=None, today=None):
    """Check every item's website (check_websites) and, for one that's gone,
    swap it for <field>_archive, its Wayback Machine copy. `empty` is what the
    fetcher writes for no address (None, or "" where its pages test for that)."""
    for item in items:
        item[field] = moved_website(item.get(field))
    checks = check_websites([item.get(field) for item in items], name, today=today)
    for item in items:
        live, archive = website_link(item.get(field), checks)
        item[field] = live or empty
        item[f"{field}_archive"] = archive or empty
    return items


def site_url():
    """The site's canonical URL (no trailing slash), read from _config.yml's
    `url:` key rather than hardcoded, so it tracks a domain change automatically."""
    import yaml as _yaml

    config = _yaml.safe_load((repo_root() / "_config.yml").read_text())
    return config["url"].rstrip("/")


UK = ZoneInfo("Europe/London")


def uk_now():
    """The time now in the UK, whatever clock the script runs on (GitHub
    Actions runners are on UTC, so a bare datetime.now() is an hour behind
    in British Summer Time)."""
    return datetime.now(UK)


def uk_today():
    """Today's date in the UK, which starts an hour before UTC's in summer."""
    return uk_now().date()


def updated_timestamp():
    """The "updated" string used across _data/*.json payloads, in UK time,
    e.g. '12 September 2026 at 20:53'."""
    return uk_now().strftime("%-d %B %Y at %H:%M")


# Top-level fields that only say when a fetcher ran, not what it found.
RUN_STAMPS = ("generated_at", "updated", "updated_iso")


def write_json(path, payload):
    """Write payload as JSON, unless the file already holds the same data and
    only the run time stamps (RUN_STAMPS) would change. Leaving the file alone
    means a run that finds nothing new makes no commit, and the site's "Last
    updated" date, taken from the file's last commit, stays the day the data
    last changed. Returns whether the file was written."""
    path = pathlib.Path(path)
    if path.exists():
        try:
            old = json.loads(path.read_text())
        except ValueError:
            old = None
        if _without_stamps(old) == _without_stamps(payload):
            return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    return True


def _without_stamps(data):
    if isinstance(data, dict):
        return {k: v for k, v in data.items() if k not in RUN_STAMPS}
    return data


def update_history(history_records, current_items, id_key, now_iso, peak_fields=None, retention_days=730):
    """Generic incremental history log, shared by any fetcher whose live
    source only ever shows what's currently active (power cuts, bus
    disruptions, flood warnings) and drops an item the moment it's no longer
    live — so the live feed alone can never show "this has now ended".

    On every run: a history record is created the first time an `id_key` is
    seen, then refreshed from that item's current fields (so 'status' etc.
    stay current) on every run it's still present; `peak_fields` are tracked
    as a running max rather than overwritten. Anything not seen within
    `retention_days` is dropped. Returns the updated list, most-recently-seen
    first. `history_records`/`current_items` are both lists of plain dicts;
    each dict in `current_items` must have an `id_key` key.

    The live feeds this backs only ever show what's currently active, so the
    *only* signal that an item has ended is it no longer appearing in
    `current_items`. The first run a previously-seen record goes missing, it
    is stamped with `resolved_iso` (using that record's own last_seen_iso, the
    last moment it was confirmed still active) so callers can render "ended"
    state instead of it looking stuck active/unresolved forever."""
    peak_fields = peak_fields or []
    by_id = {r[id_key]: r for r in history_records if id_key in r}
    seen_keys = set()

    for item in current_items:
        key = item[id_key]
        seen_keys.add(key)
        record = by_id.get(key)
        if record is None:
            record = {"first_seen_iso": now_iso}
            by_id[key] = record
            history_records.append(record)

        first_seen = record.get("first_seen_iso", now_iso)
        previous_peaks = {f: record.get(f) for f in peak_fields}
        record.update(item)
        record["first_seen_iso"] = first_seen
        record["last_seen_iso"] = now_iso
        record.pop("resolved_iso", None)
        for f in peak_fields:
            values = [v for v in (previous_peaks.get(f), item.get(f)) if isinstance(v, (int, float))]
            if values:
                record[f] = max(values)

    for record in history_records:
        key = record.get(id_key)
        if key is not None and key not in seen_keys and not record.get("resolved_iso"):
            record["resolved_iso"] = record.get("last_seen_iso", now_iso)

    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    kept = []
    for record in history_records:
        try:
            last_seen = datetime.fromisoformat(record["last_seen_iso"].replace("Z", "+00:00"))
        except (KeyError, ValueError):
            kept.append(record)
            continue
        if last_seen >= cutoff:
            kept.append(record)

    kept.sort(key=lambda r: r.get("last_seen_iso", ""), reverse=True)
    return kept


def record_seen(records, items, fields, today, keep_days=365):
    """A lighter history log than update_history, for feeds that list many
    long-running items (street works, roadworks). Each item, keyed by its
    "id", keeps only `fields` plus the dates it was first and last seen
    (YYYY-MM-DD `today`), so the file changes at most once a day rather than
    on every run. Items no longer in the feed stay until `keep_days` after
    they were last seen. Returns newest first."""
    by_id = {r["id"]: r for r in records}
    for item in items:
        record = by_id.setdefault(item["id"], {"id": item["id"], "first_seen": today})
        first_seen = record["first_seen"]
        record.update({f: item.get(f) for f in fields})
        record["first_seen"], record["last_seen"] = first_seen, today
    cutoff = (datetime.fromisoformat(today) - timedelta(days=keep_days)).date().isoformat()
    kept = [r for r in by_id.values() if r["last_seen"] >= cutoff]
    return sorted(kept, key=lambda r: (r["first_seen"], r["id"]), reverse=True)


DEFAULT_ACRONYMS = {"UK"}


def clean_name(name, acronyms=DEFAULT_ACRONYMS):
    """Tidy a station/operator/place name: collapse stray whitespace, title-case
    each word (including inside brackets, so '(summer Only)' -> '(Summer Only)'),
    and keep known acronyms and anything containing a digit (A40, B4083, 80-86)
    upper-case — even wrapped in brackets like '(GWSR)'.

    Also fixes 'Waterstones- upper floor' -> 'Waterstones - upper floor': a
    space is only added before a hyphen when a space already follows it, so the
    hyphen is being used as a dash/separator. Untouched: 'Stratford-upon-Avon'
    (no spaces) and already-correct 'Foo - bar' (already has both).
    """
    def fix(w):
        lead, core, trail = re.match(r"(\W*)(.*?)(\W*)$", w).groups()
        if core.upper() in acronyms or any(c.isdigit() for c in core):
            core = core.upper()
        elif core:
            core = core[:1].upper() + core[1:].lower()
        return lead + core + trail

    name = re.sub(r"(?<! )- ", " - ", name or "")
    return " ".join(fix(w) for w in name.split())


def fetch_bods_csv(csv_filename, catalogue_url="https://data.bus-data.dft.gov.uk/catalogue/"):
    """Download the BODS data catalogue zip and return one of its CSVs as a
    list of dict rows (via csv.DictReader). `csv_filename` matches by suffix,
    e.g. 'timetables_data_catalogue.csv' or 'disruptions_data_catalogue.csv'."""
    import csv
    import io
    import zipfile

    resp = requests.get(catalogue_url, timeout=(10, 120))
    resp.raise_for_status()

    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        name = next(n for n in zf.namelist() if n.endswith(csv_filename))
        with zf.open(name) as f:
            text = io.TextIOWrapper(f, encoding="utf-8-sig")
            return list(csv.DictReader(text))


def alert_date(value):
    """An ISO date or date-time in alert text: "Friday 23 October 2026", with
    "(08:30)" after it when there is a time. The time is read as written (the
    sources give UK local time). Anything not in an ISO form is kept as it is."""
    value = (value or "").strip()
    match = re.match(r"^(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2}))?", value)
    if not match:
        return value
    day = date.fromisoformat(match[1]).strftime("%A %-d %B %Y")
    return f"{day} ({match[2]})" if match[2] else day


def alert_rows(kind, rows):
    """Homepage alert rows for one alert type: each (url, text) as a list
    item with the alert's kind marker (circle, icon and label), where kind is
    its key under `alerts` in _data/kinds.yml. _includes/alerts.html puts
    every type's rows under one "Alerts" heading, and leaves it out when
    there are none."""
    marker = '{{% include kind.html group="alerts" kind="{}" part="{}" %}}'
    return "\n".join(
        f'  <li class="latest-item latest-item-kind">{marker.format(kind, "dot")}'
        f'<span class="latest-title">{marker.format(kind, "label")}<a href="{url}">{text}</a></span></li>'
        for url, text in rows
    )


def replace_chunk(content, marker, chunk):
    replacer = re.compile(
        r"<!\-\- {} starts \-\->.*<!\-\- {} ends \-\->".format(marker, marker),
        re.DOTALL,
    )
    chunk = "<!-- {} starts -->\n{}\n<!-- {} ends -->".format(marker, chunk, marker)
    return replacer.sub(chunk, content)


def ord(n):
    return str(n)+("th" if 4<=n%100<=20 else {1:"st",2:"nd",3:"rd"}.get(n%10, "th"))


def dtStylish(dt,f):
    return dt.strftime(f).replace("{th}", ord(dt.day))


def pprint(string):
    json_formatted_str = json.dumps(string, indent=2)
    print(json_formatted_str)

def date_to_iso(string):
    dt = parse(string)
    return dt.strftime('%Y-%m-%d')


def request_with_retry(method, url, max_attempts=5, retry_statuses=(429, 500, 502, 503, 504), **kwargs):
    """requests.request(), retrying transient failures: a connection error/
    timeout, or a response with one of `retry_statuses`. Honours a
    Retry-After header when present, otherwise backs off exponentially
    (1, 2, 4, 8... seconds). Raises (the last error, or via raise_for_status)
    once `max_attempts` is exhausted. Returns the successful `requests.Response`
    — callers call .json()/.text themselves, since that varies by caller.
    """
    last_error = None
    for attempt in range(max_attempts):
        try:
            response = requests.request(method, url, **kwargs)
        except requests.exceptions.RequestException as error:
            last_error = error
            if attempt == max_attempts - 1:
                raise
            time.sleep(2 ** attempt)
            continue

        if response.status_code in retry_statuses:
            retry_after = response.headers.get("Retry-After")
            delay = float(retry_after) if retry_after else (2 ** attempt)
            last_error = requests.HTTPError(f"{response.status_code} received, retrying in {delay}s")
            if attempt == max_attempts - 1:
                response.raise_for_status()
            time.sleep(delay)
            continue

        response.raise_for_status()
        return response

    raise last_error


def get(url, headers=None, timeout=30, **kwargs):
    """GET with retries (request_with_retry), the site's User-Agent and a
    30-second timeout unless told otherwise. Extra headers are added to the
    User-Agent rather than replacing it."""
    return request_with_retry("GET", url, headers={**config.HEADERS, **(headers or {})}, timeout=timeout, **kwargs)


def post(url, headers=None, timeout=30, **kwargs):
    """POST counterpart of get()."""
    return request_with_retry("POST", url, headers={**config.HEADERS, **(headers or {})}, timeout=timeout, **kwargs)


def haversine_miles(lat1, lon1, lat2, lon2):
    """Great-circle distance in miles between two points."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(a))


def haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in kilometres between two points."""
    return haversine_miles(lat1, lon1, lat2, lon2) * 1.609344


def point_in_ring(lat, lon, ring):
    """Whether a point lies inside a ring of [lat, lon] points (ray casting)."""
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        lat_i, lon_i = ring[i]
        lat_j, lon_j = ring[j]
        if (lat_i > lat) != (lat_j > lat) and lon < (lon_j - lon_i) * (lat - lat_i) / (lat_j - lat_i) + lon_i:
            inside = not inside
        j = i
    return inside


def ward_for(lat, lon, wards):
    """{name, slug} of the ward whose boundary contains the point, or None.
    `wards` are the entries of _data/wards/index.json, each with a boundary of
    [lat, lon] points."""
    for ward in wards:
        if point_in_ring(lat, lon, ward["boundary"]):
            return {"name": ward["name"], "slug": ward["slug"]}
    return None


def miles_from_centre(lat, lon):
    """Distance in miles from Cheltenham town centre (config.CENTRE)."""
    return haversine_miles(*config.CENTRE, lat, lon)


class SourceUnavailable(RuntimeError):
    """A source that could not be reached or gave nothing usable, on every
    server and every try."""


SOFT_FAIL_PREFIX = "SOFT-FAIL: "


def _overpass_age_days(body):
    stamp = (body.get("osm3s") or {}).get("timestamp_osm_base")
    if not stamp:
        return None
    return (datetime.now(timezone.utc) - datetime.fromisoformat(stamp.replace("Z", "+00:00"))).total_seconds() / 86400


def overpass(query, timeout=120):
    """Run an Overpass (OpenStreetMap) query and return its elements. Each
    server in config.OVERPASS_ENDPOINTS gets two tries, giving up on one that
    won't connect after config.OVERPASS_CONNECT_TIMEOUT seconds; a server that
    is down, busy, replies with something other than JSON or serves data more
    than config.OVERPASS_MAX_AGE_DAYS old passes the query to the next one. If
    every server fails, the whole list is tried again after each pause in
    config.OVERPASS_ROUND_PAUSES, since a busy server often recovers within
    minutes. A reply whose remark reports a runtime error (the query ran out of
    time or memory) is only partial, so it counts as a failure too. Raises
    SourceUnavailable when nothing answers."""
    last_error = None
    for pause in (0, *config.OVERPASS_ROUND_PAUSES):
        if pause:
            time.sleep(pause)
        for endpoint in config.OVERPASS_ENDPOINTS:
            try:
                body = post(endpoint, data={"data": query}, timeout=(config.OVERPASS_CONNECT_TIMEOUT, timeout),
                            max_attempts=2).json()
                if "runtime error" in body.get("remark", ""):
                    raise ValueError(body["remark"])
                age = _overpass_age_days(body)
                if age is not None and age > config.OVERPASS_MAX_AGE_DAYS:
                    raise ValueError(f"data is {age:.0f} days old")
                return body["elements"]
            except (requests.RequestException, ValueError, KeyError) as error:
                last_error = error
                print(f"Overpass {endpoint} failed: {error}")
    raise SourceUnavailable(f"All Overpass endpoints failed: {last_error}")


def keep_last_good(main, out_path):
    """Run a fetcher's main(). If its source is unavailable and out_path
    already holds the last good data, leave that file alone and print a
    SOFT-FAIL line, which fetch_status.py records as a warning rather than a
    failure; return the exit code. With nothing to keep, the error is raised."""
    try:
        main()
    except SourceUnavailable as error:
        if not pathlib.Path(out_path).exists():
            raise
        print(f"{SOFT_FAIL_PREFIX}{error}; kept the last good {pathlib.Path(out_path).name}", file=sys.stderr)
    return 0


def nomis_rows(dataset, timeout=30, **params):
    """Rows of a Nomis dataset's CSV download, as dicts keyed by column name.
    Keyword arguments other than timeout are the query parameters."""
    response = get(f"{config.NOMIS_API}/{dataset}.data.csv", params=params, timeout=timeout)
    return list(csv.DictReader(io.StringIO(response.text)))


def ods_get(path, **params):
    """JSON from the NHS Organisation Data Service (ODS) directory."""
    return get(f"{config.ODS_API}/{path}", params=params, headers={"Accept": "application/json"}).json()


def ods_address(code, acronyms=None):
    """An ODS organisation's address as one tidy line."""
    location = ods_get(f"organisations/{code}")["Organisation"]["GeoLoc"]["Location"]
    lines = [location.get(k) for k in ("AddrLn1", "AddrLn2", "AddrLn3", "Town", "County")]
    return ", ".join(clean_name(line, acronyms or DEFAULT_ACRONYMS) for line in lines if line)


def geocode_postcodes(postcodes):
    """postcodes.io bulk lookup: {postcode: (lat, lon)}; unknown ones are left out."""
    response = post(config.POSTCODES_API, json={"postcodes": sorted(postcodes)})
    return {r["query"]: (r["result"]["latitude"], r["result"]["longitude"])
            for r in response.json()["result"] if r.get("result")}


def fetch_flood_data():
    url = "https://environment.data.gov.uk/flood-monitoring/id/floods"
    headers = {
        **config.HEADERS,
        "Accept": "application/json",
        "Referer": "https://environment.data.gov.uk/flood-monitoring/",
    }
    response = request_with_retry(
        "GET", url, max_attempts=6, retry_statuses=(429, 503), headers=headers, timeout=30,
    )
    data = response.json()
    items = data.get("items", [])
    filtered = [
        item for item in items
        if item.get("floodArea", {}).get("county", "").find("Gloucestershire") != -1
    ]
    data["items"] = filtered
    return data


def parse_front_matter(text):
    """Split a Jekyll page's '---\\nYAML\\n---\\nbody' into (front_matter_dict, body).
    Returns ({}, text) if `text` has no front matter block."""
    import yaml as _yaml

    match = re.match(r"^---\s*\n(.*?\n)---\s*\n?(.*)$", text, re.DOTALL)
    if not match:
        return {}, text
    front_matter = _yaml.safe_load(match.group(1)) or {}
    return front_matter, match.group(2)


def _existing_feed_updated(filename, atom_ns):
    """Best-effort read of an existing Atom file's feed-level <updated>, used
    as a stable fallback when a rewrite has no items to derive one from.
    The file has Jekyll front matter prepended, so isolate the XML first."""
    try:
        text = pathlib.Path(filename).read_text()
        xml_start = text.index("<?xml")
        root = ET.fromstring(text[xml_start:])
        el = root.find(f"{{{atom_ns}}}updated")
        return el.text if el is not None else None
    except (FileNotFoundError, ValueError, ET.ParseError):
        return None


# Liquid that Jekyll fills in when it builds the feed: the shared footer
# (_includes/feed-footer.html), escaped to sit inside <content type="html">.
FEED_FOOTER = "{% capture feed_footer %}{% include feed-footer.html %}{% endcapture %}{{ feed_footer | xml_escape }}"


def write_items_atom(items, filename, permalink_path, feed_title, feed_subtitle, self_url, alternate_url, feed_id=None,
                     footer=False, legacy_ids=()):
    """Write an Atom 1.0 feed of arbitrary `items` (each a dict with title,
    link, published_iso, summary, source and an optional category) to `filename`, with the usual
    front-matter + layout:empty wrapper so Jekyll serves it as a static file.
    `permalink_path` is the site-relative path (e.g. '/feeds/news-summary.xml')
    written into that front matter; `self_url`/`alternate_url` are the full
    URLs used in the feed's own <link> elements. Mirrors convert_to_atom()
    above, generalised for reuse. With `footer`, each entry also gets the
    summary as HTML <content> followed by the site's feed footer (a sponsored
    offer and how to sponsor), which Jekyll adds when it builds the feed.
    Relative links become absolute, since a feed's links and ids must be full URLs.
    An item whose link is in `legacy_ids` keeps that link, as published, for its
    <id>, so readers that key on it don't show the entry twice."""
    ATOM_NS = "http://www.w3.org/2005/Atom"
    ET.register_namespace("", ATOM_NS)

    feed = ET.Element("feed", xmlns=ATOM_NS)

    ET.SubElement(feed, "title").text = feed_title
    ET.SubElement(feed, "subtitle").text = feed_subtitle

    link_self = ET.SubElement(feed, "link")
    link_self.set("rel", "self")
    link_self.set("href", self_url)

    link_alt = ET.SubElement(feed, "link")
    link_alt.set("rel", "alternate")
    link_alt.set("type", "text/html")
    link_alt.set("href", alternate_url)

    ET.SubElement(feed, "id").text = feed_id or alternate_url

    entry_updates = []
    for item in items:
        entry = ET.SubElement(feed, "entry")
        ET.SubElement(entry, "title").text = item.get("title", "")

        raw_link = item.get("link", alternate_url)
        absolute_link = urllib.parse.urljoin(self_url, raw_link)
        link = ET.SubElement(entry, "link")
        link.set("href", absolute_link)

        ET.SubElement(entry, "id").text = raw_link if raw_link in legacy_ids else absolute_link

        author = ET.SubElement(entry, "author")
        ET.SubElement(author, "name").text = item.get("source", feed_title)

        if item.get("category"):
            ET.SubElement(entry, "category").set("term", item["category"])

        summary = ET.SubElement(entry, "summary")
        summary.text = item.get("summary") or item.get("title", "")

        if footer:
            content = ET.SubElement(entry, "content")
            content.set("type", "html")
            content.text = f"<p>{html.escape(summary.text, quote=False)}</p>{FEED_FOOTER}"

        published_iso = item.get("published_iso")
        updated_text = None
        if published_iso:
            try:
                updated_text = datetime.fromisoformat(published_iso).strftime("%Y-%m-%dT%H:%M:%SZ")
            except ValueError:
                pass
        updated_text = updated_text or "1970-01-01T00:00:00Z"
        ET.SubElement(entry, "updated").text = updated_text
        entry_updates.append(updated_text)

    # The feed-level <updated> reflects the most recent entry change, not the
    # time this script happened to run — otherwise it (and the committed XML
    # file) would change on every scheduled run even when nothing in the feed
    # actually changed.
    if entry_updates:
        feed_updated = max(entry_updates)
    else:
        feed_updated = _existing_feed_updated(filename, ATOM_NS) or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    updated_el = ET.SubElement(feed, "updated")
    updated_el.text = feed_updated
    feed.remove(updated_el)
    feed.insert(list(feed).index(feed.find("id")) + 1, updated_el)

    tree = ET.ElementTree(feed)
    filename = str(filename)
    tree.write(filename, encoding="utf-8", xml_declaration=True)

    with open(filename, "r") as f:
        xml_content = f.read()
    xml_pretty = minidom.parseString(xml_content).toprettyxml(indent="  ")

    front_matter = f"---\nlayout: empty\npermalink: {permalink_path}\n---\n"
    with open(filename, "w") as f:
        f.write(front_matter + xml_pretty)


def write_digest_atom(digests, filename, permalink_path, feed_title, feed_subtitle, self_url, alternate_url, feed_id=None):
    """Write an Atom 1.0 feed with one entry per day's digest (each `digests`
    entry a dict with date, created_iso, items — a list of {title, link,
    source}), so subscribers get one round-up post a day rather than one
    entry per headline. `permalink_path`/`self_url`/`alternate_url` as in
    write_items_atom() above."""
    ATOM_NS = "http://www.w3.org/2005/Atom"
    ET.register_namespace("", ATOM_NS)

    feed = ET.Element("feed", xmlns=ATOM_NS)

    ET.SubElement(feed, "title").text = feed_title
    ET.SubElement(feed, "subtitle").text = feed_subtitle

    link_self = ET.SubElement(feed, "link")
    link_self.set("rel", "self")
    link_self.set("href", self_url)

    link_alt = ET.SubElement(feed, "link")
    link_alt.set("rel", "alternate")
    link_alt.set("type", "text/html")
    link_alt.set("href", alternate_url)

    ET.SubElement(feed, "id").text = feed_id or alternate_url
    ET.SubElement(feed, "updated").text = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    for digest in digests:
        entry = ET.SubElement(feed, "entry")

        display_date = datetime.fromisoformat(digest["date"]).strftime("%-d %B %Y")
        ET.SubElement(entry, "title").text = f"Daily News Summary — {display_date}"

        entry_url = f"{alternate_url}#{digest['date']}"
        link = ET.SubElement(entry, "link")
        link.set("href", entry_url)
        ET.SubElement(entry, "id").text = entry_url

        author = ET.SubElement(entry, "author")
        ET.SubElement(author, "name").text = feed_title

        rows = "".join(
            '<li><a href="{link}">{title}</a> — {source}</li>'.format(
                link=html.escape(item["link"], quote=True),
                title=html.escape(item["title"]),
                source=html.escape(item["source"]),
            )
            for item in digest["items"]
        )
        content = ET.SubElement(entry, "content")
        content.set("type", "html")
        content.text = f"<p>Today's top {len(digest['items'])} local headlines:</p><ul>{rows}</ul>"

        updated_text = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        created_iso = digest.get("created_iso")
        if created_iso:
            try:
                created = datetime.fromisoformat(created_iso)
                # Older entries carry no offset; they were written on a UTC runner.
                if created.tzinfo is None:
                    created = created.replace(tzinfo=timezone.utc)
                updated_text = created.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            except ValueError:
                pass
        ET.SubElement(entry, "updated").text = updated_text

    tree = ET.ElementTree(feed)
    filename = str(filename)
    tree.write(filename, encoding="utf-8", xml_declaration=True)

    with open(filename, "r") as f:
        xml_content = f.read()
    xml_pretty = minidom.parseString(xml_content).toprettyxml(indent="  ")

    front_matter = f"---\nlayout: empty\npermalink: {permalink_path}\n---\n"
    with open(filename, "w") as f:
        f.write(front_matter + xml_pretty)


# Minor words in AP style, the site's heading style: articles, and
# conjunctions and prepositions of three letters or fewer. Words of four or
# more letters are capitalised ("From", "With", "Into"), except "over",
# which the site keeps lower case ("Employment Rates over Time"). "up" is
# left out: in a heading it is nearly always part of a phrasal verb ("Back
# Up", "Add Up"), which AP capitalises.
MINOR_WORDS = {
    "a", "an", "the",
    "and", "but", "or", "nor", "for", "so", "yet", "if",
    "as", "at", "by", "in", "of", "off", "on", "per", "to", "via",
    "vs", "over",
}


def is_word_token(token: str) -> bool:
    """True if token contains at least one letter (i.e. is a real word,
    not pure punctuation like '—' or ':')."""
    return bool(re.search(r"[A-Za-z]", token))


def has_intentional_internal_caps(core: str) -> bool:
    """True for words that look deliberately styled (eBay, iPhone, McDonald's,
    GL50, USA) rather than just wrongly-cased — i.e. any uppercase letter
    after position 0. These are left completely untouched, first letter
    included, since forcing them to standard case breaks brand/proper-noun
    styling."""
    return bool(re.search(r"[A-Za-z]", core[1:])) and any(c.isupper() for c in core[1:])


def title_case(text: str) -> str:
    """Return the title-case-corrected version of a heading.

    Normal case: only the FIRST character of each word is changed —
    everything else is left as-is, so ordinary acronyms are untouched.

    All-caps heading (e.g. "THE BEST PLACES TO VISIT"): a first-letter-only
    pass can't fix this without producing a garbled mix, so the whole
    heading is first lowercased, then title-cased word by word.

    Words with intentional internal capitals (eBay, iPhone, McDonald's,
    GL50) are detected and left completely untouched, including their
    first letter, rather than forced into "Ebay"/"Iphone".
    """
    is_all_caps_heading = text.isupper()

    raw_words = text.split(" ")
    # Numbers count as words for first/last ("Years 1 to 7"), so take
    # positions from any token with a letter or digit.
    word_positions = [i for i, w in enumerate(raw_words) if re.search(r"[A-Za-z0-9]", w)]
    first_pos = word_positions[0] if word_positions else -1
    last_pos = word_positions[-1] if word_positions else -1
    corrected = []
    after_colon = False

    for position, word in enumerate(raw_words):
        if not is_word_token(word):
            corrected.append(word)
            # A number or symbol after a colon takes the "first word" slot.
            after_colon = word.endswith(":") or (after_colon and not re.search(r"[0-9]", word))
            continue

        m = re.match(r"^(\W*)([A-Za-z][\w'’-]*)(\W*)$", word)
        if not m:
            corrected.append(word)
            continue
        lead, core, trail = m.groups()

        # An all-caps heading gives us no signal about intended internal
        # styling (GL50 vs Gl50 look identical once shouted), so only
        # apply the "leave it alone" exception for mixed-case source text.
        if not is_all_caps_heading and has_intentional_internal_caps(core):
            corrected.append(lead + core + trail)
            continue

        work_core = core.lower() if is_all_caps_heading else core
        core_lower = work_core.lower()
        # By position, not by text, so a minor word that also happens to
        # start or end the heading isn't capitalised everywhere. The first
        # word after a colon starts a new phrase, so it is capitalised too.
        is_first_or_last_word = position in (first_pos, last_pos) or after_colon
        after_colon = word.endswith(":")

        should_lowercase = (core_lower in MINOR_WORDS) and not is_first_or_last_word

        if should_lowercase:
            new_core = core_lower[0] + core_lower[1:] if len(core_lower) > 1 else core_lower
        else:
            new_core = work_core[0].upper() + work_core[1:] if len(work_core) > 1 else work_core.upper()

        corrected.append(lead + new_core + trail)

    return " ".join(corrected)
