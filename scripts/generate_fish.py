#!/usr/bin/env python3
"""Generate an animated SVG of a fish eating a GitHub contribution grid.

The fish swims left-to-right / right-to-left along each row (like a real
fish), and every non-empty contribution dot disappears exactly when the
fish reaches it. Two variants are produced: light-mode and dark-mode.

It also generates two static cards in the same output folder --
smeet-stats.svg (stars / commits / PRs / issues / contributed-to) and
smeet-top-langs.svg (languages by bytes) -- from the same GitHub data, so
the profile no longer depends on third-party stats services.

Data sources, in order:
  1. GitHub GraphQL API (needs GITHUB_TOKEN, provided by GitHub Actions)
  2. Public contributions page HTML scrape (fallback, no token needed)

Standard library only. Run by .github/workflows/fish.yml every 12 hours.
"""

import argparse
import base64
import json
import math
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import date, timedelta
from xml.sax.saxutils import escape

ROWS, COLS = 7, 53
CELL, DOT = 16, 12
PAD_X, PAD_TOP, PAD_BOTTOM = 46, 28, 52
GRID_W = COLS * CELL - (CELL - DOT)   # 844
GRID_H = ROWS * CELL - (CELL - DOT)   # 108
DURATION = 56.0                       # seconds per full loop (slow, relaxed swim)

PALETTES = {
    "light": {
        "dots": ["#E7DFD0", "#C9D6C5", "#7FA98C", "#3E6B50", "#2F4A3A"],
        "body": "#D2552B", "fin": "#B2431F", "belly": "#F3EFE7",
    },
    "dark": {
        "dots": ["#33322F", "#4E6857", "#7A9B84", "#A8C3A0", "#F3EFE7"],
        "body": "#E86A3C", "fin": "#C4522A", "belly": "#FFE8D6",
    },
}


def http(req):
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read()


