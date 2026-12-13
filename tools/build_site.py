#!/usr/bin/env python3
"""Writes this week's checkpoint counts into index.html, builds one page per state
(dui-checkpoints/<state>/) plus a states hub, and refreshes sitemap.xml.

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


# States where sobriety checkpoints are prohibited or not used (FindLaw's state-by-state guide,
# updated Aug 29, 2025). Everywhere else they're allowed. Recheck this list once a year.
NO_CHECKPOINTS = {"AK", "ID", "IA", "MI", "MN", "MT", "OR", "RI", "TX", "WA", "WI", "WY"}
# Allowed, but each checkpoint needs a judge's or magistrate's approval first.
NEEDS_JUDGE = {"NH", "SC", "UT"}
STATUS_SOURCE = ("https://www.findlaw.com/dui/arrests/dui-checkpoint-laws-by-state.html",
                 "FindLaw's DUI checkpoint laws by state")
CODE_OF = {name: code for code, name in STATES.items()}


def slug(code: str) -> str:
    return "washington-dc" if code == "DC" else STATES[code].lower().replace(" ", "-")


def state_url(code: str) -> str:
    return f"/dui-checkpoints/{slug(code)}/"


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
    def name_cell(state: str) -> str:
        code = CODE_OF.get(state)
        label = html.escape(state)
        return f'<a href="{state_url(code)}">{label}</a>' if code else label
    rows = "".join(f'<li><span>{name_cell(state)}</span><strong>{n}</strong></li>'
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
        '<a class="btn btn-primary" href="get/">Try it free for 7 days</a>'
        '</div>'
    )


# ---------------------------------------------------------------------------
# State pages: /dui-checkpoints/<state>/ and the /dui-checkpoints/ hub.
# They answer what people search for ("DUI checkpoints in Ohio this weekend", "are DUI
# checkpoints legal in Texas") with counts only. Locations and times stay in the app.
# ---------------------------------------------------------------------------

def upcoming_by_state(checkpoints: list[dict], now: datetime) -> dict[str, list[datetime]]:
    """State code -> start times of checkpoints that haven't ended and start within SHOW_DAYS."""
    out: dict[str, list[datetime]] = {}
    for cp in checkpoints:
        start = datetime.fromisoformat(cp["start"])
        end = datetime.fromisoformat(cp["end"])
        if end <= now or start - now > timedelta(days=SHOW_DAYS):
            continue
        code = CODE_OF.get(state_of(cp))
        if code:
            out.setdefault(code, []).append(start)
    return out


def day_label(dt: datetime) -> str:
    return f"{dt:%A}, {dt:%B} {dt.day}"


def page_shell(*, path: str, title: str, description: str, body: str, schema: list[dict],
               updated: datetime) -> str:
    graph = json.dumps({"@context": "https://schema.org", "@graph": schema}, indent=2)
    url = SITE + path
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <meta name="theme-color" content="#000000">
  <title>{html.escape(title)}</title>
  <meta name="description" content="{html.escape(description)}">
  <link rel="canonical" href="{url}">
  <link rel="icon" href="/icons/icon.svg" type="image/svg+xml">
  <link rel="apple-touch-icon" href="/icons/apple-touch-icon.png">
  <meta property="og:type" content="article">
  <meta property="og:site_name" content="Checkpoint Tonight">
  <meta property="og:title" content="{html.escape(title)}">
  <meta property="og:description" content="{html.escape(description)}">
  <meta property="og:url" content="{url}">
  <meta property="og:image" content="{SITE}/img/app-home.png">
  <meta property="article:modified_time" content="{updated.isoformat()}">
  <meta name="twitter:card" content="summary_large_image">
  <link rel="stylesheet" href="/site.css">
  <script type="application/ld+json">
{graph}
  </script>
</head>
<body>
  <header class="top">
    <div class="wrap">
      <a class="brand" href="/"><img src="/icons/icon.svg" alt="">Checkpoint Tonight</a>
      <nav class="nav">
        <a class="hide-sm" href="/dui-checkpoints/">By state</a>
        <a class="hide-sm" href="/#how">How it works</a>
        <a class="hide-sm" href="/#pricing">Pricing</a>
        <a class="btn btn-small btn-primary" href="/get/">Try it free</a>
      </nav>
    </div>
  </header>
  <main class="page">
{body}
  </main>
  <footer class="footer">
    <div class="wrap">
      <p>© {updated.year} Checkpoint Tonight. Shows only checkpoints announced by law enforcement. Always drive sober.</p>
      <nav>
        <a href="/dui-checkpoints/">Checkpoints by state</a>
        <a href="/#pricing">Pricing</a>
        <a href="/privacy.html">Privacy</a>
        <a href="/support.html">Support</a>
      </nav>
    </div>
  </footer>
