#!/usr/bin/env python3
"""Generate smeet-typing.svg: typing animation jisme har line ka ALAG color hai.

Professional settings:
- Font: JetBrains Mono (fallback: Fira Code, SF Mono, Cascadia Code, Consolas, monospace)
- Size 26, weight 600, canvas 900x72 (saaf breathing space upar-neeche)
- Ek time pe SIRF EK cursor dikhta hai (cursor rects ka base opacity="0")
  Warna pehli baar 3-4 cursor ek saath dikhte the (future lines ke cursor
  animate begin hone se pehle visible rehte the) - yahi bug fix hai ye.

Run: python3 scripts/generate_typing.py
Output: smeet-typing.svg (repo root me, README isi ko load karta hai)
"""

from xml.sax.saxutils import escape

LINES = [
    ("B.Tech CSE (AI and ML) Student", "#F97316"),        # orange
    ("AI and Full-Stack Developer", "#14B8A6"),           # teal
    ("Building with Flutter, Web and Python", "#8B5CF6"), # violet
    ("Turning ideas into working products", "#EC4899"),   # pink
]

W, H = 900, 72
FS = 26                 # font size (professional, na bada na chhota)
CW = FS * 0.6           # JetBrains Mono char advance = 0.6em
TOTAL = 14.0            # poora loop seconds me
SLOT = TOTAL / len(LINES)   # har line ko 3.5s
TYPE_DUR = 1.55         # typing duration
HOLD_END = 2.95         # delete shuru hone se pehle tak hold
FONT_STACK = "'JetBrains Mono','Fira Code','SF Mono','Cascadia Code',Consolas,monospace"
BASELINE = 46           # text baseline y


def build():
    defs, body = [], []
    for i, (text, color) in enumerate(LINES):
        n = len(text)
        tw = round(n * CW, 1)
        x0 = round(W / 2 - tw / 2, 1)

        # clip width animation: type -> hold -> delete -> idle
        pts = [(0.0, 0.0)]
        for k in range(1, n + 1):
            pts.append((TYPE_DUR * k / n, round(tw * k / n, 1)))
        pts.append((HOLD_END, tw))
        for k in range(n - 1, -1, -1):
            pts.append((HOLD_END + 0.55 * (n - k) / n, round(tw * k / n, 1)))
        pts.append((TOTAL, 0.0))
        vals = ";".join(str(w) for _, w in pts)
        kts = ";".join(f"{t / TOTAL:.5f}" for t, _ in pts)
        defs.append(
            f'<clipPath id="c{i}"><rect x="{x0}" y="12" width="0" height="48">'
            f'<animate attributeName="width" dur="{TOTAL}s" begin="{i * SLOT:.1f}s" '
            f'repeatCount="indefinite" calcMode="linear" values="{vals}" keyTimes="{kts}"/>'
            f'</rect></clipPath>')

        # cursor opacity: typing/delete me 1, hold me blink, baaki time 0
        ot = sorted(set([(0.0, 1), (1.9, 0), (2.05, 1), (2.4, 0),
                         (2.65, 1), (TYPE_DUR, 1), (HOLD_END, 1),
                         (SLOT, 0), (TOTAL, 0)]))
        ovals = ";".join(str(v) for _, v in ot)
        okts = ";".join(f"{t / TOTAL:.5f}" for t, _ in ot)
        xvals = ";".join(str(round(x0 + w, 1)) for _, w in pts)
        # opacity="0" base hai - isse pehle ki baar wale 3 extra cursor fix
        body.append(
            f'<rect x="{x0}" y="25" width="3.5" height="32" fill="{color}" opacity="0">'
            f'<animate attributeName="x" dur="{TOTAL}s" begin="{i * SLOT:.1f}s" '
            f'repeatCount="indefinite" calcMode="linear" values="{xvals}" keyTimes="{kts}"/>'
            f'<animate attributeName="opacity" dur="{TOTAL}s" begin="{i * SLOT:.1f}s" '
            f'repeatCount="indefinite" calcMode="discrete" values="{ovals}" keyTimes="{okts}"/>'
            f'</rect>')

        body.append(
            f'<text x="{W // 2}" y="{BASELINE}" text-anchor="middle" '
            f'font-family="{FONT_STACK}" font-size="{FS}" font-weight="600" '
            f'fill="{color}" textLength="{tw}" lengthAdjust="spacingAndGlyphs" '
            f'clip-path="url(#c{i})">{escape(text)}</text>')

    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
            f'width="{W}" height="{H}"><title>Animated intro lines</title>'
            f'<defs>{"".join(defs)}</defs>{"".join(body)}</svg>')


if __name__ == "__main__":
    svg = build()
    with open("smeet-typing.svg", "w") as f:
        f.write(svg)
    print("smeet-typing.svg written, KB:", round(len(svg) / 1024, 1))
