#!/usr/bin/env python3
"""
Generates a single composite SVG "landing page" for the GitHub profile README,
in the spirit of the GitSkins contribution-city template, but self-hosted and
free: built entirely from the GitHub REST API + the public contribution
calendar page, with no third-party service involved.

Run inside GitHub Actions (full outbound internet, GITHUB_TOKEN with repo
read access). Writes assets/landing.svg.
"""
import base64
import html
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone

USERNAME = os.environ.get("USERNAME", "TosanAsor")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
FEATURED_REPOS = os.environ.get(
    "FEATURED_REPOS",
    "decision-based-attacks-imagenet,sdn-ids-cross-dataset,stlukehospital-website,uav-security-framework",
).split(",")

API = "https://api.github.com"


def gh_get(path):
    req = urllib.request.Request(f"{API}{path}")
    req.add_header("Accept", "application/vnd.github+json")
    if TOKEN:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def fetch_user():
    return gh_get(f"/users/{USERNAME}")


def fetch_repo(name):
    return gh_get(f"/repos/{USERNAME}/{name}")


def fetch_languages(name):
    return gh_get(f"/repos/{USERNAME}/{name}/languages")


def fetch_all_public_repos():
    repos, page = [], 1
    while True:
        batch = gh_get(f"/users/{USERNAME}/repos?per_page=100&page={page}&type=owner")
        if not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return repos


def fetch_contribution_calendar():
    """Scrape the public contribution calendar (no auth needed, mirrors what
    the profile page itself shows). Returns list of (date, count).

    GitHub's markup for this fragment has changed shape a few times, so this
    tries several extraction strategies rather than assuming one exact HTML
    structure, and falls back gracefully (never raises) if none match."""
    url = f"https://github.com/users/{USERNAME}/contributions"
    req = urllib.request.Request(url, headers={"User-Agent": "profile-landing-script"})
    with urllib.request.urlopen(req, timeout=20) as r:
        body = r.read().decode("utf-8", "replace")

    # Strategy 1 (older markup): <rect data-date="..." data-count="N" ...>
    rects = re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"[^>]{0,200}?data-count="(\d+)"', body)
    if rects:
        return [(d, int(c)) for d, c in rects]

    # Strategy 2: cells carry data-date (in document order), and somewhere in
    # the page (inline text, title/aria-label attrs, or tool-tip elements)
    # there is a matching list of "<N> contributions on <Month Day>" /
    # "No contributions on <Month Day>" phrases in the same order. Zip them
    # by position rather than by id, since id formats change but order
    # (earliest date first) is stable.
    dates = re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"', body)
    phrase_matches = re.findall(
        r'(?:No contributions|([\d,]+)\s+contributions?)\s+on\s+[A-Z][a-z]+\s+\d{1,2}', body
    )
    counts = [0 if not p else int(p.replace(",", "")) for p in phrase_matches]
    if dates and counts:
        n = min(len(dates), len(counts))
        if n < len(dates) or n < len(counts):
            print(
                f"contribution calendar: {len(dates)} dates vs {len(counts)} count phrases, using first {n}",
                file=sys.stderr,
            )
        return list(zip(dates[:n], counts[:n]))

    print("contribution calendar: no recognizable markup found", file=sys.stderr)
    if os.environ.get("DEBUG_HTML"):
        idx = body.find("data-date")
        print(body[max(0, idx - 200): idx + 1500], file=sys.stderr)
    return []


