#!/usr/bin/env python3
"""Render a node/edge JSON spec to a sleek, minimalist SVG (optionally animated).

Usage: render.py spec.json out.svg [--png]
       render.py --png-only any.svg     (preview a hand-written SVG)
  --png  also save out.png via headless Chrome, for a visual self-check.

Spec:
{
  "title": "optional headline in a soft box",
  "direction": "down" | "right",          # default "down"
  "animate": true,                         # flow dots on edges; default true
  "nodes": [{"id": "a", "label": "Name", "sub": "one short line",
             "icon": "chat", "tone": "blue", "focus": false}],
  "edges": [["a", "b"], {"from": "b", "to": "c", "label": "", "dashed": false}]
}
Edges default to a chain in node order. Icons: see ICONS. Tones: see TONES.
"""
import json, math, os, re, shutil, subprocess, sys, unicodedata
from pathlib import Path
from xml.sax.saxutils import escape

BG, INK, MUTED, LINE, TITLE_BG = "#FEF8F3", "#1B2B26", "#4D5E58", "#8B4A4A", "#FBE3D4"
FONT = "'Segoe UI', -apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Helvetica Neue', Arial, sans-serif"
TONES = {  # soft circle fill, icon stroke
    "blue": ("#DCE8F5", "#2D5A9A"), "peach": ("#F8D9BE", "#8A4B14"),
    "purple": ("#EEDCEE", "#6A4C93"), "green": ("#D9ECDF", "#1F5E46"),
    "teal": ("#D5ECEC", "#1D6466"), "rose": ("#F6DADA", "#9A3B3B"),
    "amber": ("#F7E7B8", "#7A5A0C"), "slate": ("#E3E6EA", "#3F4A55"),
}
TONE_CYCLE = list(TONES)
ICONS = {  # 24x24 line icons
    "chat": "M4 5h16v11H9l-4 4v-4H4zM8 9h8M8 12h5",
    "plug": "M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4",
    "folder": "M3 6h6l2 2h10v11H3z",
    "window": "M3 5h18v14H3zM3 9h18M7 13h8M7 16h5",
    "database": "M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zM4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3",
    "user": "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21c0-4 3.6-6 8-6s8 2 8 6",
    "server": "M4 4h16v6H4zM4 14h16v6H4zM8 7h.01M8 17h.01",
    "cloud": "M7 18h10a4 4 0 0 0 .5-8A6 6 0 0 0 6 9a4.5 4.5 0 0 0 1 9z",
    "gear": "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9 7 7M17 17l2.1 2.1M4.9 19.1 7 17M17 7l2.1-2.1",
    "lock": "M6 11h12v10H6zM8 11V7a4 4 0 0 1 8 0v4",
    "mail": "M3 5h18v14H3zM3 6l9 7 9-7",
    "check": "M5 12l5 5L20 7",
    "file": "M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6",
    "globe": "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM3 12h18M12 3c2.5 2.5 3.5 5.5 3.5 9s-1 6.5-3.5 9c-2.5-2.5-3.5-5.5-3.5-9s1-6.5 3.5-9z",
    "code": "M8 8l-4 4 4 4M16 8l4 4-4 4M14 5l-4 14",
    "bolt": "M13 2 4 14h7l-1 8 9-12h-7z",
    "chart": "M4 20V10M10 20V4M16 20v-8M2 20h20",
    "search": "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4",
    "spark": "M12 3l2 5 5 2-5 2-2 5-2-5-5-2 5-2z",
    "list": "M4 6h16M4 12h16M4 18h16",
    "queue": "M4 7h16M4 12h16M4 17h10",
    "key": "M8 15a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 11h9M18 11v3M21 11v3",
    "bell": "M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4",
    "phone": "M7 2h10v20H7zM11 18h2",
    "card": "M3 6h18v12H3zM3 10h18M7 15h4",
    "shield": "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z",
}

