#!/usr/bin/env python3
"""Writes the announced-checkpoint list into index.html and refreshes sitemap.xml.

Run from the repository root after changing checkpoints.json:
    python3 tools/build_site.py

The list is plain HTML (not JavaScript), so search engines and AI assistants can read it.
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
    upcoming = []
    for cp in checkpoints:
        start = datetime.fromisoformat(cp["start"])
        end = datetime.fromisoformat(cp["end"])
        if end <= now or start - now > timedelta(days=SHOW_DAYS):
            continue
        upcoming.append((start, end, cp))
    if not upcoming:
        return ('<div class="empty">No checkpoints are announced for the next two weeks yet. '
                'Police usually announce them a few days ahead.</div>')

    upcoming.sort(key=lambda item: (state_of(item[2]), item[0]))
    blocks, current = [], None
    for start, end, cp in upcoming:
        state = state_of(cp)
        if state != current:
            if current is not None:
                blocks.append("</div>")
            blocks.append(f'<div class="state"><h3>{html.escape(state)}</h3>')
            current = state
        active = start <= now < end
        tag = "Happening now" if active else f"{start:%a} {start:%b} {start.day}"
        tag_class = "tag soon" if active or start - now < timedelta(hours=24) else "tag"
        meta = " · ".join(html.escape(x) for x in (cp.get("city"), cp.get("agency")) if x)
        note = cp.get("note")
        source = cp.get("source")
        parts = [
            '<article class="cp">',
            f'<div class="cp-top"><span class="{tag_class}">{html.escape(tag)}</span></div>',
            f'<h4>{html.escape(cp["location"])}</h4>',
            f'<p class="meta">{meta}</p>' if meta else "",
            f'<p>{html.escape(when(start, end))}</p>',
            f'<p class="note">{html.escape(note)}</p>' if note else "",
            f'<a href="{html.escape(source)}" rel="noopener nofollow">View announcement</a>' if source else "",
            "</article>",
        ]
        blocks.append("".join(p for p in parts if p))
    blocks.append("</div>")
    return "\n".join(blocks)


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
    urls = [("/", "daily", "1.0"), ("/map/", "daily", "0.8"), ("/support.html", "monthly", "0.3"),
            ("/privacy.html", "yearly", "0.2")]
    sitemap = ['<?xml version="1.0" encoding="UTF-8"?>',
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for path, freq, priority in urls:
        sitemap.append(f"  <url><loc>{SITE}{path}</loc><lastmod>{lastmod}</lastmod>"
                       f"<changefreq>{freq}</changefreq><priority>{priority}</priority></url>")
    sitemap.append("</urlset>")
    (ROOT / "sitemap.xml").write_text("\n".join(sitemap) + "\n")
    shown = listing.count('class="cp"')
    print(f"index.html: {shown} checkpoint(s) listed · sitemap.xml lastmod {lastmod}")


if __name__ == "__main__":
    main()
