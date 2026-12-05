#!/usr/bin/env python3
"""
Generates two SVGs for the profile README from REAL GitHub data:

  assets/github-streak.svg              total / current streak / longest streak
  assets/github-contribution-graph.svg  MONTHLY report (current calendar month,
                                        day 1 -> last day, one point per day)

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
import sys
import urllib.error
import urllib.request

USERNAME = "VISWA-R-R"
OUT_DIR = "assets"
STREAK_FILE = os.path.join(OUT_DIR, "github-streak.svg")
GRAPH_FILE = os.path.join(OUT_DIR, "github-contribution-graph.svg")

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

    # stat tiles
    tile_gap = 16
    tile_w = (W - 80 - 3 * tile_gap) / 4
    tiles_data = [
        ("CONTRIBUTIONS", f"{total:,}", f"in {month_name}", "#58a6ff"),
        ("ACTIVE DAYS", f"{active}/{elapsed}", "days with activity", "#3fb950"),
        ("BEST DAY", f"{peak}", short_date(days[peak_i]) if peak > 0 else "no activity yet", "#a78bfa"),
        ("DAILY AVERAGE", f"{avg:.1f}", "contributions per day", "#f97316"),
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
  <text x="{W-40}" y="66" text-anchor="end" class="sub">day {elapsed} of {n}</text>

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
def main():
    demo = "--demo" in sys.argv
    now = dt.datetime.now(dt.timezone.utc)
    today = now.date()
    updated = now.strftime("%d %b %Y")          # date only -> no commit noise all day

    counts = demo_days(today) if demo else fetch_all_days(get_token(), now)
    year, month = pick_month(today)

    stats = compute_stats(counts, today)

    os.makedirs(OUT_DIR, exist_ok=True)
    with open(STREAK_FILE, "w", encoding="utf-8") as f:
        f.write(build_streak_svg(stats, updated))
    with open(GRAPH_FILE, "w", encoding="utf-8") as f:
        f.write(build_graph_svg(counts, year, month, today, updated))

    print(f"Total contributions : {stats['total']}")
    print(f"Current streak      : {stats['current'][0]} days")
    print(f"Longest streak      : {stats['longest'][0]} days")
    print(f"Monthly graph       : {year}-{month:02d}")
    print(f"Wrote {STREAK_FILE} and {GRAPH_FILE}")


if __name__ == "__main__":
    main()
