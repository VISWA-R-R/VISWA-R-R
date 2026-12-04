#!/usr/bin/env python3
"""
Generates two SVGs for the profile README, from real GitHub data:

  assets/github-streak.svg              total / current streak / longest streak
  assets/github-contribution-graph.svg  animated wave of the last 30 days

Auth: reads the first token found in GH_PAT, GH_TOKEN, GITHUB_TOKEN.
Test without network:  python scripts/generate_stats.py --demo
"""

import datetime as dt
import html
import json
import math
import os
import random
import sys
import urllib.error
import urllib.request

USERNAME = "VISWA-R-R"
OUT_DIR = "assets"
STREAK_FILE = os.path.join(OUT_DIR, "github-streak.svg")
GRAPH_FILE = os.path.join(OUT_DIR, "github-contribution-graph.svg")
GRAPH_DAYS = 30

API = "https://api.github.com/graphql"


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


def fetch_all_days(token, today):
    """Return {date: count} for every year since the account was created."""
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
    for year in range(created.year, today.year + 1):
        start = max(created, dt.datetime(year, 1, 1, tzinfo=dt.timezone.utc))
        end = min(
            dt.datetime(year, 12, 31, 23, 59, 59, tzinfo=dt.timezone.utc),
            dt.datetime.now(dt.timezone.utc),
        )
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
                counts[dt.date.fromisoformat(day["date"])] = day["contributionCount"]
    return counts


def demo_days(today):
    random.seed(7)
    counts = {}
    d = today - dt.timedelta(days=400)
    while d <= today:
        counts[d] = random.choice([0, 0, 1, 2, 3, 5, 8, 12]) if d < today - dt.timedelta(days=20) \
            else random.choice([1, 2, 3, 4, 6, 9, 14])
        d += dt.timedelta(days=1)
    return counts


# ----------------------------------------------------------------------------
# Calculations
# ----------------------------------------------------------------------------
def compute_stats(counts, today):
    first = min(counts) if counts else today
    days = []
    d = first
    while d <= today:
        days.append((d, counts.get(d, 0)))
        d += dt.timedelta(days=1)

    total = sum(c for _, c in days)

    # Longest streak (with its date range)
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
    cur_len, cur_start, cur_end = 0, None, None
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


def fmt_range(start, end):
    if not start or not end:
        return "No active streak"
    if start == end:
        return start.strftime("%b %d, %Y").replace(" 0", " ")
    same_year = start.year == end.year
    a = start.strftime("%b %d").replace(" 0", " ")
    b = end.strftime("%b %d, %Y").replace(" 0", " ")
    if not same_year:
        a = start.strftime("%b %d, %Y").replace(" 0", " ")
    return f"{a} - {b}"


# ----------------------------------------------------------------------------
# SVG: streak card
# ----------------------------------------------------------------------------
FONT = "'Segoe UI', Ubuntu, 'Helvetica Neue', Arial, sans-serif"


def build_streak_svg(stats, updated):
    W, H = 850, 250
    total = stats["total"]
    cur_len, cur_s, cur_e = stats["current"]
    best_len, best_s, best_e = stats["longest"]

    # ring fills as the current streak approaches the longest one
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

  <!-- Total -->
  <text x="141" y="108" text-anchor="middle" class="big">{total:,}</text>
  <text x="141" y="140" text-anchor="middle" class="label">TOTAL CONTRIBUTIONS</text>
  <text x="141" y="164" text-anchor="middle" class="sub">{html.escape(since)}</text>

  <!-- Current streak -->
  <g transform="translate(0,0)">
    <circle cx="425" cy="112" r="{radius}" fill="none" stroke="#21262d" stroke-width="8"/>
    <circle class="ring" cx="425" cy="112" r="{radius}" fill="none" stroke="url(#ring)" stroke-width="8"
            stroke-linecap="round" stroke-dasharray="{dash:.1f} {circ:.1f}" transform="rotate(-90 425 112)"/>
    <g class="flame">
      <path transform="translate(425,62) scale(0.8)" fill="url(#flame)"
            d="M0,-14 C7,-6 13,-1 13,7 C13,14 7,19 0,19 C-7,19 -13,14 -13,7 C-13,1 -8,-3 -5,-10 C-3,-6 -1,-7 0,-14 Z"/>
    </g>
    <text x="425" y="124" text-anchor="middle" class="big" style="font-size:40px">{cur_len}</text>
  </g>
  <text x="425" y="188" text-anchor="middle" class="label" style="fill:#f97316">CURRENT STREAK</text>
  <text x="425" y="208" text-anchor="middle" class="sub">{html.escape(fmt_range(cur_s, cur_e))}</text>

  <!-- Longest streak -->
  <text x="709" y="108" text-anchor="middle" class="big">{best_len}</text>
  <text x="709" y="140" text-anchor="middle" class="label">LONGEST STREAK</text>
  <text x="709" y="164" text-anchor="middle" class="sub">{html.escape(fmt_range(best_s, best_e))}</text>

  <text x="425" y="238" text-anchor="middle" class="sub" style="font-size:11px;fill:#6e7681">@{html.escape(USERNAME)} · updated {html.escape(updated)} UTC</text>
