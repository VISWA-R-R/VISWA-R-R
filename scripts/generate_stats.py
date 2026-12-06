#!/usr/bin/env python3
"""
Generates four SVGs for the profile README from REAL GitHub data:

  assets/github-streak.svg              total / current streak / longest streak
  assets/github-contribution-graph.svg  MONTHLY report (current calendar month,
                                        day 1 -> last day, one point per day)
  assets/github-stats-card.svg          animated stats card (stars, commits, PRs...)
  assets/github-languages.svg           animated top-languages donut

Auth: uses the first token found in GH_PAT, GH_TOKEN, GITHUB_TOKEN.

Local testing (no network / no token needed):
  python scripts/generate_stats.py --demo
  python scripts/generate_stats.py --demo --month=2026-08     # any past month
"""

import calendar
import datetime as dt
import html
import json
import math
import os
import random
import re
import sys
import urllib.error
import urllib.request

USERNAME = "VISWA-R-R"
OUT_DIR = "assets"
STREAK_FILE = os.path.join(OUT_DIR, "github-streak.svg")
GRAPH_FILE = os.path.join(OUT_DIR, "github-contribution-graph.svg")
STATS_FILE = os.path.join(OUT_DIR, "github-stats-card.svg")
LANGS_FILE = os.path.join(OUT_DIR, "github-languages.svg")

API = "https://api.github.com/graphql"
FONT = "'Segoe UI', Ubuntu, 'Helvetica Neue', Arial, sans-serif"


# ----------------------------------------------------------------------------
# GitHub API
# ----------------------------------------------------------------------------
def get_token():
    for name in ("GH_PAT", "GH_TOKEN", "GITHUB_TOKEN"):
        value = os.environ.get(name, "").strip()
        if value:
            return value
    sys.exit("ERROR: no token found. Set GH_PAT (recommended), GH_TOKEN or GITHUB_TOKEN.")