R, PAD = 30, 56            # circle radius, canvas padding
LABEL, SUB, TITLE = 24, 19, 34
SUB_LH, TITLE_LH = 27, 44
GAP_EDGE = 12              # gap between circle and connector end
SPEED = 50                 # flow dot speed, px/s (user prefers slow, calm motion)


def text_w(s, size, bold=False):
    w = 0.0
    for ch in s:
        if wide(ch):
            w += 1.0
        elif ch in "il.,:;'|!ftjrI ":
            w += 0.32
        elif ch.isupper() or ch in "mwMW@%":
            w += 0.7
        else:
            w += 0.56
    return w * size * (1.06 if bold else 1)


def wide(ch):
    return unicodedata.east_asian_width(ch) in "WF" or ord(ch) > 0x1F000  # CJK, emoji


def wrap(s, size, max_w, bold=False):
    # CJK has no spaces, so each wide character is its own breakable token
    tokens = re.findall(r"\S", s) if any(wide(c) for c in s) else s.split()
    lines, cur = [], ""
    for tok in tokens:
        join = "" if cur and (wide(tok[0]) or wide(cur[-1])) else " "
        trial = (cur + join + tok).strip()
        if cur and text_w(trial, size, bold) > max_w:
            lines.append(cur)
            cur = tok
        else:
            cur = trial
    return lines + ([cur] if cur else [])


def load(path):
    with open(path, encoding="utf-8") as f:
        spec = json.load(f)
    nodes = spec.get("nodes") or sys.exit("spec needs at least one node")
    if spec.get("direction", "down") not in ("down", "right"):
        sys.exit("direction must be 'down' or 'right'")
    for i, n in enumerate(nodes):
        if not n.get("label"):
            sys.exit(f"node {i} has no label")
        n.setdefault("id", str(i))
        n.setdefault("tone", TONE_CYCLE[i % len(TONE_CYCLE)])
        if n["tone"] not in TONES:
            sys.exit(f"unknown tone {n['tone']!r}; use one of {', '.join(TONES)}")
        if n.get("icon") not in ICONS:
            print(f"warning: node {n['id']!r} icon {n.get('icon')!r} unknown, showing its initial; "
                  f"use one of {', '.join(ICONS)}", file=sys.stderr)
    ids = [n["id"] for n in nodes]
    if len(set(ids)) != len(ids):
        sys.exit("duplicate node ids")
    raw = spec["edges"] if "edges" in spec else [[a, b] for a, b in zip(ids, ids[1:])]
    edges = []
    for e in raw:
        e = {"from": e[0], "to": e[1]} if isinstance(e, list) else dict(e)
        for k in ("from", "to"):
            if e[k] not in ids:
                sys.exit(f"edge refers to unknown node {e[k]!r}")
        if e["from"] == e["to"]:
            sys.exit(f"self-loop on {e['from']!r} not supported; drop it or route via another node")
        edges.append(e)
    return spec, nodes, edges


def rank(nodes, edges):
    """Longest-path layering; edges that close a cycle are marked back edges."""
    out = {n["id"]: [] for n in nodes}
    for e in edges:
        out[e["from"]].append(e)
    state, order = {}, []

    def dfs(u):
        state[u] = 1
        for e in out[u]:
            v = e["to"]
            if state.get(v) == 1:
                e["back"] = True
            elif v not in state:
                dfs(v)
        state[u] = 2
        order.append(u)

    for n in nodes:
        if n["id"] not in state:
            dfs(n["id"])
    r = {n["id"]: 0 for n in nodes}
    for u in reversed(order):
        for e in out[u]:
            if not e.get("back"):
                r[e["to"]] = max(r[e["to"]], r[u] + 1)
    return r


