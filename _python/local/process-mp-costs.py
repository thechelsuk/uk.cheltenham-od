#!/usr/bin/env python3
import csv
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import helper  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "_data-sources" / "mp_spend"
PROFILES = ROOT / "_data" / "mps"
OUT = ROOT / "_data" / "mp-costs.json"
SOURCE_URL = "https://www.theipsa.org.uk/mp-staffing-business-costs/annual-publications"

TYPES = [
    ("Staffing", "Staffing spend"),
    ("Office", "Office spend"),
    ("Accommodation", "Accommodation spend"),
    ("Travel and subsistence", "Travel and subsistence (uncapped)"),
    ("Winding up", "Winding-up spend"),
    ("Other", "Other costs (uncapped)"),
]


def money(text):
    text = text.strip()
    return None if text in ("", "N/A") else float(re.sub(r"[£,]", "", text))


def pounds(value):
    return f"£{value:,.0f}"


def read_year(path, mp):
    start = int("20" + re.search(r"_(\d\d)_(\d\d)", path.stem).group(1))
    rows = list(csv.reader(path.read_text(encoding="utf-8").lstrip("\ufeff").splitlines()))
    header = [h.strip() for h in rows[0]]
    missing = [column for _, column in TYPES if column not in header]
    if missing:
        raise ValueError(f"{path.name}: no column for {missing}")
    found = [r for r in rows[1:] if r and r[header.index("pID")].strip() == str(mp["id"])]
    if not found:
        return None
    if len(found) > 1:
        raise ValueError(f"{path.name}: {len(found)} rows for {mp['id']}")

    spend = {name: money(found[0][header.index(column)]) for name, column in TYPES}
    types = [{"name": n, "spend": v, "spend_display": pounds(v)} for n, v in spend.items()
             if v is not None and (v or n != "Winding up")]
    total = round(sum(t["spend"] for t in types), 2)
    return {
        "year": f"{start}-{(start + 1) % 100:02d}",
        "part_from": mp["from"] if mp["from"] > f"{start}-04-01" else None,
        "part_to": mp["to"] if mp["to"] and mp["to"] < f"{start + 1}-03-31" else None,
        "types": types,
        "total": total,
        "total_display": pounds(total),
        "staffing_pct": round(100 * (spend["Staffing"] or 0) / total) if total else None,
    }


def main():
    files = sorted(FOLDER.glob("totalSpend_*.csv"))
    mps = {}
    for profile in sorted(PROFILES.glob("*.json")):
        years = [read_year(f, json.loads(profile.read_text())) for f in files]
        mps[profile.stem] = [y for y in years if y]
    helper.write_json(OUT, {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": "Independent Parliamentary Standards Authority",
        "source_url": SOURCE_URL,
        "licence": "Open Government Licence v3.0",
        "mps": mps,
    })
    print(f"Wrote {', '.join(f'{slug}: {len(years)} years' for slug, years in mps.items())} to {OUT}")


if __name__ == "__main__":
    main()