def graphql(token, query, variables):
    body = json.dumps({"query": query, "variables": variables}).encode()
    req = urllib.request.Request(
        API,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "profile-stats-generator",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = json.loads(resp.read().decode())
    except urllib.error.HTTPError as err:
        detail = err.read().decode(errors="replace")
        sys.exit(f"ERROR: GitHub API returned HTTP {err.code}: {detail}")
    except urllib.error.URLError as err:
        sys.exit(f"ERROR: could not reach GitHub: {err}")
    if result.get("errors"):
        sys.exit("ERROR: GitHub GraphQL error: " + json.dumps(result["errors"]))
    return result["data"]


def fetch_all_days(token, now):
    """Return {date: contribution_count} for every day since the account was created."""
    data = graphql(token, "query($l:String!){user(login:$l){createdAt}}", {"l": USERNAME})
    if not data.get("user"):
        sys.exit(f"ERROR: user '{USERNAME}' not found.")
    created = dt.datetime.fromisoformat(data["user"]["createdAt"].replace("Z", "+00:00"))

    query = """
    query($l:String!,$from:DateTime!,$to:DateTime!){
      user(login:$l){
        contributionsCollection(from:$from,to:$to){
          contributionCalendar{
            weeks{contributionDays{date contributionCount}}
          }
        }
      }
    }"""
    counts = {}
    for year in range(created.year, now.year + 1):
        start = max(created, dt.datetime(year, 1, 1, tzinfo=dt.timezone.utc))
        end = min(dt.datetime(year, 12, 31, 23, 59, 59, tzinfo=dt.timezone.utc), now)
        if start >= end:
            continue
        res = graphql(
            token,
            query,
            {
                "l": USERNAME,
                "from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "to": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        )
        cal = res["user"]["contributionsCollection"]["contributionCalendar"]
        for week in cal["weeks"]:
            for day in week["contributionDays"]:
                d = dt.date.fromisoformat(day["date"])
                # The calendar pads partial weeks with zero-days that belong to the
                # neighbouring year. Ignore anything outside the queried range so
                # those padding zeros can never overwrite real data (or break streaks).
                if start.date() <= d <= end.date():
                    counts[d] = max(counts.get(d, 0), day["contributionCount"])
    return counts


def demo_days(today):
    random.seed(7)
    counts = {}
    d = today - dt.timedelta(days=500)
    while d <= today:
        counts[d] = random.choice([0, 0, 1, 2, 3, 5, 8, 12, 17])
        d += dt.timedelta(days=1)
    return counts


# ----------------------------------------------------------------------------
# Calculations
# ----------------------------------------------------------------------------
def compute_stats(counts, today):
    first = min(counts) if counts else today
    days, d = [], first
    while d <= today:
        days.append((d, counts.get(d, 0)))
        d += dt.timedelta(days=1)

    total = sum(c for _, c in days)

    best_len, best_start, best_end = 0, None, None
    run_len, run_start = 0, None
    for d, c in days:
        if c > 0:
            if run_len == 0:
                run_start = d
            run_len += 1
            if run_len > best_len:
                best_len, best_start, best_end = run_len, run_start, d
        else:
            run_len = 0

    # Current streak: today may still be empty, so fall back to yesterday
    cur_len, cur_start = 0, None
    check = today if counts.get(today, 0) > 0 else today - dt.timedelta(days=1)
    cur_end = check
    while counts.get(check, 0) > 0:
        cur_len += 1
        cur_start = check
        check -= dt.timedelta(days=1)
    if cur_len == 0:
        cur_start = cur_end = None

    return {
        "total": total,
        "since": first,
        "current": (cur_len, cur_start, cur_end),
        "longest": (best_len, best_start, best_end),
    }


def short_date(d):
    return f"{d.day} {d.strftime('%b')}"


def fmt_range(start, end):
    if not start or not end:
        return "No active streak"
    if start == end:
        return f"{short_date(start)}, {start.year}"
    a = f"{short_date(start)}, {start.year}" if start.year != end.year else short_date(start)
    return f"{a} - {short_date(end)}, {end.year}"


# ----------------------------------------------------------------------------
# SVG: streak card
# ----------------------------------------------------------------------------
def build_streak_svg(stats, updated):
    W, H = 850, 250
    total = stats["total"]
    cur_len, cur_s, cur_e = stats["current"]
    best_len, best_s, best_e = stats["longest"]

    ratio = 1.0 if best_len == 0 else min(1.0, cur_len / best_len)
    radius = 52
    circ = 2 * math.pi * radius
    dash = circ * ratio
    since = f"Since {stats['since'].strftime('%b %Y')}"

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="GitHub streak statistics">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#1b1233"/>
      <stop offset="1" stop-color="#0d1117"/>
    </linearGradient>
    <linearGradient id="ring" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#a78bfa"/>
      <stop offset="1" stop-color="#58a6ff"/>
    </linearGradient>
    <linearGradient id="flame" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#fbbf24"/>
      <stop offset="1" stop-color="#f97316"/>
    </linearGradient>
  </defs>
  <style>
    text {{ font-family: {FONT}; }}
    .big {{ font-size: 44px; font-weight: 700; fill: #ffffff; }}
    .label {{ font-size: 15px; font-weight: 600; fill: #a78bfa; letter-spacing: 1px; }}
    .sub {{ font-size: 12.5px; fill: #8b949e; }}
    .ring {{ animation: draw 1.6s ease-out forwards; }}
    @keyframes draw {{ from {{ stroke-dasharray: 0 {circ:.1f}; }} }}
    .flame {{ animation: pulse 2s ease-in-out infinite; transform-origin: 425px 62px; }}
    @keyframes pulse {{ 0%,100% {{ transform: scale(1); }} 50% {{ transform: scale(1.12); }} }}
  </style>

  <rect x="1" y="1" width="{W-2}" height="{H-2}" rx="18" fill="url(#bg)" stroke="#30363d" stroke-width="2"/>

  <line x1="283" y1="40" x2="283" y2="200" stroke="#30363d" stroke-width="1.5"/>
  <line x1="567" y1="40" x2="567" y2="200" stroke="#30363d" stroke-width="1.5"/>

  <text x="141" y="108" text-anchor="middle" class="big">{total:,}</text>
  <text x="141" y="140" text-anchor="middle" class="label">TOTAL CONTRIBUTIONS</text>
  <text x="141" y="164" text-anchor="middle" class="sub">{html.escape(since)}</text>

  <circle cx="425" cy="112" r="{radius}" fill="none" stroke="#21262d" stroke-width="8"/>
  <circle class="ring" cx="425" cy="112" r="{radius}" fill="none" stroke="url(#ring)" stroke-width="8"
          stroke-linecap="round" stroke-dasharray="{dash:.1f} {circ:.1f}" transform="rotate(-90 425 112)"/>
  <g class="flame">
    <path transform="translate(425,62) scale(0.8)" fill="url(#flame)"
          d="M0,-14 C7,-6 13,-1 13,7 C13,14 7,19 0,19 C-7,19 -13,14 -13,7 C-13,1 -8,-3 -5,-10 C-3,-6 -1,-7 0,-14 Z"/>
  </g>
  <text x="425" y="124" text-anchor="middle" class="big" style="font-size:40px">{cur_len}</text>
  <text x="425" y="188" text-anchor="middle" class="label" style="fill:#f97316">CURRENT STREAK</text>
  <text x="425" y="208" text-anchor="middle" class="sub">{html.escape(fmt_range(cur_s, cur_e))}</text>

  <text x="709" y="108" text-anchor="middle" class="big">{best_len}</text>
  <text x="709" y="140" text-anchor="middle" class="label">LONGEST STREAK</text>
  <text x="709" y="164" text-anchor="middle" class="sub">{html.escape(fmt_range(best_s, best_e))}</text>

  <text x="425" y="238" text-anchor="middle" class="sub" style="font-size:11px;fill:#6e7681">@{html.escape(USERNAME)} · updated {html.escape(updated)} UTC</text>
</svg>
"""



# ----------------------------------------------------------------------------
# Profile data (stars, commits, PRs, issues, languages)
# ----------------------------------------------------------------------------
def fetch_profile(token, now):
    q = """
    query($l:String!,$after:String){
      user(login:$l){
        repositories(first:100, after:$after, ownerAffiliations:OWNER, isFork:false, privacy:PUBLIC){
          pageInfo{hasNextPage endCursor}
          nodes{stargazerCount primaryLanguage{name color}}
        }
        pullRequests{totalCount}
        issues{totalCount}
        repositoriesContributedTo(first:1, contributionTypes:[COMMIT,PULL_REQUEST,ISSUE,PULL_REQUEST_REVIEW]){totalCount}
      }
    }"""
    stars, repos, prs, issues, contrib = 0, 0, 0, 0, 0
    langs, colors = {}, {}
    after, first_page = None, True
    while True:
        user = graphql(token, q, {"l": USERNAME, "after": after})["user"]
        if first_page:
            prs = user["pullRequests"]["totalCount"]
            issues = user["issues"]["totalCount"]
            contrib = user["repositoriesContributedTo"]["totalCount"]
            first_page = False
        for repo in user["repositories"]["nodes"]:
            repos += 1
            stars += repo["stargazerCount"]
            lang = repo["primaryLanguage"]
            if lang:
                langs[lang["name"]] = langs.get(lang["name"], 0) + 1
                colors[lang["name"]] = lang["color"] or "#8b949e"
        info = user["repositories"]["pageInfo"]
        if not info["hasNextPage"]:
            break
        after = info["endCursor"]

    # all-time commits = sum of every year since the account was created
    created = graphql(token, "query($l:String!){user(login:$l){createdAt}}", {"l": USERNAME})["user"]["createdAt"]
    created = dt.datetime.fromisoformat(created.replace("Z", "+00:00"))
    cq = """query($l:String!,$from:DateTime!,$to:DateTime!){
      user(login:$l){contributionsCollection(from:$from,to:$to){totalCommitContributions}}}"""
    commits = 0
    for year in range(created.year, now.year + 1):
        start = max(created, dt.datetime(year, 1, 1, tzinfo=dt.timezone.utc))
        end = min(dt.datetime(year, 12, 31, 23, 59, 59, tzinfo=dt.timezone.utc), now)
        if start >= end:
            continue
        res = graphql(token, cq, {"l": USERNAME,
                                  "from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                  "to": end.strftime("%Y-%m-%dT%H:%M:%SZ")})
        commits += res["user"]["contributionsCollection"]["totalCommitContributions"]

    top = sorted(langs.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
    return {
        "stars": stars, "commits": commits, "prs": prs, "issues": issues,
        "contrib": contrib, "repos": repos,
        "langs": [(n, c, colors[n]) for n, c in top],
    }


def demo_profile():
    return {
        "stars": 56, "commits": 545, "prs": 12, "issues": 1, "contrib": 16, "repos": 24,
        "langs": [("Java", 12, "#b07219"), ("JavaScript", 6, "#f1e05a"), ("TypeScript", 2, "#3178c6"),
                  ("CSS", 2, "#663399"), ("Python", 2, "#3572A5")],
    }


# ----------------------------------------------------------------------------
# Shared card pieces
# ----------------------------------------------------------------------------
def card_defs(W, H):
    return f"""<defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#1b1233"/>
      <stop offset="1" stop-color="#0d1117"/>
    </linearGradient>
    <linearGradient id="ring" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#a78bfa"/>
      <stop offset="1" stop-color="#58a6ff"/>
    </linearGradient>
    <filter id="blur" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="28"/></filter>
    <clipPath id="clip"><rect x="1" y="1" width="{W-2}" height="{H-2}" rx="18"/></clipPath>
  </defs>"""


def card_background(W, H):
    return f"""<rect x="1" y="1" width="{W-2}" height="{H-2}" rx="18" fill="url(#bg)"/>
  <g clip-path="url(#clip)">
    <circle class="orb1" cx="{W-70}" cy="40" r="80" fill="#a78bfa" opacity="0.16" filter="url(#blur)"/>
    <circle class="orb2" cx="60" cy="{H-30}" r="80" fill="#58a6ff" opacity="0.12" filter="url(#blur)"/>
  </g>
  <rect x="1" y="1" width="{W-2}" height="{H-2}" rx="18" fill="none" stroke="#30363d" stroke-width="2"/>"""


CARD_CSS = """
    text { font-family: %s; }
    .title { font-size: 22px; font-weight: 700; fill: #ffffff; }
    .sub { font-size: 12.5px; fill: #8b949e; }
    .orb1 { animation: drift1 9s ease-in-out infinite alternate; }
    .orb2 { animation: drift2 11s ease-in-out infinite alternate; }
    @keyframes drift1 { to { transform: translate(-40px, 30px); } }
    @keyframes drift2 { to { transform: translate(50px, -25px); } }
""" % FONT


def icon(kind, colour):
    st = f'fill="none" stroke="{colour}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"'
    if kind == "star":
        return f'<path fill="{colour}" d="M0,-8 L2.4,-2.6 L8.2,-2.2 L3.8,1.6 L5.2,7.4 L0,4.3 L-5.2,7.4 L-3.8,1.6 L-8.2,-2.2 L-2.4,-2.6 Z"/>'
    if kind == "commit":
        return f'<circle r="4" {st}/><path d="M-9,0 H-4 M4,0 H9" {st}/>'
    if kind == "pr":
        return (f'<circle cx="-4" cy="-5.5" r="2.3" {st}/><circle cx="-4" cy="5.5" r="2.3" {st}/>'
                f'<circle cx="5" cy="5.5" r="2.3" {st}/><path d="M-4,-3.2 V3.2 M5,3.2 V-4 H2 M4,-6.5 L5,-4 L6.5,-6" {st}/>')
    if kind == "issue":
        return f'<circle r="7.5" {st}/><path d="M0,-3.5 V1.5" {st}/><circle cy="4.3" r="0.9" fill="{colour}" stroke="none"/>'
    return f'<rect x="-6" y="-8" width="12" height="16" rx="2.2" {st}/><path d="M-6,3 H6 M-2.5,6 H2.5" {st}/>'


# ----------------------------------------------------------------------------
# SVG: animated stats card
# ----------------------------------------------------------------------------
def build_stats_card(p, updated):
    W, H = 600, 320
    score = p["commits"] + 5 * p["stars"] + 3 * p["prs"] + 2 * p["issues"] + 2 * p["contrib"]
    level = int(math.sqrt(score))
    lo, hi = level ** 2, (level + 1) ** 2
    progress = (score - lo) / (hi - lo)
    r = 58
    circ = 2 * math.pi * r
    cx, cy = 105, 178

    rows = [
        ("Total Stars", p["stars"], "#fbbf24", "star"),
        ("Total Commits", p["commits"], "#a78bfa", "commit"),
        ("Pull Requests", p["prs"], "#58a6ff", "pr"),
        ("Issues Opened", p["issues"], "#f97316", "issue"),
        ("Contributed To", p["contrib"], "#3fb950", "repo"),
    ]
    row_svg = []
    for i, (label, value, colour, kind) in enumerate(rows):
        y = 84 + i * 44
        row_svg.append(f"""<g class="row" style="animation-delay:{0.15 + i * 0.12:.2f}s">
    <rect x="215" y="{y}" width="365" height="36" rx="10" fill="#161b22" stroke="#30363d"/>
    <rect x="215" y="{y}" width="4" height="36" rx="2" fill="{colour}"/>
    <circle cx="244" cy="{y+18}" r="14" fill="{colour}" opacity="0.14"/>
    <g transform="translate(244,{y+18})">{icon(kind, colour)}</g>
    <text x="272" y="{y+23}" class="lbl">{label}</text>
    <text x="563" y="{y+24}" text-anchor="end" class="val" style="fill:{colour}">{value:,}</text>
  </g>""")

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="GitHub stats for {html.escape(USERNAME)}">
  {card_defs(W, H)}
  <style>{CARD_CSS}
    .lbl {{ font-size: 14px; fill: #c9d1d9; }}
    .val {{ font-size: 18px; font-weight: 700; }}
    .big {{ font-size: 38px; font-weight: 800; fill: #ffffff; }}
    .tiny {{ font-size: 10.5px; font-weight: 700; fill: #a78bfa; letter-spacing: 2px; }}
    .row {{ opacity: 0; animation: slide .6s ease-out forwards; }}
    @keyframes slide {{ from {{ opacity: 0; transform: translateX(22px); }} to {{ opacity: 1; transform: none; }} }}
    .prog {{ animation: fill 1.6s ease-out forwards; }}
    @keyframes fill {{ from {{ stroke-dasharray: 0 {circ:.1f}; }} }}
    .pop {{ animation: pop 2.4s ease-in-out infinite; transform-origin: {cx}px {cy}px; }}
    @keyframes pop {{ 0%,100% {{ transform: scale(1); }} 50% {{ transform: scale(1.04); }} }}
  </style>
  {card_background(W, H)}

  <text x="30" y="44" class="title">Developer Stats</text>
  <text x="30" y="64" class="sub">@{html.escape(USERNAME)} · all time</text>

  <circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#21262d" stroke-width="10"/>
  <circle class="prog" cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="url(#ring)" stroke-width="10" stroke-linecap="round"
          stroke-dasharray="{circ*progress:.1f} {circ:.1f}" transform="rotate(-90 {cx} {cy})"/>
  <g class="pop">
    <text x="{cx}" y="{cy-18}" text-anchor="middle" class="tiny">LEVEL</text>
    <text x="{cx}" y="{cy+16}" text-anchor="middle" class="big">{level}</text>
  </g>
  <text x="{cx}" y="{cy+r+30}" text-anchor="middle" class="sub">{score:,} XP · {int(progress*100)}% to next</text>

  {chr(10).join(row_svg)}

  <text x="{W-30}" y="{H-12}" text-anchor="end" class="sub" style="font-size:10.5px;fill:#6e7681">updated {html.escape(updated)} UTC</text>
</svg>
"""


# ----------------------------------------------------------------------------
# SVG: animated languages donut
# ----------------------------------------------------------------------------
def build_languages_card(p, updated):
    W, H = 600, 320
    langs = p["langs"] or [("No data yet", 1, "#484f58")]
    total = sum(c for _, c, _ in langs)
    cx, cy, r, sw = 140, 182, 66, 28
    circ = 2 * math.pi * r

    segs, cum = [], 0.0
    for i, (name, count, colour) in enumerate(langs):
        frac = count / total
        length = frac * circ
        gap = 3 if len(langs) > 1 else 0
        dash = max(length - gap, 0.5)
        segs.append(
            f'<circle class="seg" style="animation-delay:{i*0.18:.2f}s" cx="{cx}" cy="{cy}" r="{r}" fill="none" '
            f'stroke="{colour}" stroke-width="{sw}" stroke-dasharray="{dash:.2f} {circ-dash:.2f}" '
            f'stroke-dashoffset="{-cum*circ:.2f}" transform="rotate(-90 {cx} {cy})"><title>{html.escape(name)}</title></circle>'
        )
        cum += frac

    rows = []
    for i, (name, count, colour) in enumerate(langs):
        y = 94 + i * 44
        pct = count / total * 100
        rows.append(f"""<g class="row" style="animation-delay:{0.2 + i * 0.12:.2f}s">
    <circle cx="298" cy="{y-5}" r="6" fill="{colour}"/>
    <text x="313" y="{y}" class="lbl">{html.escape(name)}</text>
    <text x="570" y="{y}" text-anchor="end" class="pct" style="fill:{colour}">{pct:.0f}%</text>
    <rect x="298" y="{y+11}" width="272" height="8" rx="4" fill="#21262d"/>
    <rect class="bar" style="animation-delay:{0.4 + i * 0.12:.2f}s" x="298" y="{y+11}" width="{272*pct/100:.1f}" height="8" rx="4" fill="{colour}"/>
  </g>""")

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="Top languages for {html.escape(USERNAME)}">
  {card_defs(W, H)}
  <style>{CARD_CSS}
    .lbl {{ font-size: 14px; fill: #c9d1d9; }}
    .pct {{ font-size: 14px; font-weight: 700; }}
    .big {{ font-size: 34px; font-weight: 800; fill: #ffffff; }}
    .tiny {{ font-size: 10.5px; font-weight: 700; fill: #a78bfa; letter-spacing: 2px; }}
    .seg {{ animation: seg 1.2s ease-out both; }}
    @keyframes seg {{ from {{ stroke-dasharray: 0 {circ:.1f}; }} }}
    .row {{ opacity: 0; animation: slide .6s ease-out forwards; }}
    @keyframes slide {{ from {{ opacity: 0; transform: translateX(22px); }} to {{ opacity: 1; transform: none; }} }}
    .bar {{ transform-box: fill-box; transform-origin: left center; animation: grow 1s ease-out both; }}
    @keyframes grow {{ from {{ transform: scaleX(0); }} }}
    .spin {{ transform-origin: {cx}px {cy}px; animation: spin 40s linear infinite; }}
    @keyframes spin {{ to {{ transform: rotate(360deg); }} }}
  </style>
  {card_background(W, H)}

  <text x="30" y="44" class="title">Top Languages</text>
  <text x="30" y="64" class="sub">@{html.escape(USERNAME)} · by repository</text>

  <circle class="spin" cx="{cx}" cy="{cy}" r="{r+sw/2+8}" fill="none" stroke="#30363d" stroke-width="1.2" stroke-dasharray="2 9"/>
  <circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#21262d" stroke-width="{sw}"/>
  {chr(10).join(segs)}
  <text x="{cx}" y="{cy-10}" text-anchor="middle" class="tiny">REPOS</text>
  <text x="{cx}" y="{cy+24}" text-anchor="middle" class="big">{p["repos"]}</text>

  {chr(10).join(rows)}

  <text x="{W-30}" y="{H-12}" text-anchor="end" class="sub" style="font-size:10.5px;fill:#6e7681">updated {html.escape(updated)} UTC</text>
</svg>
"""

# ----------------------------------------------------------------------------
# SVG: MONTHLY contribution report
# ----------------------------------------------------------------------------
def smooth_path(points):
    d = f"M {points[0][0]:.2f} {points[0][1]:.2f}"
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        mx = (x1 + x2) / 2
        d += f" C {mx:.2f} {y1:.2f}, {mx:.2f} {y2:.2f}, {x2:.2f} {y2:.2f}"
    return d


def pick_month(today):
    """Current UTC month by default. Override: --month=YYYY-MM or env GRAPH_MONTH."""
    raw = os.environ.get("GRAPH_MONTH", "").strip()
    for arg in sys.argv[1:]:
        if arg.startswith("--month="):
            raw = arg.split("=", 1)[1].strip()
    if not raw:
        return today.year, today.month
    try:
        y, m = (int(p) for p in raw.split("-"))
        dt.date(y, m, 1)
    except ValueError:
        sys.exit(f"ERROR: bad month '{raw}', use YYYY-MM (example 2026-08).")
    if dt.date(y, m, 1) > today:
        sys.exit(f"ERROR: month {raw} is in the future.")
    return y, m


def build_graph_svg(counts, year, month, today, updated):
    W, H = 1100, 470
    L, R = 70, 40
    T = 200                    # top of the plot area
    base = H - 76              # y of the zero line
    gw, gh = W - L - R, base - T

    n = calendar.monthrange(year, month)[1]          # days in the month
    first = dt.date(year, month, 1)
    through = min(today, dt.date(year, month, n))    # last day that has data
    is_current = through == today
    elapsed = (through - first).days + 1

    days = [first + dt.timedelta(days=i) for i in range(elapsed)]
    values = [counts.get(d, 0) for d in days]

    total = sum(values)
    active = sum(1 for v in values if v > 0)
    peak = max(values)
    peak_i = values.index(peak)
    avg = total / elapsed
    month_name = first.strftime("%B %Y")

    step = max(1, math.ceil(max(peak, 4) / 4))
    ymax = step * 4

    def px(i):
        return L + gw * i / (n - 1)

    def py(v):
        return base - gh * v / ymax

    pts = [(px(i), py(v)) for i, v in enumerate(values)]

    # grid + y labels
    grid = []
    for i in range(5):
        y = base - gh * i / 4
        grid.append(f'<line x1="{L}" y1="{y:.1f}" x2="{W-R}" y2="{y:.1f}" stroke="#30363d" stroke-width="1" stroke-dasharray="4 6" opacity="0.8"/>')
        grid.append(f'<text x="{L-14}" y="{y+4:.1f}" text-anchor="end" class="axis">{step*i}</text>')

    # x labels: every day of the month
    xlabels = []
    for i in range(n):
        d = first + dt.timedelta(days=i)
        cls = "axis today" if (is_current and d == today) else "axis"
        xlabels.append(f'<text x="{px(i):.1f}" y="{base+24}" text-anchor="middle" class="{cls}">{d.day}</text>')

    # line + area (needs 2+ points)
    line_svg = ""
    if len(pts) >= 2:
        line = smooth_path(pts)
        area = f"{line} L {pts[-1][0]:.2f} {base} L {pts[0][0]:.2f} {base} Z"
        line_svg = (
            f'<path class="area" d="{area}" fill="url(#fill)"/>'
            f'<path class="wave" pathLength="1" d="{line}" fill="none" stroke="url(#stroke)" '
            f'stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>'
        )

    # dots (grey when nothing happened that day)
    dots = []
    for i, (x, y) in enumerate(pts):
        v = values[i]
        tip = f"{short_date(days[i])} {days[i].year}: {v} contribution{'s' if v != 1 else ''}"
        colour = "#58a6ff" if v > 0 else "#484f58"
        dots.append(
            f'<circle cx="{x:.2f}" cy="{y:.2f}" r="4.5" fill="#0d1117" stroke="{colour}" stroke-width="2.5">'
            f'<title>{html.escape(tip)}</title></circle>'
        )

    peak_svg = ""
    if peak > 0:
        x, y = pts[peak_i]
        peak_svg = (
            f'<circle cx="{x:.2f}" cy="{y:.2f}" r="9" fill="#a78bfa" opacity="0.28"/>'
            f'<text x="{x:.2f}" y="{y-16:.1f}" text-anchor="middle" class="peak">{peak}</text>'
        )

    # "today" marker + pulsing last point (current month only)
    today_svg = ""
    pulse_css = ""
    if is_current:
        tx, ty = pts[-1]
        today_svg = (
            f'<line x1="{tx:.2f}" y1="{T-6}" x2="{tx:.2f}" y2="{base}" stroke="#a78bfa" stroke-width="1.2" stroke-dasharray="3 5" opacity="0.7"/>'
            f'<text x="{tx:.2f}" y="{base+42}" text-anchor="middle" class="axis today">today</text>'
            f'<circle class="pulse" cx="{tx:.2f}" cy="{ty:.2f}" r="5" fill="#58a6ff"/>'
        )
        pulse_css = (
            f".pulse {{ animation: pulse 1.8s ease-out infinite; transform-origin: {tx:.1f}px {ty:.1f}px; }}\n"
            "    @keyframes pulse { 0% { transform: scale(1); opacity: .6; } 100% { transform: scale(3); opacity: 0; } }"
        )

    if is_current:
        header_sub = f"Today: {today.strftime('%a')} {today.day} {today.strftime('%b')} · day {elapsed} of {n}"
        last_label = "TODAY"
    else:
        header_sub = f"day {elapsed} of {n}"
        last_label = "LAST DAY"
    last_sub = f"{through.strftime('%A')}, {short_date(through)}"

    # stat tiles
    tile_gap = 16
    tile_w = (W - 80 - 3 * tile_gap) / 4
    tiles_data = [
        ("CONTRIBUTIONS", f"{total:,}", f"in {month_name}", "#58a6ff"),
        ("ACTIVE DAYS", f"{active}/{elapsed}", "days with activity", "#3fb950"),
        ("BEST DAY", f"{peak}", short_date(days[peak_i]) if peak > 0 else "no activity yet", "#a78bfa"),
        (last_label, f"{values[-1]}", last_sub, "#f97316"),
    ]
    tiles = []
    for k, (label, value, sub, colour) in enumerate(tiles_data):
        x = 40 + k * (tile_w + tile_gap)
        tiles.append(
            f'<rect x="{x:.1f}" y="86" width="{tile_w:.1f}" height="78" rx="12" fill="#161b22" stroke="#30363d"/>'
            f'<rect x="{x:.1f}" y="86" width="4" height="78" rx="2" fill="{colour}"/>'
            f'<text x="{x+22:.1f}" y="110" class="tlabel">{label}</text>'
            f'<text x="{x+22:.1f}" y="141" class="tvalue" style="fill:{colour}">{html.escape(value)}</text>'
            f'<text x="{x+22:.1f}" y="157" class="sub" style="font-size:11.5px">{html.escape(sub)}</text>'
        )

    nl = "\n  "
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="Monthly GitHub contribution report for {month_name}">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#1b1233"/>
      <stop offset="1" stop-color="#0d1117"/>
    </linearGradient>
    <linearGradient id="stroke" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" stop-color="#a78bfa"/>
      <stop offset="1" stop-color="#58a6ff"/>
    </linearGradient>
    <linearGradient id="fill" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#58a6ff" stop-opacity="0.35"/>
      <stop offset="1" stop-color="#a78bfa" stop-opacity="0"/>
    </linearGradient>
  </defs>
  <style>
    text {{ font-family: {FONT}; }}
    .title {{ font-size: 24px; font-weight: 700; fill: #ffffff; }}
    .sub {{ font-size: 13px; fill: #8b949e; }}
    .axis {{ font-size: 11.5px; fill: #8b949e; }}
    .today {{ fill: #c4b5fd; font-weight: 700; }}
    .peak {{ font-size: 13px; font-weight: 700; fill: #c4b5fd; }}
    .tlabel {{ font-size: 11px; font-weight: 600; fill: #8b949e; letter-spacing: 1.2px; }}
    .tvalue {{ font-size: 30px; font-weight: 700; }}
    .wave {{ stroke-dasharray: 1; stroke-dashoffset: 1; animation: drawline 2.4s ease-out forwards; }}
    @keyframes drawline {{ to {{ stroke-dashoffset: 0; }} }}
    .area {{ opacity: 0; animation: fadein 1.2s ease-out 1.2s forwards; }}
    @keyframes fadein {{ to {{ opacity: 1; }} }}
    {pulse_css}
  </style>

  <rect x="1" y="1" width="{W-2}" height="{H-2}" rx="18" fill="url(#bg)" stroke="#30363d" stroke-width="2"/>

  <text x="40" y="44" class="title">Monthly Contribution Report</text>
  <text x="40" y="66" class="sub">@{html.escape(USERNAME)} · daily GitHub activity</text>
  <text x="{W-40}" y="44" text-anchor="end" class="title" style="font-size:20px;fill:#a78bfa">{html.escape(month_name)}</text>
  <text x="{W-40}" y="66" text-anchor="end" class="sub">{html.escape(header_sub)}</text>

  {nl.join(tiles)}

  {nl.join(grid)}

  {line_svg}
  {''.join(dots)}
  {peak_svg}
  {today_svg}

  {nl.join(xlabels)}

  <circle cx="{L+6}" cy="{H-24}" r="4.5" fill="#0d1117" stroke="#58a6ff" stroke-width="2.5"/>
  <text x="{L+18}" y="{H-20}" class="sub" style="font-size:11.5px">active day</text>
  <circle cx="{L+112}" cy="{H-24}" r="4.5" fill="#0d1117" stroke="#484f58" stroke-width="2.5"/>
  <text x="{L+124}" y="{H-20}" class="sub" style="font-size:11.5px">no contributions</text>
  <text x="{W-40}" y="{H-20}" text-anchor="end" class="sub" style="font-size:11px;fill:#6e7681">updated {html.escape(updated)} UTC</text>
</svg>
"""


# ----------------------------------------------------------------------------
def bust_readme_cache(stamp):
    """Appends ?v=<date> to the generated images in README.md so GitHub/browsers
    never keep showing yesterday's picture. Only touches ./assets/github-*.svg."""
    path = "README.md"
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        text = f.read()
    pattern = re.compile(r"(\./assets/github-[a-z-]+\.svg)(\?v=\d+)?")
    new_text = pattern.sub(lambda m: f"{m.group(1)}?v={stamp}", text)
    if new_text != text:
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(new_text)
        print(f"README image links refreshed (?v={stamp})")


def main():
    demo = "--demo" in sys.argv
    now = dt.datetime.now(dt.timezone.utc)
    today = now.date()
    updated = now.strftime("%d %b %Y")          # date only -> no commit noise all day

    token = None if demo else get_token()
    counts = demo_days(today) if demo else fetch_all_days(token, now)
    year, month = pick_month(today)

    stats = compute_stats(counts, today)

    os.makedirs(OUT_DIR, exist_ok=True)
    with open(STREAK_FILE, "w", encoding="utf-8") as f:
        f.write(build_streak_svg(stats, updated))
    with open(GRAPH_FILE, "w", encoding="utf-8") as f:
        f.write(build_graph_svg(counts, year, month, today, updated))

    # Stats + languages cards. If this part fails, the other SVGs are still saved
    # and the previous cards are simply left as they were.
    try:
        profile = demo_profile() if demo else fetch_profile(token, now)
        with open(STATS_FILE, "w", encoding="utf-8") as f:
            f.write(build_stats_card(profile, updated))
        with open(LANGS_FILE, "w", encoding="utf-8") as f:
            f.write(build_languages_card(profile, updated))
        print(f"Stats card          : {profile['stars']} stars, {profile['commits']} commits, "
              f"{profile['prs']} PRs, {profile['issues']} issues")
    except SystemExit as err:
        print(f"WARNING: stats/languages cards skipped - {err}")

    if not demo:
        bust_readme_cache(now.strftime("%Y%m%d"))

    print(f"Total contributions : {stats['total']}")
    print(f"Current streak      : {stats['current'][0]} days")
    print(f"Longest streak      : {stats['longest'][0]} days")
    print(f"Monthly graph       : {year}-{month:02d}")
    print(f"Wrote SVGs to {OUT_DIR}/")


if __name__ == "__main__":
    main()