def layout(spec, nodes, edges):
    down = spec.get("direction", "down") != "right"
    ranks = rank(nodes, edges)
    layers = {}
    for n in nodes:
        layers.setdefault(ranks[n["id"]], []).append(n)
    # one barycentre pass so children sit under their parents
    pos = {}
    for k in sorted(layers):
        if k:
            def bary(n):
                ps = [pos[e["from"]] for e in edges if e["to"] == n["id"] and not e.get("back") and e["from"] in pos]
                return sum(ps) / len(ps) if ps else 0
            layers[k].sort(key=bary)
        for i, n in enumerate(layers[k]):
            pos[n["id"]] = i
    sub_w = 330 if down else 210
    for n in nodes:
        n["subs"] = wrap(n.get("sub", ""), SUB, sub_w)
        if len(n["subs"]) > 2:
            print(f"warning: sub-line of {n['id']!r} wraps to {len(n['subs'])} lines; shorten it", file=sys.stderr)
        n["tw"] = max([text_w(n["label"], LABEL, True)] + [text_w(s, SUB) for s in n["subs"]])
    width_of = max(len(l) for l in layers.values())
    # back edges and layer-skipping edges loop round the free side, each a little wider
    side = [e for e in edges if e.get("back") or ranks[e["to"]] - ranks[e["from"]] > 1]
    for k, e in enumerate(side):
        e["bend"] = -(100 + 36 * k)
    has_back = bool(side)
    extra = 60 + 36 * max(0, len(side) - 1)
    if down:  # room for a label pill centred on the outermost loop
        extra += max([text_w(e["label"], 15) / 2 + 16 for e in side if e.get("label")] or [0])
    if down:
        col = max(2 * R + 22 + n["tw"] for n in nodes) + 72
        x0 = PAD + R + (extra if has_back else 0)
        y = PAD + R
        for k in sorted(layers):
            off = (width_of - len(layers[k])) / 2 * col
            bottom = 0
            for i, n in enumerate(layers[k]):
                n["cx"], n["cy"] = x0 + off + i * col, y
                bottom = max(bottom, y + R, y + 14 + len(n["subs"]) * SUB_LH)
            y = bottom + 78 + R
        W = x0 - R + width_of * col - 72 + PAD
        H = y - 78 - R + PAD
    else:
        col = max(max(n["tw"] for n in nodes) + 56, 2 * R + 120)
        row = max(2 * R + 40 + len(n["subs"]) * SUB_LH for n in nodes) + 56
        x0, y0 = PAD + col / 2, PAD + R + (extra if has_back else 0)
        for k in sorted(layers):
            off = (width_of - len(layers[k])) / 2 * row
            for i, n in enumerate(layers[k]):
                n["cx"], n["cy"] = x0 + k * col, y0 + off + i * row
        W = PAD * 2 + (max(layers) + 1) * col
        H = y0 - R + width_of * row - 56 + PAD
    return down, W, H


def bezier_len(p):
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = p
    pts = []
    for i in range(21):
        t = i / 20
        a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3
        pts.append((a * x0 + b * x1 + c * x2 + d * x3, a * y0 + b * y1 + c * y2 + d * y3))
    return sum(math.dist(pts[i], pts[i + 1]) for i in range(20)), pts[10]


def edge_curve(a, b, down, bend=None, outer=0):
    """outer: smallest cx (down) or cy (right) of any node, so loops pass outside every column/row."""
    g = R + GAP_EDGE
    if bend is not None:  # loop around the free side
        c = outer - g + bend
        if down:
            s, t = (a["cx"] - g, a["cy"]), (b["cx"] - g, b["cy"])
            return [s, (c, s[1]), (c, t[1]), t]
        s, t = (a["cx"], a["cy"] - g), (b["cx"], b["cy"] - g)
        return [s, (s[0], c), (t[0], c), t]
    if down:
        s, t = (a["cx"], a["cy"] + g), (b["cx"], b["cy"] - g)
        m = (s[1] + t[1]) / 2
        return [s, (s[0], m), (t[0], m), t]
    s, t = (a["cx"] + g, a["cy"]), (b["cx"] - g, b["cy"])
    m = (s[0] + t[0]) / 2
    return [s, (m, s[1]), (m, t[1]), t]


