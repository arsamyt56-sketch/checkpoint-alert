#!/usr/bin/env python3
"""Writes this week's checkpoint counts into index.html and refreshes sitemap.xml.

Run from the repository root after changing checkpoints.json:
    python3 tools/build_site.py

It's plain HTML (not JavaScript), so search engines and AI assistants can read it.
Only counts by state are published; locations and times stay in the paid app.
"""
from __future__ import annotations

import html
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://checkpointtonight.com"
SHOW_DAYS = 14

STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "Washington, D.C.", "FL": "Florida",
    "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa",
    "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri",
    "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey",
    "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio",
    "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont",
    "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}


def us_dst(d: date) -> bool:
    """US daylight time: second Sunday in March to first Sunday in November."""
    def nth_sunday(month: int, n: int) -> date:
        first = date(d.year, month, 1)
        return first + timedelta(days=(6 - first.weekday()) % 7 + 7 * (n - 1))
    return nth_sunday(3, 2) <= d < nth_sunday(11, 1)


def zone_label(dt: datetime) -> str:
    hours = int(dt.utcoffset().total_seconds() // 3600)
    names = {-4: "ET", -5: "CT", -6: "MT", -7: "PT"} if us_dst(dt.date()) else \
            {-5: "ET", -6: "CT", -7: "MT", -8: "PT"}
    if hours == -7 and not us_dst(dt.date()):
        return "MT"
    return names.get(hours, f"UTC{hours:+d}")


def clock(dt: datetime) -> str:
    if dt.hour == 0 and dt.minute == 0:
        return "midnight"
    if dt.hour == 12 and dt.minute == 0:
        return "noon"
    hour = dt.hour % 12 or 12
    suffix = "AM" if dt.hour < 12 else "PM"
    return f"{hour} {suffix}" if dt.minute == 0 else f"{hour}:{dt.minute:02d} {suffix}"


def when(start: datetime, end: datetime) -> str:
    day = f"{start:%a}, {start:%b} {start.day}"
    return f"{day} · {clock(start)} – {clock(end)} {zone_label(start)}"


def state_of(cp: dict) -> str:
    city = cp.get("city") or ""
    code = city.rsplit(",", 1)[-1].strip().upper() if "," in city else ""
    return STATES.get(code, code or "Other")


def render(checkpoints: list[dict], now: datetime) -> str:
    """A teaser: how many checkpoints are announced and in which states, but not where or when.
    The details are what subscribers pay for, so they stay in the app."""
    upcoming = []
    for cp in checkpoints:
        start = datetime.fromisoformat(cp["start"])
        end = datetime.fromisoformat(cp["end"])
        if end <= now or start - now > timedelta(days=SHOW_DAYS):
            continue
        upcoming.append((start, cp))
    if not upcoming:
        return ('<div class="empty">No checkpoints are announced for the next two weeks yet. '
                'Police usually announce them a few days ahead.</div>')

    counts: dict[str, int] = {}
    for _, cp in upcoming:
        counts[state_of(cp)] = counts.get(state_of(cp), 0) + 1
    rows = "".join(f'<li><span>{html.escape(state)}</span><strong>{n}</strong></li>'
                   for state, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))
    first = min(start for start, _ in upcoming)
    total = len(upcoming)
    noun = "checkpoint" if total == 1 else "checkpoints"
    return (
        '<div class="teaser">'
        f'<p class="teaser-count"><strong>{total}</strong> {noun} announced for the next two weeks</p>'
        f'<ul class="state-counts">{rows}</ul>'
        f'<p class="muted">The next one starts {first:%a}, {first:%b} {first.day}. '
        'See exactly where and when, and get alerts, in the app.</p>'
        '<a class="btn btn-primary" href="#pricing">Try it free for 3 days</a>'
        '</div>'
    )


def main() -> None:
    feed = json.loads((ROOT / "checkpoints.json").read_text())
    now = datetime.now(timezone.utc)
    updated = feed.get("updated") or now.isoformat()
    updated_dt = datetime.fromisoformat(updated.replace("Z", "+00:00"))

    listing = render(feed.get("checkpoints", []), now)
    stamp = f'<p class="updated">List updated {updated_dt:%b} {updated_dt.day}, {updated_dt:%Y} at {updated_dt:%H:%M} UTC.</p>'
    block = ("<!-- checkpoints:start (generated by tools/build_site.py, don't edit by hand) -->\n"
             f"{listing}\n{stamp}\n<!-- checkpoints:end -->")

    index = ROOT / "index.html"
    page = index.read_text()
    page, count = re.subn(r"<!-- checkpoints:start.*?<!-- checkpoints:end -->", block, page, flags=re.S)
    if count != 1:
        raise SystemExit("index.html is missing the checkpoints:start / checkpoints:end markers")
    index.write_text(page)

    lastmod = updated_dt.date().isoformat()
    urls = [("/", "daily", "1.0"), ("/support.html", "monthly", "0.3"),
            ("/privacy.html", "yearly", "0.2")]
    sitemap = ['<?xml version="1.0" encoding="UTF-8"?>',
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for path, freq, priority in urls:
        sitemap.append(f"  <url><loc>{SITE}{path}</loc><lastmod>{lastmod}</lastmod>"
                       f"<changefreq>{freq}</changefreq><priority>{priority}</priority></url>")
    sitemap.append("</urlset>")
    (ROOT / "sitemap.xml").write_text("\n".join(sitemap) + "\n")
    shown = sum(int(n) for n in re.findall(r"<strong>(\d+)</strong></li>", listing))
    print(f"index.html: teaser shows {shown} checkpoint(s) · sitemap.xml lastmod {lastmod}")


if __name__ == "__main__":
    main()