</svg>
"""


# ----------------------------------------------------------------------------
# SVG: 30-day wave graph
# ----------------------------------------------------------------------------
def smooth_path(points):
    d = f"M {points[0][0]:.2f} {points[0][1]:.2f}"
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        mx = (x1 + x2) / 2
        d += f" C {mx:.2f} {y1:.2f}, {mx:.2f} {y2:.2f}, {x2:.2f} {y2:.2f}"
    return d


def build_graph_svg(counts, today, updated):
    W, H = 1100, 430
    L, R, T, B = 70, 40, 80, 100
    gw, gh = W - L - R, H - T - B

    days = [today - dt.timedelta(days=GRAPH_DAYS - 1 - i) for i in range(GRAPH_DAYS)]
    values = [counts.get(d, 0) for d in days]

    peak = max(values)
    step = max(1, math.ceil(max(peak, 4) / 4))
    ymax = step * 4

    def px(i):
        return L + gw * i / (len(values) - 1)

    def py(v):
        return T + gh - gh * v / ymax

    pts = [(px(i), py(v)) for i, v in enumerate(values)]
    line = smooth_path(pts)
    base = T + gh
    area = f"{line} L {pts[-1][0]:.2f} {base} L {pts[0][0]:.2f} {base} Z"

    month_total = sum(values)
    active = sum(1 for v in values if v > 0)
    peak_i = values.index(peak)
    rng = f"{days[0].strftime('%d %b').lstrip('0')} - {days[-1].strftime('%d %b %Y').lstrip('0')}"

    grid = []
    for i in range(5):
        y = base - gh * i / 4
        grid.append(f'<line x1="{L}" y1="{y:.1f}" x2="{W-R}" y2="{y:.1f}" stroke="#30363d" stroke-width="1" stroke-dasharray="4 6" opacity="0.8"/>')
        grid.append(f'<text x="{L-14}" y="{y+4:.1f}" text-anchor="end" class="axis">{step*i}</text>')

    xlabels = []
    for i, d in enumerate(days):
        if i == 0 or i == len(days) - 1 or i % 4 == 0:
            xlabels.append(f'<text x="{px(i):.1f}" y="{base+24}" text-anchor="middle" class="axis">{d.day}</text>')
    # month markers
    for i, d in enumerate(days):
        if i == 0 or d.day == 1:
            xlabels.append(f'<text x="{px(i):.1f}" y="{base+42}" text-anchor="middle" class="axis" style="fill:#a78bfa;font-weight:600">{d.strftime("%b")}</text>')

    dots = []
    for i, (x, y) in enumerate(pts):
        d, v = days[i], values[i]
        tip = f"{d.strftime('%d %b %Y').lstrip('0')}: {v} contribution{'s' if v != 1 else ''}"
        dots.append(
            f'<circle cx="{x:.2f}" cy="{y:.2f}" r="4.5" fill="#0d1117" stroke="#58a6ff" stroke-width="2.5">'
            f'<title>{html.escape(tip)}</title></circle>'
        )

    peak_label = ""
    if peak > 0:
        x, y = pts[peak_i]
        anchor = "end" if x > W - 120 else "middle"
        peak_label = (
            f'<circle cx="{x:.2f}" cy="{y:.2f}" r="8" fill="#a78bfa" opacity="0.25"/>'
            f'<text x="{x:.2f}" y="{y-16:.1f}" text-anchor="{anchor}" class="peak">{peak}</text>'
        )

    lx, ly = pts[-1]

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="Contribution graph for the last {GRAPH_DAYS} days">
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
    .title {{ font-size: 22px; font-weight: 700; fill: #ffffff; }}
    .sub {{ font-size: 13px; fill: #8b949e; }}
    .axis {{ font-size: 11.5px; fill: #8b949e; }}
    .peak {{ font-size: 13px; font-weight: 700; fill: #c4b5fd; }}
    .stat {{ font-size: 18px; font-weight: 700; fill: #ffffff; }}
    .wave {{ stroke-dasharray: 1; stroke-dashoffset: 1; animation: drawline 2.4s ease-out forwards; }}
    @keyframes drawline {{ to {{ stroke-dashoffset: 0; }} }}
    .area {{ opacity: 0; animation: fadein 1.2s ease-out 1.2s forwards; }}
    @keyframes fadein {{ to {{ opacity: 1; }} }}
    .pulse {{ animation: pulse 1.8s ease-out infinite; transform-origin: {lx:.1f}px {ly:.1f}px; }}
    @keyframes pulse {{ 0% {{ transform: scale(1); opacity: .6; }} 100% {{ transform: scale(3); opacity: 0; }} }}
  </style>

  <rect x="1" y="1" width="{W-2}" height="{H-2}" rx="18" fill="url(#bg)" stroke="#30363d" stroke-width="2"/>

  <text x="{L}" y="40" class="title">Contribution Activity</text>
  <text x="{L}" y="60" class="sub">@{html.escape(USERNAME)} · last {GRAPH_DAYS} days</text>
  <text x="{W-R}" y="40" text-anchor="end" class="sub">{html.escape(rng)}</text>

  {chr(10).join('  ' + g for g in grid).strip()}

  <path class="area" d="{area}" fill="url(#fill)"/>
  <path class="wave" pathLength="1" d="{line}" fill="none" stroke="url(#stroke)" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>

  {''.join(dots)}
  {peak_label}
  <circle class="pulse" cx="{lx:.2f}" cy="{ly:.2f}" r="5" fill="#58a6ff"/>

  {chr(10).join('  ' + x for x in xlabels).strip()}

  <g>
    <text x="{L}" y="{H-22}" class="stat">{month_total}</text>
    <text x="{L+ (len(str(month_total))*11) + 8}" y="{H-22}" class="sub">contributions</text>
    <text x="{L+260}" y="{H-22}" class="stat">{active}<tspan class="sub" dx="8" style="font-weight:400">active days</tspan></text>
    <text x="{L+470}" y="{H-22}" class="stat">{peak}<tspan class="sub" dx="8" style="font-weight:400">best day</tspan></text>
    <text x="{W-R}" y="{H-22}" text-anchor="end" class="sub" style="font-size:11px;fill:#6e7681">updated {html.escape(updated)} UTC</text>
  </g>
</svg>
"""


# ----------------------------------------------------------------------------
def main():
    demo = "--demo" in sys.argv
    now = dt.datetime.now(dt.timezone.utc)
    today = now.date()
    updated = now.strftime("%d %b %Y %H:%M")

    if demo:
        counts = demo_days(today)
    else:
        counts = fetch_all_days(get_token(), today)

    stats = compute_stats(counts, today)

    os.makedirs(OUT_DIR, exist_ok=True)
    with open(STREAK_FILE, "w", encoding="utf-8") as f:
        f.write(build_streak_svg(stats, updated))
    with open(GRAPH_FILE, "w", encoding="utf-8") as f:
        f.write(build_graph_svg(counts, today, updated))

    print(f"Total contributions : {stats['total']}")
    print(f"Current streak      : {stats['current'][0]} days")
    print(f"Longest streak      : {stats['longest'][0]} days")
    print(f"Wrote {STREAK_FILE} and {GRAPH_FILE}")


if __name__ == "__main__":
    main()