def render(spec, nodes, edges):
    down, W, H = layout(spec, nodes, edges)
    title_lines, top = [], 0
    if spec.get("title"):
        W = max(W, 560)
        title_lines = wrap(spec["title"], TITLE, W - 2 * PAD - 64, True)
        W = max(W, max(text_w(l, TITLE, True) for l in title_lines) + 2 * PAD + 64)
        top = len(title_lines) * TITLE_LH + 56 + 64
    W, H = math.ceil(W), math.ceil(H + top)
    animate = spec.get("animate", True)
    alt = escape(spec.get("title") or " → ".join(n["label"] for n in nodes), {'"': "&quot;"})
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="{alt}">',
         f'<title>{alt}</title>',
         '<style>',
         f'text{{font-family:{FONT}}} .l{{font-size:{LABEL}px;font-weight:650;fill:{INK}}} '
         f'.s{{font-size:{SUB}px;fill:{MUTED}}} .t{{font-size:{TITLE}px;font-weight:700;fill:{INK}}} '
         f'.el{{font-size:15px;fill:{MUTED}}} .e{{fill:none;stroke:{LINE};stroke-width:2.2;stroke-linecap:round}} '
         '@media (prefers-reduced-motion: reduce){.flow{display:none}}',
         '</style>',
         f'<defs><marker id="arr" viewBox="0 0 12 14" refX="10" refY="7" markerWidth="12" markerHeight="14" '
         f'markerUnits="userSpaceOnUse" orient="auto"><path d="M2 1.5 10 7 2 12.5" fill="none" stroke="{LINE}" '
         'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></marker></defs>',
         f'<rect width="{W}" height="{H}" fill="{BG}"/>']
    if title_lines:
        bh = len(title_lines) * TITLE_LH + 56
        o.append(f'<rect x="{PAD}" y="{PAD}" width="{W - 2 * PAD}" height="{bh}" rx="28" fill="{TITLE_BG}"/>')
        for i, l in enumerate(title_lines):
            o.append(f'<text class="t" x="{PAD + 32}" y="{PAD + 28 + 34 + i * TITLE_LH}">{escape(l)}</text>')
    o.append(f'<g transform="translate(0 {top})">')
    byid = {n["id"]: n for n in nodes}
    outer = min(n["cx"] if down else n["cy"] for n in nodes)
    labels = []  # drawn after nodes so circles never cover them
    for i, e in enumerate(edges):
        a, b = byid[e["from"]], byid[e["to"]]
        clear_path = e.get("bend") and not e.get("back") and (a["cx"] if down else a["cy"]) != (b["cx"] if down else b["cy"])
        p = edge_curve(a, b, down, None if clear_path else e.get("bend"), outer)
        d = f'M{p[0][0]:.1f} {p[0][1]:.1f}C{p[1][0]:.1f} {p[1][1]:.1f} {p[2][0]:.1f} {p[2][1]:.1f} {p[3][0]:.1f} {p[3][1]:.1f}'
        dash = ' stroke-dasharray="6 7"' if e.get("dashed") else ""
        o.append(f'<path id="e{i}" class="e" d="{d}" marker-end="url(#arr)"{dash}/>')
        length, mid = bezier_len(p)
        if animate:
            dur = max(2.0, length / SPEED)
            n = max(2, min(4, round(length / 45)))
            o.append('<g class="flow">')
            for k in range(n):
                b = f'-{dur * k / n:.2f}s'
                o.append(f'<circle r="3.6" fill="{LINE}" opacity="0"><animateMotion dur="{dur:.2f}s" begin="{b}" '
                         f'repeatCount="indefinite"><mpath href="#e{i}"/></animateMotion>'
                         f'<animate attributeName="opacity" values="0;1;1;0" keyTimes="0;0.15;0.8;1" dur="{dur:.2f}s" '
                         f'begin="{b}" repeatCount="indefinite"/></circle>')
            o.append('</g>')
        if e.get("label"):
            lw = text_w(e["label"], 15) + 16
            if e.get("bend") and not clear_path:  # sits on the loop's outer apex
                lx, ly = mid[0] - lw / 2, mid[1]
            else:
                lx, ly = (mid[0] + 14, mid[1]) if down else (mid[0] - lw / 2, mid[1] - 22)
            labels.append(f'<rect x="{lx:.0f}" y="{ly - 12:.0f}" width="{lw:.0f}" height="24" rx="12" fill="{BG}"/>'
                     f'<text class="el" x="{lx + 8:.0f}" y="{ly + 5:.0f}">{escape(e["label"])}</text>')
    for n in nodes:
        fill, ink = TONES[n["tone"]]
        cx, cy = n["cx"], n["cy"]
        ring = f' stroke="{ink}" stroke-opacity=".35" stroke-width="3"' if n.get("focus") else ""
        o.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{R}" fill="{fill}"{ring}/>')
        icon = ICONS.get(n.get("icon", ""))
        if icon:
            o.append(f'<path d="{icon}" transform="translate({cx - 15:.1f} {cy - 15:.1f}) scale(1.25)" fill="none" '
                     f'stroke="{ink}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>')
        else:
            o.append(f'<text x="{cx:.1f}" y="{cy + 8:.1f}" text-anchor="middle" style="font-size:22px;font-weight:700;fill:{ink}">'
                     f'{escape(n["label"][:1].upper())}</text>')
        if down:
            tx, anchor, ty = cx + R + 22, "", cy + 8
        else:
            tx, anchor, ty = cx, ' text-anchor="middle"', cy + R + 36
        o.append(f'<text class="l" x="{tx:.1f}" y="{ty:.1f}"{anchor}>{escape(n["label"])}</text>')
        for j, s in enumerate(n["subs"]):
            o.append(f'<text class="s" x="{tx:.1f}" y="{ty + 30 + j * SUB_LH:.1f}"{anchor}>{escape(s)}</text>')
    o += labels
    o.append('</g></svg>')
    return "\n".join(o), W, H


