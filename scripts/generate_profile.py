#!/usr/bin/env python3
"""Generate an animated, contribution-square GitHub profile SVG (dark + light).

Real stats come from the GitHub GraphQL API when GITHUB_TOKEN is present
(GitHub Actions provides one). Without a token the SVG is still generated,
with em dashes instead of invented numbers.
"""
import io
import json
import os
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))

FONT = {
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "X": ["10001", "01010", "00100", "00100", "00100", "01010", "10001"],
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "Z": ["11111", "00001", "00010", "00100", "01000", "10000", "11111"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    " ": ["00000"] * 7,
}

THEMES = {
    "dark": {
        "bg": "#0d1117", "panel": "#161b22", "border": "#30363d",
        "text": "#e6edf3", "muted": "#9198a1", "accent": "#fb923c",
        "levels": ["#2b1a10", "#7c2d12", "#c2410c", "#f97316", "#fdba74"],
        "empty": "#21262d",
    },
    "light": {
        "bg": "#ffffff", "panel": "#fff7ed", "border": "#fed7aa",
        "text": "#1f2328", "muted": "#59636e", "accent": "#ea580c",
        "levels": ["#ffedd5", "#fdba74", "#fb923c", "#ea580c", "#9a3412"],
        "empty": "#eaeef2",
    },
}


def fetch_stats(username):
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        return None
    query = """
    query($login: String!) {
      user(login: $login) {
        followers { totalCount }
        repositories(first: 100, ownerAffiliations: OWNER, isFork: false) {
          totalCount
          nodes {
            stargazerCount
            languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
              edges { size node { name } }
            }
          }
        }
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks { contributionDays { date contributionCount } }
          }
        }
      }
    }"""
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": {"login": username}}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                 "User-Agent": "profile-svg-generator"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.load(resp)
        user = payload["data"]["user"]
    except Exception as exc:  # keep previous numbers out rather than inventing
        print(f"warning: could not fetch stats ({exc}); using placeholders")
        return None

    repos = user["repositories"]["nodes"]
    lang_bytes = {}
    for repo in repos:
        for edge in repo["languages"]["edges"]:
            lang_bytes[edge["node"]["name"]] = lang_bytes.get(edge["node"]["name"], 0) + edge["size"]
    total_bytes = sum(lang_bytes.values()) or 1
    languages = sorted(lang_bytes.items(), key=lambda kv: -kv[1])[:5]
    languages = [(name, round(100 * size / total_bytes)) for name, size in languages]

    calendar = user["contributionsCollection"]["contributionCalendar"]
    days = [d for week in calendar["weeks"] for d in week["contributionDays"]]
    days.sort(key=lambda d: d["date"])
    counts = {d["date"]: d["contributionCount"] for d in days}

    longest = run = 0
    for d in days:
        run = run + 1 if d["contributionCount"] > 0 else 0
        longest = max(longest, run)
    current = 0
    cursor = date.today()
    if counts.get(cursor.isoformat(), 0) == 0:
        cursor -= timedelta(days=1)
    while counts.get(cursor.isoformat(), 0) > 0:
        current += 1
        cursor -= timedelta(days=1)

    return {
        "contributions": calendar["totalContributions"],
        "current_streak": current,
        "longest_streak": longest,
        "repos": user["repositories"]["totalCount"],
        "stars": sum(r["stargazerCount"] for r in repos),
        "followers": user["followers"]["totalCount"],
        "languages": languages,
        "weeks": [[d["contributionCount"] for d in w["contributionDays"]]
                  for w in calendar["weeks"]],
    }


def avatar_levels(username, size=26):
    """Pixelate the GitHub avatar into 0..4 luminance levels."""
    try:
        from PIL import Image
        req = urllib.request.Request(
            f"https://github.com/{username}.png?size=460",
            headers={"User-Agent": "profile-svg-generator"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            img = Image.open(io.BytesIO(resp.read())).convert("RGB")
        side = min(img.size)
        left, top = (img.width - side) // 2, (img.height - side) // 2
        img = img.crop((left, top, left + side, top + side)).resize((size, size))
        pixels = list(img.getdata())
        levels = []
        for r, g, b in pixels:
            lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255
            levels.append(min(4, int(lum * 5)))
        return [levels[i * size:(i + 1) * size] for i in range(size)]
    except Exception as exc:
        print(f"warning: could not pixelate avatar ({exc}); using initial")
        grid = [[0] * size for _ in range(size)]
        for y, row in enumerate(FONT["A"]):
            for x, bit in enumerate(row):
                if bit == "1":
                    for dy in range(3):
                        for dx in range(3):
                            grid[3 + y * 3 + dy][5 + x * 3 + dx] = 4
        return grid


def rect(x, y, w, h, fill, rx=2, delay=None, opacity=None):
    attrs = f'x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}"'
    if opacity is not None:
        attrs += f' opacity="{opacity}"'
    if delay is None:
        return f"<rect {attrs}/>"
    return (f'<rect {attrs} opacity="0.12">'
            f'<animate attributeName="opacity" values="0.12;1" dur="0.35s" '
            f'begin="{delay:.2f}s" fill="freeze"/></rect>')


def text(x, y, content, size, fill, weight="400", anchor="start", mono=False):
    family = "ui-monospace,SFMono-Regular,Consolas,monospace" if mono else \
        "-apple-system,Segoe UI,Helvetica,Arial,sans-serif"
    return (f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" '
            f'font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">'
            f'{escape(str(content))}</text>')


def build_svg(theme_name, stats, avatar):
    t = THEMES[theme_name]
    cfg = CONFIG
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="884" '
        f'viewBox="0 0 1200 884" role="img" '
        f'aria-label="Perfil de GitHub de {escape(cfg["display_name"])}">',
        f'<rect width="1200" height="884" rx="18" fill="{t["bg"]}" '
        f'stroke="{t["border"]}"/>',
    ]

    # Pixel avatar (26x26 squares)
    cell, gap, ax, ay = 8, 2, 48, 48
    for row_i, row in enumerate(avatar):
        for col_i, level in enumerate(row):
            # Dark theme: bright pixel -> light peach. Light theme: dark -> deep.
            idx = level if theme_name == "dark" else 4 - level
            parts.append(rect(ax + col_i * (cell + gap), ay + row_i * (cell + gap),
                              cell, cell, t["levels"][idx], rx=2,
                              delay=0.02 * (row_i + col_i) / 4))
    parts.append(text(ax, ay + 26 * (cell + gap) + 26, f'@{cfg["username"]}',
                      17, t["muted"], mono=True))

    # Name in contribution squares, lighting up one by one
    nx, ny, ncell, ngap, advance = 356, 62, 13, 3, 104
    order = 0
    for li, ch in enumerate(cfg["headline"].upper()):
        glyph = FONT.get(ch, FONT[" "])
        for row_i, row in enumerate(glyph):
            for col_i, bit in enumerate(row):
                x = nx + li * advance + col_i * (ncell + ngap)
                y = ny + row_i * (ncell + ngap)
                if bit == "1":
                    shade = t["levels"][3 + (row_i % 2)] if theme_name == "dark" \
                        else t["levels"][2 + (row_i % 2)]
                    parts.append(rect(x, y, ncell, ncell, shade, rx=3,
                                      delay=0.25 + order * 0.035))
                    order += 1
                else:
                    parts.append(rect(x, y, ncell, ncell, t["empty"], rx=3, opacity=0.55))

    parts.append(text(nx + 2, 226, cfg["display_name"], 34, t["text"], weight="700"))
    parts.append(text(nx + 2, 262, cfg["role"], 21, t["accent"], weight="600"))
    parts.append(text(nx + 2, 294, cfg["focus"], 17, t["muted"]))
    parts.append(text(nx + 2, 322, cfg["location"], 17, t["muted"], mono=True))

    parts.append(f'<line x1="48" y1="356" x2="1152" y2="356" stroke="{t["border"]}"/>')

    # About, git-log style
    parts.append(text(48, 398, "about", 20, t["accent"], weight="700", mono=True))
    y = 434
    for line in cfg["about"]:
        is_cmd = line.startswith("$")
        parts.append(text(48, y, line, 18, t["text"] if is_cmd else t["muted"],
                          weight="600" if is_cmd else "400", mono=True))
        y += 30

    # Stack chips
    parts.append(text(640, 398, "stack", 20, t["accent"], weight="700", mono=True))
    cx, cy = 640, 416
    for item in cfg["stack"]:
        w = 46 + len(item) * 10
        if cx + w > 1152:
            cx, cy = 640, cy + 46
        parts.append(f'<rect x="{cx}" y="{cy}" width="{w}" height="34" rx="8" '
                     f'fill="{t["panel"]}" stroke="{t["border"]}"/>')
        parts.append(rect(cx + 10, cy + 11, 12, 12, t["accent"], rx=3))
        parts.append(text(cx + 30, cy + 23, item, 16, t["text"], mono=True))
        cx += w + 12

    # Stats cards
    def fmt(value):
        return "—" if value is None else f"{value:,}"
    cards = [
        ("contribuciones (1 año)", fmt(stats and stats["contributions"])),
        ("racha actual", (fmt(stats and stats["current_streak"]) +
                          (" días" if stats else ""))),
        ("repositorios", fmt(stats and stats["repos"])),
        ("estrellas", fmt(stats and stats["stars"])),
    ]
    card_w, card_y = 264, 636
    for i, (label, value) in enumerate(cards):
        x = 48 + i * (card_w + 16)
        parts.append(f'<rect x="{x}" y="{card_y}" width="{card_w}" height="92" rx="12" '
                     f'fill="{t["panel"]}" stroke="{t["border"]}"/>')
        parts.append(rect(x + 18, card_y + 18, 12, 12, t["accent"], rx=3,
                          delay=1.4 + i * 0.15))
        parts.append(text(x + 18, card_y + 64, value, 32, t["text"], weight="700"))
        parts.append(text(x + 18, card_y + 84, label, 14, t["muted"], mono=True))

    # Contribution heatmap (real calendar when stats are available)
    parts.append(text(48, 766, "contribuciones", 16, t["muted"], mono=True))
    weeks = stats["weeks"] if stats else [[0] * 7 for _ in range(53)]
    hx, hy, hcell, hgap = 48, 776, 10, 3
    for wi, week in enumerate(weeks[-53:]):
        for di, count in enumerate(week):
            if count == 0:
                fill = t["empty"]
            elif count <= 2:
                fill = t["levels"][1]
            elif count <= 5:
                fill = t["levels"][2]
            elif count <= 9:
                fill = t["levels"][3]
            else:
                fill = t["levels"][4] if theme_name == "dark" else t["levels"][3]
            parts.append(rect(hx + wi * (hcell + hgap), hy + di * (hcell + hgap),
                              hcell, hcell, fill, rx=2,
                              delay=1.6 + wi * 0.012 if count else None,
                              opacity=None if count else 0.7))

    # Top languages, or a note until the first automated run
    lx = 772
    parts.append(text(lx, 766, "lenguajes", 16, t["muted"], mono=True))
    if stats and stats["languages"]:
        ly = 790
        for name, pct in stats["languages"]:
            parts.append(text(lx, ly, name, 15, t["text"], mono=True))
            parts.append(f'<rect x="{lx + 150}" y="{ly - 11}" width="160" height="10" '
                         f'rx="5" fill="{t["empty"]}"/>')
            parts.append(f'<rect x="{lx + 150}" y="{ly - 11}" '
                         f'width="{max(6, int(160 * pct / 100))}" height="10" rx="5" '
                         f'fill="{t["accent"]}"/>')
            parts.append(text(lx + 322, ly, f"{pct}%", 15, t["muted"], mono=True))
            ly += 21
    else:
        parts.append(text(lx, 792, "se actualiza a diario", 15, t["muted"], mono=True))
        parts.append(text(lx, 816, "con GitHub Actions", 15, t["muted"], mono=True))

    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def main():
    username = os.environ.get("GH_USERNAME") or CONFIG["username"]
    stats = fetch_stats(username)
    avatar = avatar_levels(username)
    assets = ROOT / "assets"
    assets.mkdir(exist_ok=True)
    for theme in ("dark", "light"):
        out = assets / f"profile-{theme}.svg"
        out.write_text(build_svg(theme, stats, avatar), encoding="utf-8")
        print(f"wrote {out} ({out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