def fetch_avatar_data_uri(url):
    """SVGs referenced via <img> in a README are rendered as a "static image":
    the browser will NOT fetch external resources they reference (no remote
    <image href>, no stylesheets, no scripts). So the avatar has to be
    embedded inline as a base64 data: URI, not linked remotely."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "profile-landing-script"})
        with urllib.request.urlopen(req, timeout=20) as r:
            content_type = r.headers.get_content_type() or "image/png"
            data = r.read()
        b64 = base64.b64encode(data).decode("ascii")
        return f"data:{content_type};base64,{b64}"
    except Exception as e:
        print(f"avatar fetch failed: {e}", file=sys.stderr)
        return ""


def relative_time(iso_ts):
    then = datetime.strptime(iso_ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    delta = datetime.now(timezone.utc) - then
    d = delta.days
    if d < 1:
        return "today"
    if d < 2:
        return "yesterday"
    if d < 30:
        return f"{d}d ago"
    if d < 365:
        return f"{d // 30}mo ago"
    return f"{d // 365}y ago"


def esc(s):
    return html.escape(s or "", quote=True)


LANG_COLOR = {
    "Python": "#3b82f6",
    "Jupyter Notebook": "#f97316",
    "HTML": "#ef4444",
    "C": "#64748b",
    "CSS": "#a855f7",
    "JavaScript": "#eab308",
    "Shell": "#22c55e",
}


def lang_color(name):
    return LANG_COLOR.get(name, "#2dd4bf")


def build_svg(user, repos_meta, stars_total, public_repo_count, days):
    W = 900
    pad = 36
    card_x = pad
    card_w = W - 2 * pad

    active_days = [(d, c) for d, c in days if c > 0]
    total_contrib = sum(c for _, c in days)
    active_count = len(active_days)
    busiest = max((c for _, c in days), default=0)

    y = 30
    parts = []

    def rect_card(x, y, w, h, rx=18):
        return (
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" '
            f'fill="url(#cardGrad)" stroke="#2dd4bf" stroke-opacity="0.35" stroke-width="1.5"/>'
        )

    def section_title(title, y):
        return (
            f'<text x="{pad}" y="{y}" font-size="28" font-weight="700" fill="#f8fafc" '
            f'font-family="Segoe UI, Helvetica, Arial, sans-serif">{esc(title)}</text>'
            f'<line x1="{pad}" y1="{y + 14}" x2="{W - pad}" y2="{y + 14}" '
            f'stroke="#1e3a37" stroke-width="2"/>'
        )

    # ---- Header card ----
    header_h = 190
    parts.append(rect_card(card_x, y, card_w, header_h))
    avatar_r = 58
    ax, ay = card_x + 48 + avatar_r, y + header_h / 2
    parts.append(
        f'<clipPath id="avatarClip"><circle cx="{ax}" cy="{ay}" r="{avatar_r}"/></clipPath>'
    )
    parts.append(
        f'<circle cx="{ax}" cy="{ay}" r="{avatar_r + 4}" fill="none" stroke="#2dd4bf" stroke-width="2"/>'
    )
    avatar_uri = user.get("avatar_data_uri") or user.get("avatar_url", "")
    parts.append(
        f'<image href="{esc(avatar_uri)}" x="{ax - avatar_r}" y="{ay - avatar_r}" '
        f'width="{avatar_r * 2}" height="{avatar_r * 2}" clip-path="url(#avatarClip)"/>'
    )
    tx = ax + avatar_r + 36
    parts.append(
        f'<text x="{tx}" y="{y + 56}" font-size="15" letter-spacing="2" fill="#2dd4bf" '
        f'font-family="Consolas, monospace">@{esc(user.get("login", USERNAME))}</text>'
    )
    parts.append(
        f'<text x="{tx}" y="{y + 92}" font-size="34" font-weight="800" fill="#ffffff" '
        f'font-family="Segoe UI, Helvetica, Arial, sans-serif">{esc(user.get("name") or user.get("login"))}</text>'
    )
    tagline = user.get("bio") or "Building in Python — cybersecurity & AI security research."
    parts.append(
        f'<text x="{tx}" y="{y + 120}" font-size="16" fill="#94a3b8" '
        f'font-family="Segoe UI, Helvetica, Arial, sans-serif">{esc(tagline)}</text>'
    )
    # language pills
    langs = []
    seen = set()
    for r in repos_meta:
        for lang in r.get("lang_order", []):
            if lang not in seen:
                seen.add(lang)
                langs.append(lang)
    px = tx
    py = y + 146
    for lang in langs[:4]:
        w = 18 + 9 * len(lang)
        parts.append(
            f'<rect x="{px}" y="{py}" width="{w}" height="30" rx="15" fill="none" '
            f'stroke="#2dd4bf" stroke-opacity="0.5" stroke-width="1.3"/>'
        )
        parts.append(
            f'<text x="{px + w / 2}" y="{py + 20}" font-size="13" fill="#5eead4" text-anchor="middle" '
            f'font-family="Segoe UI, Helvetica, Arial, sans-serif">{esc(lang)}</text>'
        )
        px += w + 12
    y += header_h + 50

    # ---- City section ----
    parts.append(section_title("The city I built this year", y))
    y += 36
    city_h = 300
    parts.append(rect_card(card_x, y, card_w, city_h))
    stat_x = card_x + 36
    parts.append(
        f'<text x="{stat_x}" y="{y + 48}" font-size="13" letter-spacing="2" fill="#5eead4" '
        f'font-family="Consolas, monospace">CONTRIBUTION CITY</text>'
    )
    parts.append(
        f'<text x="{stat_x}" y="{y + 92}" font-size="40" font-weight="800" fill="#f8fafc" '
        f'font-family="Segoe UI, Helvetica, Arial, sans-serif">{total_contrib}</text>'
    )
    parts.append(
        f'<text x="{stat_x}" y="{y + 116}" font-size="14" fill="#94a3b8" '
        f'font-family="Segoe UI, Helvetica, Arial, sans-serif">contributions in the last year</text>'
    )
    parts.append(
        f'<text x="{stat_x}" y="{y + 150}" font-size="13" fill="#5eead4" '
        f'font-family="Segoe UI, Helvetica, Arial, sans-serif">{active_count} active days</text>'
    )
    parts.append(
        f'<text x="{stat_x}" y="{y + 172}" font-size="13" fill="#5eead4" '
        f'font-family="Segoe UI, Helvetica, Arial, sans-serif">Busiest day: {busiest}</text>'
    )
    parts.append(
        f'<text x="{stat_x}" y="{y + city_h - 18}" font-size="12" fill="#64748b" '
        f'font-family="Consolas, monospace">@{esc(user.get("login", USERNAME))}</text>'
    )

    # isometric skyline: one building per active day, laid along a diagonal strip
    road_x0, road_y0 = card_x + 330, y + 40
    road_len = card_w - 380
    road_count = max(len(active_days), 1)
    max_c = max(busiest, 1)
    parts.append(
        f'<polygon points="{road_x0},{road_y0+10} {road_x0+road_len},{road_y0+road_len*0.55+10} '
        f'{road_x0+road_len-70},{road_y0+road_len*0.55+70} {road_x0-70},{road_y0+80}" '
        f'fill="#134e4a" fill-opacity="0.45"/>'
    )
    n = min(road_count, 40)
    step = active_days[-n:] if len(active_days) > n else active_days
    for i, (date, count) in enumerate(step):
        t = i / max(len(step) - 1, 1)
        bx = road_x0 + t * (road_len - 40)
        by = road_y0 + t * (road_len * 0.55 - 20)
        bh = 14 + 70 * (count / max_c)
        w = 16
        depth = 9
        top_y = by - bh
        parts.append(
            f'<g>'
            f'<polygon points="{bx},{top_y} {bx+w},{top_y-depth*0.5} {bx+w},{by-depth*0.5} {bx},{by}" fill="#2dd4bf"/>'
            f'<polygon points="{bx+w},{top_y-depth*0.5} {bx+w+depth},{top_y-depth} {bx+w+depth},{by-depth} {bx+w},{by-depth*0.5}" fill="#0d9488"/>'
            f'<polygon points="{bx},{top_y} {bx+w},{top_y-depth*0.5} {bx+w+depth},{top_y-depth} {bx+depth},{top_y-depth*0.5}" fill="#5eead4"/>'
            f'</g>'
        )
    y += city_h + 50

    # ---- Population / stats ----
    parts.append(section_title("Population", y))
    y += 36
    stats_h = 140
    parts.append(rect_card(card_x, y, card_w, stats_h))
    parts.append(
        f'<text x="{card_x + 28}" y="{y + 34}" font-size="18" font-weight="700" fill="#f8fafc" '
        f'font-family="Segoe UI, Helvetica, Arial, sans-serif">Profile Signal</text>'
    )
    parts.append(
        f'<text x="{card_x + 28}" y="{y + 54}" font-size="12" fill="#64748b" '
        f'font-family="Segoe UI, Helvetica, Arial, sans-serif">Live GitHub stats, refreshed daily</text>'
    )
    tiles = [
        ("Stars", stars_total, "#2dd4bf"),
        ("Contributions", total_contrib, "#a855f7"),
        ("Repos", public_repo_count, "#3b82f6"),
        ("Followers", user.get("followers", 0), "#22d3ee"),
    ]
    tile_w = (card_w - 56) / 4
    for i, (label, val, color) in enumerate(tiles):
        tx0 = card_x + 28 + i * (tile_w + 10)
        parts.append(
            f'<text x="{tx0}" y="{y + 86}" font-size="13" fill="#94a3b8" '
            f'font-family="Segoe UI, Helvetica, Arial, sans-serif">{label}</text>'
        )
        parts.append(
            f'<text x="{tx0}" y="{y + 112}" font-size="26" font-weight="800" fill="{color}" '
            f'font-family="Segoe UI, Helvetica, Arial, sans-serif">{val}</text>'
        )
        bar_w = tile_w - 16
        frac = min(val / 60.0, 1.0) if val else 0.02
        parts.append(
            f'<rect x="{tx0}" y="{y + 122}" width="{bar_w}" height="4" rx="2" fill="#1e293b"/>'
        )
        parts.append(
            f'<rect x="{tx0}" y="{y + 122}" width="{bar_w * frac}" height="4" rx="2" fill="{color}"/>'
        )
    y += stats_h + 50

    # ---- Landmarks / projects ----
    parts.append(section_title("Landmarks", y))
    y += 36
    grid_h = 340
    cols, rows = 2, 2
    gap = 20
    cell_w = (card_w - gap) / cols
    cell_h = (grid_h - gap) / rows
    for idx, r in enumerate(repos_meta[:4]):
        col, row = idx % cols, idx // cols
        cx = card_x + col * (cell_w + gap)
        cy = y + row * (cell_h + gap)
        parts.append(rect_card(cx, cy, cell_w, cell_h, rx=14))
        color = lang_color(r["language"])
        parts.append(f'<circle cx="{cx + 22}" cy="{cy + 28}" r="5" fill="{color}"/>')
        parts.append(
            f'<text x="{cx + 36}" y="{cy + 33}" font-size="16" font-weight="700" fill="#f8fafc" '
            f'font-family="Segoe UI, Helvetica, Arial, sans-serif">{esc(r["name"])}</text>'
        )
        desc = r.get("description") or "No description provided."
        if len(desc) > 46:
            desc = desc[:43] + "..."
        parts.append(
            f'<text x="{cx + 22}" y="{cy + 58}" font-size="12" fill="#94a3b8" '
            f'font-family="Segoe UI, Helvetica, Arial, sans-serif">{esc(desc)}</text>'
        )
        pill_w = 20 + 8 * len(r["language"])
        parts.append(
            f'<rect x="{cx + 22}" y="{cy + cell_h - 46}" width="{pill_w}" height="22" rx="11" '
            f'fill="none" stroke="{color}" stroke-opacity="0.6"/>'
        )
        parts.append(
            f'<text x="{cx + 22 + pill_w / 2}" y="{cy + cell_h - 30}" font-size="11" fill="{color}" '
            f'text-anchor="middle" font-family="Segoe UI, Helvetica, Arial, sans-serif">{esc(r["language"])}</text>'
        )
        parts.append(
            f'<text x="{cx + 22}" y="{cy + cell_h - 12}" font-size="11" fill="#64748b" '
            f'font-family="Segoe UI, Helvetica, Arial, sans-serif">'
            f'★ {r["stars"]}  updated {esc(r["updated"])}</text>'
        )
        # donut ring (top-language percentage)
        rcx, rcy, rr = cx + cell_w - 48, cy + 50, 28
        circumference = 2 * 3.14159 * rr
        frac = r["lang_pct"] / 100.0
        parts.append(
            f'<circle cx="{rcx}" cy="{rcy}" r="{rr}" fill="none" stroke="#1e293b" stroke-width="6"/>'
        )
        parts.append(
            f'<circle cx="{rcx}" cy="{rcy}" r="{rr}" fill="none" stroke="{color}" stroke-width="6" '
            f'stroke-dasharray="{circumference * frac:.1f} {circumference:.1f}" '
            f'stroke-linecap="round" transform="rotate(-90 {rcx} {rcy})"/>'
        )
        parts.append(
            f'<text x="{rcx}" y="{rcy + 5}" font-size="13" font-weight="700" fill="#f8fafc" '
            f'text-anchor="middle" font-family="Segoe UI, Helvetica, Arial, sans-serif">{r["lang_pct"]}%</text>'
        )
    y += grid_h + 50

    # ---- Visit / footer ----
    parts.append(section_title("Visit", y))
    y += 36
    visit_h = 72
    parts.append(rect_card(card_x, y, card_w, visit_h))
    parts.append(
        f'<text x="{W/2}" y="{y + 44}" font-size="16" fill="#2dd4bf" text-anchor="middle" '
        f'font-family="Segoe UI, Helvetica, Arial, sans-serif">github.com/{esc(user.get("login", USERNAME))}</text>'
    )
    y += visit_h + 30
    parts.append(
        f'<text x="{W/2}" y="{y}" font-size="12" fill="#475569" text-anchor="middle" '
        f'font-family="Segoe UI, Helvetica, Arial, sans-serif">'
        f'{esc(user.get("name") or user.get("login"))} · self-hosted skyline, built with the GitHub REST API</text>'
    )
    y += 26

    total_h = y + pad

    defs = (
        '<defs>'
        '<linearGradient id="cardGrad" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0%" stop-color="#0f2e2b"/>'
        '<stop offset="100%" stop-color="#0a1f1c"/>'
        '</linearGradient>'
        '</defs>'
    )

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="{W}" height="{total_h}" viewBox="0 0 {W} {total_h}">'
        f'<rect width="{W}" height="{total_h}" fill="#05080a"/>'
        f'{defs}'
        f'{"".join(parts)}'
        f'</svg>'
    )
    return svg


def main():
    user = fetch_user()
    user["avatar_data_uri"] = fetch_avatar_data_uri(user.get("avatar_url", ""))
    all_repos = fetch_all_public_repos()
    stars_total = sum(r.get("stargazers_count", 0) for r in all_repos if not r.get("fork"))
    public_repo_count = user.get("public_repos", len(all_repos))

    repos_meta = []
    for name in FEATURED_REPOS:
        name = name.strip()
        if not name:
            continue
        try:
            r = fetch_repo(name)
            langs = fetch_languages(name)
        except Exception as e:
            print(f"skip {name}: {e}", file=sys.stderr)
            continue
        total_bytes = sum(langs.values()) or 1
        top_lang = max(langs, key=langs.get) if langs else (r.get("language") or "Code")
        pct = round(100 * langs.get(top_lang, 0) / total_bytes)
        repos_meta.append(
            {
                "name": r["name"],
                "description": r.get("description"),
                "language": top_lang,
                "lang_pct": pct,
                "lang_order": sorted(langs, key=langs.get, reverse=True),
                "stars": r.get("stargazers_count", 0),
                "updated": relative_time(r["pushed_at"]),
            }
        )

    try:
        days = fetch_contribution_calendar()
    except Exception as e:
        print(f"contribution calendar fetch failed: {e}", file=sys.stderr)
        days = []

    svg = build_svg(user, repos_meta, stars_total, public_repo_count, days)
    os.makedirs("assets", exist_ok=True)
    with open("assets/landing.svg", "w", encoding="utf-8") as f:
        f.write(svg)
    print("wrote assets/landing.svg")


if __name__ == "__main__":
    main()