def grid_from_graphql(user, token):
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          contributionCalendar {
            weeks { contributionDays { date contributionCount } }
          }
        }
      }
    }"""
    body = json.dumps({"query": query, "variables": {"login": user}}).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql", data=body,
        headers={"Authorization": f"Bearer {token}",
                 "Content-Type": "application/json",
                 "User-Agent": "fish-generator"})
    data = json.loads(http(req))
    weeks = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    grid = [[0] * COLS for _ in range(ROWS)]
    offset = COLS - len(weeks)
    for wi, week in enumerate(weeks):
        for day in week["contributionDays"]:
            d = date.fromisoformat(day["date"])
            row = (d.weekday() + 1) % 7  # Sunday = 0
            grid[row][wi + offset] = count_to_level(int(day["contributionCount"]))
    return grid


def count_to_level(n):
    if n <= 0:
        return 0
    if n <= 2:
        return 1
    if n <= 5:
        return 2
    if n <= 9:
        return 3
    return 4


def grid_from_html(user):
    req = urllib.request.Request(
        f"https://github.com/users/{user}/contributions",
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                 "X-Requested-With": "XMLHttpRequest"})
    html = http(req).decode("utf-8", errors="ignore")
    cells = re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(-?\d+)"', html)
    if len(cells) < 300:
        raise RuntimeError(f"only {len(cells)} contribution cells found")
    parsed = [(date.fromisoformat(d), int(l)) for d, l in cells if int(l) >= 0]
    start = min(d for d, _ in parsed)
    start -= timedelta(days=(start.weekday() + 1) % 7)  # back to Sunday
    grid = [[0] * COLS for _ in range(ROWS)]
    max_col = 0
    for d, level in parsed:
        col = (d - start).days // 7
        row = (d.weekday() + 1) % 7
        max_col = max(max_col, col)
        if 0 <= col < COLS + 8:
            grid[row][col] = level
    if max_col >= COLS:  # shift so the newest week is the last column
        shift = max_col - (COLS - 1)
        grid = [row[shift:shift + COLS] + [0] * shift for row in grid]
    return grid


def cell_center(col, row):
    return (PAD_X + col * CELL + DOT / 2, PAD_TOP + row * CELL + DOT / 2)


ENTRY_X = PAD_X - 56
EXIT_X = PAD_X + GRID_W + 56


def eat_fraction(row, x):
    """Fraction of the loop at which the fish (swimming row by row) reaches x."""
    if row % 2 == 0:      # left-to-right rows
        travel = (x - ENTRY_X) / (EXIT_X - ENTRY_X)
    else:                 # right-to-left rows
        travel = (EXIT_X - x) / (EXIT_X - ENTRY_X)
    return (row + travel) / ROWS




def fish_group(pal, row):
    """One fish copy for a single row: always upright, flips horizontally
    on right-to-left rows instead of rotating upside down."""
    y = cell_center(0, row)[1]
    start, end = row / ROWS, (row + 1) / ROWS
    win = end - start

    def dedupe(pts):
        out = []
        for tt, vv in pts:
            if out and abs(out[-1][0] - tt) < 1e-9:
                out[-1] = (tt, vv)
            else:
                out.append((tt, vv))
        return out

    mpts = dedupe([(0.0, 0.0), (start, 0.0), (end, 1.0), (1.0, 1.0)])
    mkp = ";".join(str(v) for _, v in mpts)
    mkt = ";".join(f"{tt:.5f}" for tt, _ in mpts)
    opts = dedupe([(0.0, 0), (start, 0), (start + win * 0.04, 1),
                   (end - win * 0.04, 1), (end, 0), (1.0, 0)])
    ovals = ";".join(str(v) for _, v in opts)
    okts = ";".join(f"{tt:.5f}" for tt, _ in opts)
    flip = ' transform="scale(-1 1)"' if row % 2 else ""
    # Path direction must match the drawing: even rows swim left-to-right
    # (face right), odd rows swim right-to-left (flipped, face left).
    start_x, end_x = (ENTRY_X, EXIT_X) if row % 2 == 0 else (EXIT_X, ENTRY_X)
    return f"""
  <g opacity="0">
    <animate attributeName="opacity" values="{ovals}" keyTimes="{okts}" dur="{DURATION}s" repeatCount="indefinite"/>
    <animateMotion dur="{DURATION}s" repeatCount="indefinite"
      path="M{start_x},{y} L{end_x},{y}" keyPoints="{mkp}" keyTimes="{mkt}" calcMode="linear"/>
    <g{flip}>
      <g>
        <animateTransform attributeName="transform" type="rotate"
          values="-14 -12 0;14 -12 0;-14 -12 0" dur="0.55s" repeatCount="indefinite"/>
        <path d="M-13,0 L-27,-11 L-23,0 L-27,11 Z" fill="{pal['fin']}"/>
      </g>
      <path d="M-2,-7 Q3,-17 10,-9 Q4,-4 -2,-7 Z" fill="{pal['fin']}"/>
      <path d="M19,0 C9,-12 -9,-13 -16,-4 L-16,4 C-9,13 9,12 19,0 Z" fill="{pal['body']}"/>
      <ellipse cx="3" cy="4.5" rx="11" ry="5" fill="{pal['belly']}" opacity="0.85"/>
      <circle cx="11" cy="-2.5" r="2.6" fill="#1C1B19"/>
      <circle cx="11.9" cy="-3.3" r="0.9" fill="#FFFFFF"/>
      <path d="M16,2.5 Q13.5,4.5 11,3.5" stroke="#1C1B19" stroke-width="1.1" fill="none" stroke-linecap="round"/>
      <circle cx="-21" cy="-7" r="2.4" fill="#FFFFFF" opacity="0">
        <animate attributeName="opacity" values="0;0.85;0" dur="1.8s" begin="0s" repeatCount="indefinite"/>
      </circle>
      <circle cx="-27" cy="3" r="1.7" fill="#FFFFFF" opacity="0">
        <animate attributeName="opacity" values="0;0.8;0" dur="1.8s" begin="0.6s" repeatCount="indefinite"/>
      </circle>
      <circle cx="-32" cy="-3" r="1.2" fill="#FFFFFF" opacity="0">
        <animate attributeName="opacity" values="0;0.75;0" dur="1.8s" begin="1.2s" repeatCount="indefinite"/>
      </circle>
    </g>
  </g>"""


def render(grid, pal):
    width = PAD_X * 2 + GRID_W
    height = PAD_TOP + GRID_H + PAD_BOTTOM
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-6 -14 {width + 12} {height + 20}" '
             f'width="{width + 12}" height="{height + 20}">',
             "<title>Fish eating my GitHub contributions</title>"]
    for r in range(ROWS):
        for c in range(COLS):
            lvl = grid[r][c]
            x, y = PAD_X + c * CELL, PAD_TOP + r * CELL
            fill = pal["dots"][lvl]
            if lvl == 0:
                parts.append(f'<rect x="{x}" y="{y}" width="{DOT}" height="{DOT}" rx="3" fill="{fill}"/>')
            else:
                cx, cy = cell_center(c, r)
                f = min(0.99, max(0.01, eat_fraction(r, cx)))
                key_t = f"{f:.4f}"
                f2 = min(0.999, f + 0.008)
                parts.append(
                    f'<rect x="{x}" y="{y}" width="{DOT}" height="{DOT}" rx="3" fill="{fill}">'
                    f'<animate attributeName="opacity" values="1;1;0;0" '
                    f'keyTimes="0;{key_t};{f2:.4f};1" dur="{DURATION}s" repeatCount="indefinite"/>'
                    f'</rect>')
    for row in range(ROWS):
        parts.append(fish_group(pal, row))
    parts.append("</svg>")
    return "\n".join(parts)




# ---------------------------------------------------------------------------
# Stats + top-languages cards (self-hosted, same output folder as the fish)
# ---------------------------------------------------------------------------

CARD_BG = "#F3EFE7"
CARD_BORDER = "#2F4A3A"
CARD_TITLE = "#2F4A3A"
CARD_TEXT = "#1C1B19"
CARD_ACCENT = "#D2552B"
FONT_STACK = "'Segoe UI',Helvetica,Arial,sans-serif"

LANG_COLORS = {
    "JavaScript": "#F1E05A", "TypeScript": "#3178C6", "Dart": "#00B4AB",
    "HTML": "#E34C26", "CSS": "#563D7C", "Python": "#3572A5",
    "C++": "#F34B7D", "C": "#555555", "PLpgSQL": "#336791",
    "CMake": "#04529B", "Shell": "#89E051", "Swift": "#F05138",
    "Kotlin": "#A97BFF", "Dockerfile": "#384D54", "Go": "#00ADD8",
    "Rust": "#DEA584", "Java": "#B07219", "Vue": "#41B883",
}


def gh_get_json(url, token=None):
    headers = {"User-Agent": "smeet-profile-generator",
               "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, headers=headers)
    return json.loads(http(req).decode("utf-8"))


def graphql_user(token, query, variables):
    body = json.dumps({"query": query, "variables": variables}).encode()
    headers = {"User-Agent": "smeet-profile-generator",
               "Accept": "application/vnd.github+json",
               "Content-Type": "application/json",
               "Authorization": "Bearer " + token}
    req = urllib.request.Request("https://api.github.com/graphql",
                                 data=body, headers=headers, method="POST")
    resp = json.loads(http(req).decode("utf-8"))
    if resp.get("errors"):
        raise RuntimeError(str(resp["errors"])[:300])
    return resp["data"]["user"]


def stats_from_graphql(user, token):
    q1 = """
    query($login: String!) {
      user(login: $login) {
        name
        avatarUrl(size: 120)
        pullRequests(first: 1) { totalCount }
        issues(first: 1) { totalCount }
        contributionsCollection { totalCommitContributions }
      }
    }"""
    u = graphql_user(token, q1, {"login": user})
    stats = {
        "name": u.get("name"), "avatar_url": u.get("avatarUrl"),
        "prs": (u.get("pullRequests") or {}).get("totalCount", 0),
        "issues": (u.get("issues") or {}).get("totalCount", 0),
        "commits": (u.get("contributionsCollection") or {}).get(
            "totalCommitContributions", 0),
    }
    # Contributed-to: distinct external repos contributed to in the last year.
    q2 = """
    query($login: String!, $cursor: String) {
      user(login: $login) {
        contributionsCollection {
          repositoryContributions(first: 100, after: $cursor) {
            pageInfo { hasNextPage endCursor }
            nodes { repository { nameWithOwner owner { login } } }
          }
        }
      }
    }"""
    external = set()
    cursor = None
    for _ in range(3):
        cu = graphql_user(token, q2, {"login": user, "cursor": cursor})
        conn = ((cu.get("contributionsCollection") or {})
                .get("repositoryContributions") or {})
        for node in conn.get("nodes") or []:
            repo = node.get("repository") or {}
            owner = (repo.get("owner") or {}).get("login") or ""
            if repo.get("nameWithOwner") and owner.lower() != user.lower():
                external.add(repo["nameWithOwner"])
        info = conn.get("pageInfo") or {}
        if not info.get("hasNextPage"):
            break
        cursor = info.get("endCursor")
    stats["contributed"] = len(external)
    # Stars earned + language bytes from own (non-fork) repositories.
    q3 = """
    query($login: String!, $cursor: String) {
      user(login: $login) {
        repositories(ownerAffiliations: OWNER, first: 100, after: $cursor) {
          pageInfo { hasNextPage endCursor }
          nodes {
            isFork
            stargazerCount
            languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
              edges { size node { name } }
            }
          }
        }
      }
    }"""
    stars = 0
    langs = {}
    cursor = None
    for _ in range(5):
        ru = graphql_user(token, q3, {"login": user, "cursor": cursor})
        conn = ru.get("repositories") or {}
        for node in conn.get("nodes") or []:
            if node.get("isFork"):
                continue
            stars += node.get("stargazerCount") or 0
            for e in ((node.get("languages") or {}).get("edges") or []):
                nm = (e.get("node") or {}).get("name")
                if nm:
                    langs[nm] = langs.get(nm, 0) + (e.get("size") or 0)
        info = conn.get("pageInfo") or {}
        if not info.get("hasNextPage"):
            break
        cursor = info.get("endCursor")
    stats["stars"] = stars
    return stats, langs


def stats_from_rest(user, token):
    """Fallback when GraphQL is unavailable (also used for local tests)."""
    since = (date.today() - timedelta(days=365)).isoformat()
    profile = gh_get_json(f"https://api.github.com/users/{user}", token)
    repos = gh_get_json(
        f"https://api.github.com/users/{user}/repos?per_page=100&type=owner",
        token)
    stats = {"name": profile.get("name"),
             "avatar_url": profile.get("avatar_url")}
    stats["stars"] = sum(r.get("stargazers_count") or 0
                         for r in repos if not r.get("fork"))
    langs = {}
    for r in repos:
        if r.get("fork") or not r.get("languages_url"):
            continue
        for k, v in gh_get_json(r["languages_url"], token).items():
            langs[k] = langs.get(k, 0) + v

    def search_total(endpoint, q, per_page=1):
        url = (f"https://api.github.com/search/{endpoint}?q="
               + urllib.parse.quote(q) + f"&per_page={per_page}")
        return gh_get_json(url, token)

    stats["prs"] = search_total(
        "issues", f"is:pr author:{user}").get("total_count", 0)
    stats["issues"] = search_total(
        "issues", f"is:issue author:{user}").get("total_count", 0)
    stats["commits"] = search_total(
        "commits", f"author:{user} author-date:>={since}").get(
            "total_count", 0)
    external = set()
    q = f"author:{user} created:>={since}"
    for item in search_total("issues", q, per_page=100).get("items") or []:
        full = item.get("repository", {}).get("full_name", "")
        if full and full.split("/")[0].lower() != user.lower():
            external.add(full)
    stats["contributed"] = len(external)
    return stats, langs


def fetch_avatar_uri(url):
    if not url:
        return None
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": "smeet-profile-generator"})
        with urllib.request.urlopen(req, timeout=20) as r:
            data = r.read()
            mime = (r.headers.get_content_type() or "image/png").split(";")[0]
        if len(data) > 200_000:
            return None
        return "data:%s;base64,%s" % (
            mime, base64.b64encode(data).decode())
    except Exception:
        return None


def render_stats_svg(stats, username, avatar_uri):
    name = stats.get("name") or username
    title = escape(f"{name}'s GitHub Stats")
    rows = [
        ("Total Stars Earned:", stats.get("stars", 0)),
        ("Total Commits (last year):", stats.get("commits", 0)),
        ("Total PRs:", stats.get("prs", 0)),
        ("Total Issues:", stats.get("issues", 0)),
        ("Contributed to (last year):", stats.get("contributed", 0)),
    ]
    width, height = 495, 205
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}">',
        f"<title>{title}</title>",
        f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="10" '
        f'fill="{CARD_BG}" stroke="{CARD_BORDER}"/>',
        f'<text x="25" y="38" font-family="{FONT_STACK}" font-size="18" '
        f'font-weight="700" fill="{CARD_TITLE}">{title}</text>',
    ]
    for i, (label, value) in enumerate(rows):
        y = 78 + i * 30
        parts.append(f'<rect x="25" y="{y - 10}" width="8" height="8" rx="2" '
                     f'fill="{CARD_ACCENT}"/>')
        parts.append(f'<text x="44" y="{y}" font-family="{FONT_STACK}" '
                     f'font-size="14" fill="{CARD_TEXT}">{escape(label)}</text>')
        parts.append(f'<text x="300" y="{y}" font-family="{FONT_STACK}" '
                     f'font-size="14" font-weight="700" '
                     f'fill="{CARD_TEXT}">{value:,}</text>')
        if i < len(rows) - 1:
            parts.append(f'<line x1="25" y1="{y + 10}" x2="470" y2="{y + 10}" '
                         f'stroke="{CARD_BORDER}" stroke-opacity="0.12"/>')
    cx, cy, rr = 432, 102, 40
    if avatar_uri:
        parts.append(
            f'<defs><clipPath id="av"><circle cx="{cx}" cy="{cy}" '
            f'r="{rr}"/></clipPath></defs>')
        parts.append(
            f'<image x="{cx - rr}" y="{cy - rr}" width="{2 * rr}" '
            f'height="{2 * rr}" href="{avatar_uri}" '
            f'preserveAspectRatio="xMidYMid slice" clip-path="url(#av)"/>')
    else:
        initial = escape((name or "?").strip()[:1].upper())
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="{rr}" fill="{CARD_BORDER}"/>')
        parts.append(
            f'<text x="{cx}" y="{cy + 10}" text-anchor="middle" '
            f'font-family="{FONT_STACK}" font-size="28" font-weight="700" '
            f'fill="{CARD_BG}">{initial}</text>')
    parts.append(f'<circle cx="{cx}" cy="{cy}" r="{rr}" fill="none" '
                 f'stroke="{CARD_BORDER}" stroke-opacity="0.3"/>')
    parts.append("</svg>")
    return "\n".join(parts)


def render_langs_svg(langs):
    total = sum(langs.values())
    items = sorted(langs.items(), key=lambda kv: -kv[1])
    top = items[:8]
    other = total - sum(v for _, v in top)
    width = 340
    rows = max(1, (len(top) + 1) // 2)
    height = 78 + rows * 24 + 8
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}">',
        "<title>Most Used Languages</title>",
        f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="10" '
        f'fill="{CARD_BG}" stroke="{CARD_BORDER}"/>',
        f'<text x="20" y="32" font-family="{FONT_STACK}" font-size="16" '
        f'font-weight="700" fill="{CARD_ACCENT}">Most Used Languages</text>',
    ]
    if total <= 0 or not top:
        parts.append(f'<text x="20" y="64" font-family="{FONT_STACK}" '
                     f'font-size="13" fill="{CARD_TEXT}">No language data</text>')
        parts.append("</svg>")
        return "\n".join(parts)
    bar_x, bar_y, bar_w = 20, 44, 300
    parts.append(
        f'<defs><clipPath id="bar"><rect x="{bar_x}" y="{bar_y}" width="{bar_w}" '
        f'height="8" rx="4"/></clipPath></defs>')
    parts.append(f'<g clip-path="url(#bar)">')
    x = bar_x
    for nm, v in top:
        w = bar_w * v / total
        color = LANG_COLORS.get(nm, "#8A8D93")
        parts.append(f'<rect x="{x:.2f}" y="{bar_y}" width="{w:.2f}" height="8" '
                     f'fill="{color}"/>')
        x += w
    if other > 0:
        parts.append(f'<rect x="{x:.2f}" y="{bar_y}" width="{bar_x + bar_w - x:.2f}" '
                     f'height="8" fill="#C9C2B4"/>')
    parts.append("</g>")
    for i, (nm, v) in enumerate(top):
        col, row = i % 2, i // 2
        lx = 20 if col == 0 else 178
        ly = 80 + row * 24
        color = LANG_COLORS.get(nm, "#8A8D93")
        label_nm = nm if len(nm) <= 14 else nm[:13] + "…"
        pct = v / total * 100
        parts.append(f'<circle cx="{lx + 5}" cy="{ly - 4}" r="5" fill="{color}"/>')
        parts.append(
            f'<text x="{lx + 16}" y="{ly}" font-family="{FONT_STACK}" '
            f'font-size="12" fill="{CARD_TEXT}">'
            f'{escape(label_nm)} {pct:.2f}%</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def generate_cards(user, token, out_dir):
    stats, langs, source = None, None, None
    if token:
        try:
            stats, langs = stats_from_graphql(user, token)
            source = "GraphQL"
        except Exception as e:
            print(f"stats GraphQL failed ({e}), falling back to REST",
                  file=sys.stderr)
    if stats is None:
        stats, langs = stats_from_rest(user, token)
        source = "REST"
    avatar_uri = fetch_avatar_uri(stats.get("avatar_url"))
    os.makedirs(out_dir, exist_ok=True)
    stats_path = os.path.join(out_dir, "smeet-stats.svg")
    langs_path = os.path.join(out_dir, "smeet-top-langs.svg")
    with open(stats_path, "w", encoding="utf-8") as f:
        f.write(render_stats_svg(stats, user, avatar_uri))
    with open(langs_path, "w", encoding="utf-8") as f:
        f.write(render_langs_svg(langs))
    print(f"stats cards ({source}): stars={stats.get('stars')} "
          f"commits={stats.get('commits')} prs={stats.get('prs')} "
          f"issues={stats.get('issues')} "
          f"contributed={stats.get('contributed')}")
    print("wrote", stats_path)
    print("wrote", langs_path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--username", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--output-dark", required=True)
    args = ap.parse_args()

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    grid = None
    if token:
        try:
            grid = grid_from_graphql(args.username, token)
            print("data source: GraphQL")
        except Exception as e:
            print(f"GraphQL failed ({e}), falling back to HTML", file=sys.stderr)
    if grid is None:
        grid = grid_from_html(args.username)
        print("data source: HTML scrape")
    active = sum(1 for row in grid for v in row if v > 0)
    print(f"grid {COLS}x{ROWS}, active cells: {active}")

    for path, mode in [(args.output, "light"), (args.output_dark, "dark")]:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w") as f:
            f.write(render(grid, PALETTES[mode]))
        print("wrote", path)

    # Stats + top-languages cards, same output folder as the fish.
    # Fish files are already written above, so a stats failure can
    # never break the fish animation.
    try:
        generate_cards(args.username, token,
                       os.path.dirname(os.path.abspath(args.output)))
    except Exception as e:
        print(f"stats cards failed ({e}) - fish files already written",
              file=sys.stderr)


if __name__ == "__main__":
    main()