BROWSERS = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
            os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
            "google-chrome", "chromium", "chromium-browser", "microsoft-edge", "msedge", "chrome")


def to_png(svg_path):
    """Screenshot an SVG at its viewBox size with headless Chrome/Chromium/Edge."""
    m = re.search(r'viewBox="[\d.-]+ [\d.-]+ ([\d.]+) ([\d.]+)"', Path(svg_path).read_text(encoding="utf-8"))
    W, H = (math.ceil(float(v)) for v in m.groups()) if m else (1200, 800)
    browser = next((b for b in BROWSERS if shutil.which(b) or os.path.exists(b)), None)
    if not browser:
        print("no Chrome/Chromium/Edge found; skipped PNG")
        return
    png = os.path.splitext(svg_path)[0] + ".png"
    if os.path.exists(png):
        os.remove(png)  # never report a stale preview as fresh
    run = subprocess.run([browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--window-size={W},{H}",
                          f"--screenshot={os.path.abspath(png)}", Path(svg_path).resolve().as_uri()],
                         capture_output=True, timeout=60)
    print(png if run.returncode == 0 and os.path.exists(png) else "PNG render failed")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--png-only" in sys.argv and len(args) == 1:
        to_png(args[0])
        sys.exit()
    if len(args) != 2:
        sys.exit(__doc__)
    svg, W, H = render(*load(args[0]))
    Path(args[1]).write_text(svg, encoding="utf-8")
    print(f"{args[1]} {W}x{H}")
    if "--png" in sys.argv:
        to_png(args[1])