</body>
</html>
"""


def faq_block(faqs: list[tuple[str, str]]) -> tuple[str, dict]:
    items = "\n".join(f"      <details><summary>{html.escape(q)}</summary><p>{html.escape(a)}</p></details>"
                      for q, a in faqs)
    schema = {"@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faqs]}
    return f'    <div class="faq">\n{items}\n    </div>', schema


def breadcrumbs(*crumbs: tuple[str, str]) -> dict:
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": name, "item": SITE + path}
        for i, (name, path) in enumerate(crumbs)]}


RIDE = """    <div class="ride">
      <div>
        <h2>Been drinking? Don't drive.</h2>
        <p class="muted">Get a safe ride home instead.</p>
      </div>
      <div class="cta-row">
        <a class="btn btn-green" href="https://m.uber.com/ul/" rel="noopener">Ride with Uber</a>
        <a class="btn btn-secondary" href="https://ride.lyft.com/" rel="noopener">Ride with Lyft</a>
      </div>
    </div>"""


def state_page(code: str, starts: list[datetime], by_state: dict[str, list[datetime]],
               updated: datetime) -> str:
    name = STATES[code]
    n = len(starts)
    noun = "checkpoint" if n == 1 else "checkpoints"
    path = state_url(code)
    stamp = f"{updated:%B} {updated.day}, {updated:%Y} at {updated:%H:%M} UTC"
    banned = code in NO_CHECKPOINTS

    if banned:
        answer = (f"Police in {name} don't conduct sobriety checkpoints. {name} is one of "
                  f"{len(NO_CHECKPOINTS)} states where DUI checkpoints are prohibited or not used, so there "
                  "are none to announce. Officers still enforce DUI laws with regular and holiday patrols.")
        weekend = (f"No. {name} doesn't use sobriety checkpoints, so none are announced. "
                   "Police still run DUI patrols, especially on holiday weekends.")
        legal = (f"Sobriety checkpoints are prohibited or not used in {name}. The U.S. Supreme Court allowed "
                 "them nationwide in 1990 (Michigan Dept. of State Police v. Sitz), but each state decides "
                 f"whether to use them, and {name} does not.")
        title = f"Are There DUI Checkpoints in {name}? | Checkpoint Tonight"
        description = (f"{name} doesn't conduct sobriety checkpoints. See which states do, and how many DUI "
                       "checkpoints police have announced this week.")
    else:
        if n:
            first = min(starts)
            answer = (f"Police have announced {n} DUI {noun} in {name} for the next two weeks. "
                      f"The next one starts {day_label(first)}. Exact locations and times are in the "
                      "Checkpoint Tonight app.")
            weekend = (f"Yes. {n} {noun} {'is' if n == 1 else 'are'} announced in {name} for the next two weeks, "
                       f"starting {day_label(first)}. The app shows where and when, and alerts you nearby.")
        else:
            answer = (f"No DUI checkpoints are announced in {name} for the next two weeks yet. Police usually "
                      "announce them a few days ahead, often before holiday weekends. The app alerts you "
                      "as soon as one near you is announced.")
            weekend = (f"None are announced in {name} for the next two weeks yet. Police usually announce "
                       "checkpoints a few days ahead, so check back, or get an alert in the app.")
        judge = " Each one needs a judge's approval before it can be held." if code in NEEDS_JUDGE else ""
        legal = (f"Yes. Sobriety checkpoints are allowed in {name}.{judge} The U.S. Supreme Court ruled in 1990 "
                 "(Michigan Dept. of State Police v. Sitz) that they don't violate the Fourth Amendment.")
        title = f"DUI Checkpoints in {name} This Week | Checkpoint Tonight"
        count_text = f"{n} announced for the next two weeks" if n else "none announced yet this week"
        description = (f"DUI and sobriety checkpoints in {name}: {count_text}. Only official police "
                       "announcements, updated four times a day. Get alerts in the Checkpoint Tonight app.")

    faqs = [
        (f"Are there DUI checkpoints in {name} this weekend?", weekend),
        (f"Are DUI checkpoints legal in {name}?", legal),
        (f"Where can I find {name} DUI checkpoint locations?",
         f"Checkpoint Tonight lists every DUI checkpoint police have announced in {name}, with the location, "
         "time and a link to the official announcement, and alerts you when one is near you."
         if not banned else
         f"{name} doesn't hold sobriety checkpoints. If you drive in other states, Checkpoint Tonight shows "
         "the checkpoints police have announced there."),
        ("Does Checkpoint Tonight include checkpoints reported by drivers?",
         "No. It only lists checkpoints announced by law enforcement: police departments, sheriffs, state "
         "police and highway patrols. Every checkpoint links to its official announcement."),
    ]
    faq_html, faq_schema = faq_block(faqs)

    others = sorted((c for c in by_state if c != code), key=lambda c: (-len(by_state[c]), STATES[c]))
    other_links = "".join(f'<li><a href="{state_url(c)}">{html.escape(STATES[c])}</a> '
                          f'<span class="muted">{len(by_state[c])} announced</span></li>' for c in others[:8])
    others_html = (f"""    <h2>Other states with checkpoints announced</h2>
    <ul class="state-links">{other_links}</ul>
