"""Draw the README activity graph: daily contributions over the last N full days.

Reads the contribution calendar from the GitHub GraphQL API and writes a light
and a dark SVG, in the colors of the streak card. Standard library only.

The range ends yesterday, so the last point is never a day that has only just
started. Days are counted in the given time zone (the streak card's one by
default): the range is sent to the API with that zone's UTC offset.

Usage: python activity_graph.py <user> <out_dir> [days] [time_zone]
Needs GITHUB_TOKEN in the environment.
"""
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.request
from html import escape
from zoneinfo import ZoneInfo

THEMES = {
    "light": {"bg": "#FFFEFE", "text": "#151515", "muted": "#9E9E9E", "grid": "#E4E2E2"},
    "dark": {"bg": "#151515", "text": "#FEFEFE", "muted": "#9E9E9E", "grid": "#2C2C2C"},
}
ACCENT = "#FB8C00"
WIDTH, HEIGHT = 840, 260
LEFT, RIGHT, TOP, BOTTOM = 48, 32, 56, 40
DEFAULT_TZ = "Europe/Warsaw"

QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar { weeks { contributionDays { date contributionCount } } }
    }
  }
}
"""


def day_range(days, tz, now=None):
    """The last `days` full days in `tz`, ending yesterday: (first day, start, end)."""
    today = (now or dt.datetime.now(tz)).astimezone(tz).date()
    first = today - dt.timedelta(days=days)
    start = dt.datetime.combine(first, dt.time(), tz)
    end = dt.datetime.combine(today, dt.time(), tz) - dt.timedelta(seconds=1)
    return first, start, end


def query_calendar(user, start, end, token):
    body = json.dumps({"query": QUERY, "variables": {
        "login": user, "from": start.isoformat(), "to": end.isoformat()}}).encode()
    req = urllib.request.Request("https://api.github.com/graphql", data=body, headers={
        "Authorization": f"bearer {token}", "Content-Type": "application/json",
        "User-Agent": "profile-activity-graph"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"GitHub API answered HTTP {e.code}: {e.read()[:500].decode(errors='replace')}")
    except (urllib.error.URLError, TimeoutError) as e:
        raise SystemExit(f"Could not reach the GitHub API: {e}")
    if data.get("errors"):
        raise SystemExit(f"GraphQL error: {data['errors']}")
    if not (data.get("data") or {}).get("user"):
        raise SystemExit(f"GitHub user {user!r} not found")
    return data["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]


def to_points(weeks, first, days):
    counts = {d["date"]: d["contributionCount"] for w in weeks for d in w["contributionDays"]}
    dates = [first + dt.timedelta(days=i) for i in range(days)]
    return [(day, counts.get(day.isoformat(), 0)) for day in dates]


def fetch_days(user, days, token, tz):
    first, start, end = day_range(days, tz)
    return to_points(query_calendar(user, start, end, token), first, days)


def nice_max(value):
    """Round the top of the y axis up so it splits into 4 steps of 1, 2 or 5 times a power of 10."""
    magnitude = 1
    while True:
        for step in (magnitude, 2 * magnitude, 5 * magnitude):
            if step * 4 >= value:
                return step * 4
        magnitude *= 10


def render(points, theme, title):
    c = THEMES[theme]
    plot_w, plot_h = WIDTH - LEFT - RIGHT, HEIGHT - TOP - BOTTOM
    top = nice_max(max(n for _, n in points))
    n = len(points)

    def xy(i, count):
        x = LEFT + (plot_w * i / (n - 1) if n > 1 else plot_w / 2)
        y = TOP + plot_h - plot_h * count / top
        return round(x, 1), round(y, 1)

    coords = [xy(i, cnt) for i, (_, cnt) in enumerate(points)]
    line = " ".join(f"{x},{y}" for x, y in coords)
    base = TOP + plot_h
    area = f"{coords[0][0]},{base} {line} {coords[-1][0]},{base}"
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
        f'viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-label="{escape(title)}">',
        "<style>text{font-family:'Segoe UI',Ubuntu,'Helvetica Neue',sans-serif}</style>",
        f'<rect width="{WIDTH}" height="{HEIGHT}" rx="4.5" fill="{c["bg"]}"/>',
        f'<text x="{WIDTH / 2}" y="32" text-anchor="middle" font-size="18" font-weight="700" '
        f'fill="{c["text"]}">{escape(title)}</text>',
    ]
    for k in range(5):
        value = top * k // 4
        y = round(TOP + plot_h - plot_h * k / 4, 1)
        out.append(f'<line x1="{LEFT}" y1="{y}" x2="{WIDTH - RIGHT}" y2="{y}" stroke="{c["grid"]}"/>')
        out.append(f'<text x="{LEFT - 10}" y="{y + 4}" text-anchor="end" font-size="12" '
                   f'fill="{c["muted"]}">{value}</text>')
    for i, (day, _) in enumerate(points):
        if (n - 1 - i) % 5 == 0:
            x = coords[i][0]
            out.append(f'<text x="{x}" y="{HEIGHT - 14}" text-anchor="middle" font-size="12" '
                       f'fill="{c["muted"]}">{day.strftime("%b")} {day.day}</text>')
    out.append(f'<polygon points="{area}" fill="{ACCENT}" fill-opacity="0.18"/>')
    out.append(f'<polyline points="{line}" fill="none" stroke="{ACCENT}" stroke-width="2.5" '
               'stroke-linejoin="round" stroke-linecap="round"/>')
    for (x, y), (day, cnt) in zip(coords, points):
        out.append(f'<circle cx="{x}" cy="{y}" r="3.5" fill="{c["text"]}">'
                   f'<title>{day.isoformat()}: {cnt}</title></circle>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


def main():
    user, out_dir = sys.argv[1], sys.argv[2]
    days = int(sys.argv[3]) if len(sys.argv) > 3 else 30
    tz = ZoneInfo(sys.argv[4] if len(sys.argv) > 4 else DEFAULT_TZ)
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise SystemExit("GITHUB_TOKEN is not set")
    points = fetch_days(user, days, token, tz)
    title = f"Contributions in the last {days} days"
    os.makedirs(out_dir, exist_ok=True)
    for theme, name in (("light", "activity-graph.svg"), ("dark", "activity-graph-dark.svg")):
        with open(os.path.join(out_dir, name), "w", encoding="utf-8") as f:
            f.write(render(points, theme, title))


if __name__ == "__main__":
    main()
