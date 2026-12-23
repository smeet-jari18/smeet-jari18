#!/usr/bin/env python3
"""Generate an animated SVG of a fish eating a GitHub contribution grid.

The fish swims left-to-right / right-to-left along each row (like a real
fish), and every non-empty contribution dot disappears exactly when the
fish reaches it. Two variants are produced: light-mode and dark-mode.

Data sources, in order:
  1. GitHub GraphQL API (needs GITHUB_TOKEN, provided by GitHub Actions)
  2. Public contributions page HTML scrape (fallback, no token needed)

Standard library only. Run by .github/workflows/fish.yml every 12 hours.
"""

import argparse
import json
import math
import os
import re
import sys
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


if __name__ == "__main__":
    main()