""" if other_links else "")

    if banned:
        cta = """    <div class="teaser">
      <p>Driving out of state? The app shows checkpoints police have announced in every state that holds them.</p>
      <a class="btn btn-primary" href="/get/">Try it free for 7 days</a>
    </div>"""
    else:
        count_line = (f'<p class="teaser-count"><strong>{n}</strong> {noun} announced in {html.escape(name)} '
                      "for the next two weeks</p>" if n else
                      f'<p class="teaser-count">None announced in {html.escape(name)} yet</p>')
        cta = f"""    <div class="teaser">
      {count_line}
      <p class="muted">See exactly where and when, and get an alert before one starts near you.</p>
      <a class="btn btn-primary" href="/get/">Try it free for 7 days</a>
    </div>"""

    how = "" if banned else f"""    <h2>How {html.escape(name)} checkpoints are announced</h2>
    <p>Police departments, sheriffs and state police usually publish the date and time a few days ahead, in a
    press release or on social media, and sometimes reveal the exact spot on the day. Checkpoint Tonight checks
    for new announcements four times a day, maps them and links each one to its source.</p>
"""

    body = f"""    <nav class="crumbs"><a href="/">Home</a> › <a href="/dui-checkpoints/">By state</a> › {html.escape(name)}</nav>
    <h1>DUI checkpoints in {html.escape(name)}</h1>
    <p class="answer">{html.escape(answer)}</p>
{cta}
    <p class="updated">Updated {stamp}.</p>
    <h2>Are DUI checkpoints legal in {html.escape(name)}?</h2>
    <p>{html.escape(legal)}</p>
{how}    <h2>Questions</h2>
{faq_html}
{others_html}    <p><a href="/dui-checkpoints/">See all 50 states and Washington, D.C.</a></p>
{RIDE}
    <p class="small-print">Checkpoint status by state from <a href="{STATUS_SOURCE[0]}" rel="noopener">{STATUS_SOURCE[1]}</a>. Laws change; this isn't legal advice.</p>"""

    schema = [
        {"@type": "WebPage", "name": title, "url": SITE + path, "description": description,
         "dateModified": updated.isoformat(), "inLanguage": "en-US",
         "about": {"@type": "State", "name": name},
         "isPartOf": {"@type": "WebSite", "name": "Checkpoint Tonight", "url": SITE + "/"}},
        breadcrumbs(("Home", "/"), ("DUI checkpoints by state", "/dui-checkpoints/"), (name, path)),
        faq_schema,
    ]
    return page_shell(path=path, title=title, description=description, body=body, schema=schema,
                      updated=updated)


def hub_page(by_state: dict[str, list[datetime]], updated: datetime) -> str:
    total = sum(len(v) for v in by_state.values())
    allowed = [c for c in STATES if c not in NO_CHECKPOINTS]
    path = "/dui-checkpoints/"
    title = "DUI Checkpoints by State This Week | Checkpoint Tonight"
    description = (f"DUI checkpoints announced by police in every state, updated four times a day. Sobriety "
                   f"checkpoints are used in {len(allowed) - 1} states and Washington, D.C.; "
                   f"{len(NO_CHECKPOINTS)} states don't use them.")
    if total:
        answer = (f"Police have announced {total} DUI {'checkpoint' if total == 1 else 'checkpoints'} in "
                  f"{len(by_state)} {'state' if len(by_state) == 1 else 'states'} for the next two weeks. ")
    else:
        answer = "No DUI checkpoints are announced for the next two weeks yet. "
    banned_names = ", ".join(STATES[c] for c in sorted(NO_CHECKPOINTS, key=lambda c: STATES[c]))
    answer += (f"Sobriety checkpoints are allowed in {len(allowed) - 1} states and Washington, D.C. "
               f"The {len(NO_CHECKPOINTS)} states that prohibit or don't use them are {banned_names}.")

    rows = []
    for code in sorted(STATES, key=lambda c: STATES[c]):
        n = len(by_state.get(code, []))
        if code in NO_CHECKPOINTS:
            status, count = "Not used", "–"
        else:
            status = "Allowed, with a judge's approval" if code in NEEDS_JUDGE else "Allowed"
            count = str(n)
        rows.append(f'      <tr><td><a href="{state_url(code)}">{html.escape(STATES[code])}</a></td>'
                    f"<td>{status}</td><td>{count}</td></tr>")
    table = ('    <table class="states">\n      <thead><tr><th>State</th><th>Sobriety checkpoints</th>'
             "<th>Announced, next 2 weeks</th></tr></thead>\n      <tbody>\n" + "\n".join(rows) +
             "\n      </tbody>\n    </table>")

    faqs = [
        ("Which states don't have DUI checkpoints?",
         f"{len(NO_CHECKPOINTS)} states prohibit or don't use sobriety checkpoints: {banned_names}. "
         "Every other state and Washington, D.C. allows them."),
        ("Are DUI checkpoints legal?",
         "Yes, under federal law. The U.S. Supreme Court ruled in 1990 (Michigan Dept. of State Police v. Sitz) "
         "that sobriety checkpoints don't violate the Fourth Amendment. Each state then decides whether to use "
         "them, and some require a judge's approval for each one."),
        ("How do I find DUI checkpoints near me?",
         "Police often announce checkpoints a few days ahead in press releases and on social media. Checkpoint "
         "Tonight collects those announcements four times a day, shows the ones near you on a map and alerts you "
         "before one starts."),
        ("When are DUI checkpoints most common?",
         "Police hold more checkpoints on weekend nights and around holidays such as New Year's Eve, the Fourth "
         "of July, Labor Day and Memorial Day, often as part of national 'Drive Sober or Get Pulled Over' "
         "campaigns."),
    ]
    faq_html, faq_schema = faq_block(faqs)
    stamp = f"{updated:%B} {updated.day}, {updated:%Y} at {updated:%H:%M} UTC"
    body = f"""    <nav class="crumbs"><a href="/">Home</a> › By state</nav>
    <h1>DUI checkpoints by state</h1>
    <p class="answer">{html.escape(answer)}</p>
    <div class="teaser">
      <p class="muted">See exactly where and when each one is, and get an alert before one starts near you.</p>
      <a class="btn btn-primary" href="/get/">Try it free for 7 days</a>
    </div>
    <p class="updated">Updated {stamp}.</p>
{table}
    <h2>Questions</h2>
{faq_html}
{RIDE}
    <p class="small-print">Checkpoint status by state from <a href="{STATUS_SOURCE[0]}" rel="noopener">{STATUS_SOURCE[1]}</a>. Laws change; this isn't legal advice.</p>"""
    schema = [
        {"@type": "CollectionPage", "name": title, "url": SITE + path, "description": description,
         "dateModified": updated.isoformat(), "inLanguage": "en-US",
         "isPartOf": {"@type": "WebSite", "name": "Checkpoint Tonight", "url": SITE + "/"}},
        breadcrumbs(("Home", "/"), ("DUI checkpoints by state", path)),
        faq_schema,
    ]
    return page_shell(path=path, title=title, description=description, body=body, schema=schema,
                      updated=updated)


def write_state_pages(checkpoints: list[dict], now: datetime, updated: datetime) -> list[str]:
    """Writes the hub and all state pages. Returns their URL paths for the sitemap."""
    by_state = upcoming_by_state(checkpoints, now)
    base = ROOT / "dui-checkpoints"
    base.mkdir(exist_ok=True)
    (base / "index.html").write_text(hub_page(by_state, updated))
    paths = ["/dui-checkpoints/"]
    for code in STATES:
        folder = base / slug(code)
        folder.mkdir(exist_ok=True)
        (folder / "index.html").write_text(state_page(code, by_state.get(code, []), by_state, updated))
        paths.append(state_url(code))
    return paths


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

    state_paths = write_state_pages(feed.get("checkpoints", []), now, updated_dt)

    lastmod = updated_dt.date().isoformat()
    urls = [("/", "daily", "1.0")]
    urls += [(path, "daily", "0.8" if path == "/dui-checkpoints/" else "0.6") for path in state_paths]
    urls += [("/support.html", "monthly", "0.3"), ("/privacy.html", "yearly", "0.2")]
    sitemap = ['<?xml version="1.0" encoding="UTF-8"?>',
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for path, freq, priority in urls:
        sitemap.append(f"  <url><loc>{SITE}{path}</loc><lastmod>{lastmod}</lastmod>"
                       f"<changefreq>{freq}</changefreq><priority>{priority}</priority></url>")
    sitemap.append("</urlset>")
    (ROOT / "sitemap.xml").write_text("\n".join(sitemap) + "\n")
    shown = sum(int(n) for n in re.findall(r"<strong>(\d+)</strong></li>", listing))
    print(f"index.html: teaser shows {shown} checkpoint(s) · {len(state_paths)} state pages · "
          f"sitemap.xml lastmod {lastmod}")


if __name__ == "__main__":
    main()
