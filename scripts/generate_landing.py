#!/usr/bin/env python3
"""
Generates a self-hosted GitHub profile landing page for TosanAsor/TosanAsor.

The page is deliberately built as several separate SVG pieces, not one flat
image, because an SVG embedded in a README is rendered by GitHub as a static
picture with no clickable regions. By emitting each piece as its own file and
wiring the links in README.md (an <a> wrapping each <img>), the language pills
and project cards become real links while the page still reads as one layout.

Pieces written to assets/:
  - header.svg            avatar, name, tagline
  - lang-<slug>.svg       one pill per top language (linked to that language's repos)
  - population.svg        live stats (stars / contributions / repos / followers)
  - card-<repo>.svg       one card per featured repo (linked to the repo)
README.md is regenerated so the links always match the generated assets.

The "city I built this year" section is NOT drawn here: it uses the genuine
github-profile-3d-contrib output (profile-3d-contrib/profile-night-rainbow.svg),
regenerated in the same workflow.

Runs in GitHub Actions (full internet, GITHUB_TOKEN with repo read access).
"""
import base64
import html
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone

USERNAME = os.environ.get("USERNAME", "TosanAsor")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
FEATURED_REPOS = os.environ.get(
    "FEATURED_REPOS",
    "decision-based-attacks-imagenet,sdn-ids-cross-dataset,stlukehospital-website,uav-security-framework",
).split(",")

API = "https://api.github.com"
CITY_SVG = "profile-3d-contrib/profile-night-rainbow.svg"

FONT = "Segoe UI, Helvetica, Arial, sans-serif"
MONO = "Consolas, monospace"

LANG_COLOR = {
    "Python": "#3b82f6",
    "Jupyter Notebook": "#f97316",
    "HTML": "#ef4444",
    "C": "#64748b",
    "CSS": "#a855f7",
    "JavaScript": "#eab308",
    "Shell": "#22c55e",
    "TypeScript": "#2dd4bf",
}


def lang_color(name):
    return LANG_COLOR.get(name, "#2dd4bf")


def esc(s):
    return html.escape(s or "", quote=True)


def gh_get(path):
    import json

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


def fetch_avatar_data_uri(url):
    """SVGs shown via <img> do not fetch external resources, so the avatar is
    embedded inline as a base64 data: URI rather than linked remotely."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "profile-landing-script"})
        with urllib.request.urlopen(req, timeout=20) as r:
            content_type = r.headers.get_content_type() or "image/png"
            data = r.read()
        return f"data:{content_type};base64,{base64.b64encode(data).decode('ascii')}"
    except Exception as e:
        print(f"avatar fetch failed: {e}", file=sys.stderr)
        return ""


def fetch_total_contributions():
    """Read the total from the public contribution calendar fragment. Returns
    an int, or None if the markup can't be parsed (several strategies tried)."""
    url = f"https://github.com/users/{USERNAME}/contributions"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "profile-landing-script"})
        with urllib.request.urlopen(req, timeout=20) as r:
            body = r.read().decode("utf-8", "replace")
    except Exception as e:
        print(f"contribution calendar fetch failed: {e}", file=sys.stderr)
        return None

    rects = re.findall(r'data-date="\d{4}-\d{2}-\d{2}"[^>]{0,200}?data-count="(\d+)"', body)
    if rects:
        return sum(int(c) for c in rects)

    phrases = re.findall(
        r'(?:No contributions|([\d,]+)\s+contributions?)\s+on\s+[A-Z][a-z]+\s+\d{1,2}', body
    )
    if phrases:
        return sum(0 if not p else int(p.replace(",", "")) for p in phrases)

    print("contribution calendar: no recognizable markup found", file=sys.stderr)
    return None


def relative_time(iso_ts):
    then = datetime.strptime(iso_ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    d = (datetime.now(timezone.utc) - then).days
    if d < 1:
        return "today"
    if d < 2:
        return "yesterday"
    if d < 30:
        return f"{d}d ago"
    if d < 365:
        return f"{d // 30}mo ago"
    return f"{d // 365}y ago"


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


# ---------- SVG panel helpers ----------

CARD_DEFS = (
    '<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1">'
    '<stop offset="0%" stop-color="#0f2e2b"/>'
    '<stop offset="100%" stop-color="#0a1f1c"/>'
    '</linearGradient></defs>'
)


def svg_doc(w, h, inner, defs=CARD_DEFS):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
        f'viewBox="0 0 {w} {h}">{defs}{inner}</svg>'
    )


def panel(w, h, rx=18):
    return (
        f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="{rx}" '
        f'fill="url(#g)" stroke="#2dd4bf" stroke-opacity="0.35" stroke-width="1.5"/>'
    )


def build_header_svg(user):
    W, H = 820, 180
    inner = [panel(W, H)]
    r = 56
    ax, ay = 40 + r, H / 2
    inner.append(f'<clipPath id="ac"><circle cx="{ax}" cy="{ay}" r="{r}"/></clipPath>')
    inner.append(f'<circle cx="{ax}" cy="{ay}" r="{r + 4}" fill="none" stroke="#2dd4bf" stroke-width="2"/>')
    avatar = user.get("avatar_data_uri") or user.get("avatar_url", "")
    inner.append(
        f'<image href="{esc(avatar)}" x="{ax - r}" y="{ay - r}" width="{r * 2}" height="{r * 2}" '
        f'clip-path="url(#ac)"/>'
    )
    tx = ax + r + 34
    inner.append(
        f'<text x="{tx}" y="60" font-size="15" letter-spacing="2" fill="#2dd4bf" '
        f'font-family="{MONO}">@{esc(user.get("login", USERNAME))}</text>'
    )
    inner.append(
        f'<text x="{tx}" y="100" font-size="34" font-weight="800" fill="#ffffff" '
        f'font-family="{FONT}">{esc(user.get("name") or user.get("login"))}</text>'
    )
    tagline = user.get("bio") or "Building with Python. Cybersecurity and AI security research."
    tagline = tagline.replace("—", ",").replace("–", ",")  # strip em / en dashes
    inner.append(
        f'<text x="{tx}" y="130" font-size="16" fill="#94a3b8" font-family="{FONT}">{esc(tagline)}</text>'
    )
    return svg_doc(W, H, "".join(inner))


def build_lang_pill_svg(lang):
    label = lang
    w = max(90, int(22 + 9.2 * len(label)))
    h = 36
    color = lang_color(lang)
    inner = [
        f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="{(h - 2) // 2}" '
        f'fill="#0a1f1c" stroke="{color}" stroke-opacity="0.75" stroke-width="1.4"/>',
        f'<circle cx="18" cy="{h / 2}" r="4.5" fill="{color}"/>',
        f'<text x="30" y="{h / 2 + 5}" font-size="13" fill="#d1fae5" font-family="{FONT}">{esc(label)}</text>',
    ]
    return svg_doc(w, h, "".join(inner), defs="")


def build_population_svg(stars, contrib, repos, followers):
    W, H = 820, 150
    inner = [panel(W, H)]
    inner.append(
        f'<text x="28" y="36" font-size="18" font-weight="700" fill="#f8fafc" '
        f'font-family="{FONT}">Profile Signal</text>'
    )
    inner.append(
        f'<text x="28" y="56" font-size="12" fill="#64748b" font-family="{FONT}">'
        f'Live GitHub stats, refreshed daily</text>'
    )
    tiles = [
        ("Stars", stars, "#2dd4bf"),
        ("Contributions", contrib, "#a855f7"),
        ("Repos", repos, "#3b82f6"),
        ("Followers", followers, "#22d3ee"),
    ]
    tile_w = (W - 56) / 4
    for i, (label, val, color) in enumerate(tiles):
        x = 28 + i * tile_w
        inner.append(f'<text x="{x}" y="92" font-size="13" fill="#94a3b8" font-family="{FONT}">{label}</text>')
        inner.append(
            f'<text x="{x}" y="120" font-size="26" font-weight="800" fill="{color}" '
            f'font-family="{FONT}">{val}</text>'
        )
        bar_w = tile_w - 20
        frac = min(val / 60.0, 1.0) if val else 0.02
        inner.append(f'<rect x="{x}" y="130" width="{bar_w}" height="4" rx="2" fill="#1e293b"/>')
        inner.append(f'<rect x="{x}" y="130" width="{bar_w * frac:.1f}" height="4" rx="2" fill="{color}"/>')
    return svg_doc(W, H, "".join(inner))


def build_card_svg(r):
    W, H = 420, 170
    color = lang_color(r["language"])
    inner = [panel(W, H, rx=14)]
    inner.append(f'<circle cx="22" cy="28" r="5" fill="{color}"/>')
    name = r["name"]
    if len(name) > 24:
        name = name[:23] + "…"
    inner.append(
        f'<text x="36" y="33" font-size="15" font-weight="700" fill="#f8fafc" font-family="{FONT}">{esc(name)}</text>'
    )
    desc = r.get("description") or "No description provided."
    if len(desc) > 40:
        desc = desc[:39] + "…"
    inner.append(f'<text x="22" y="60" font-size="12" fill="#94a3b8" font-family="{FONT}">{esc(desc)}</text>')
    pill_w = 20 + 8 * len(r["language"])
    inner.append(
        f'<rect x="22" y="{H - 54}" width="{pill_w}" height="22" rx="11" fill="none" '
        f'stroke="{color}" stroke-opacity="0.6"/>'
    )
    inner.append(
        f'<text x="{22 + pill_w / 2}" y="{H - 38}" font-size="11" fill="{color}" text-anchor="middle" '
        f'font-family="{FONT}">{esc(r["language"])}</text>'
    )
    inner.append(
        f'<text x="22" y="{H - 16}" font-size="11" fill="#64748b" font-family="{FONT}">'
        f'★ {r["stars"]}  updated {esc(r["updated"])}</text>'
    )
    rcx, rcy, rr = W - 52, 54, 26
    circ = 2 * 3.14159 * rr
    frac = r["lang_pct"] / 100.0
    inner.append(f'<circle cx="{rcx}" cy="{rcy}" r="{rr}" fill="none" stroke="#1e293b" stroke-width="6"/>')
    inner.append(
        f'<circle cx="{rcx}" cy="{rcy}" r="{rr}" fill="none" stroke="{color}" stroke-width="6" '
        f'stroke-dasharray="{circ * frac:.1f} {circ:.1f}" stroke-linecap="round" '
        f'transform="rotate(-90 {rcx} {rcy})"/>'
    )
    inner.append(
        f'<text x="{rcx}" y="{rcy + 5}" font-size="13" font-weight="700" fill="#f8fafc" text-anchor="middle" '
        f'font-family="{FONT}">{r["lang_pct"]}%</text>'
    )
    return svg_doc(W, H, "".join(inner))


# ---------- README ----------

def build_readme(user, languages, cards):
    login = user.get("login", USERNAME)
    name = user.get("name") or login
    lines = []
    lines.append("<!--")
    lines.append("  TosanAsor/TosanAsor profile README.")
    lines.append("  Auto-generated by scripts/generate_landing.py (daily workflow).")
    lines.append("  Each piece is a separate linked image so the pills and cards are")
    lines.append("  real links; GitHub renders an embedded SVG as a flat, unclickable")
    lines.append("  image, so clickable regions cannot live inside one SVG.")
    lines.append("-->")
    lines.append("")
    lines.append('<div align="center">')
    lines.append("")
    lines.append(f'<img src="./assets/header.svg" width="820" alt="{esc(name)}">')
    lines.append("")
    pills = []
    for lang in languages:
        slug = slugify(lang)
        url = f"https://github.com/{login}?tab=repositories&language={urllib.parse.quote(lang.lower())}"
        pills.append(f'<a href="{url}"><img src="./assets/lang-{slug}.svg" alt="{esc(lang)} repositories"></a>')
    lines.append("&nbsp;".join(pills))
    lines.append("")
    lines.append("</div>")
    lines.append("")
    lines.append("## The city I built this year")
    lines.append("")
    lines.append('<div align="center">')
    lines.append(f'<img src="./{CITY_SVG}" width="820" alt="Contribution city">')
    lines.append("</div>")
    lines.append("")
    lines.append("## Population")
    lines.append("")
    lines.append('<div align="center">')
    lines.append('<img src="./assets/population.svg" width="820" alt="GitHub statistics">')
    lines.append("</div>")
    lines.append("")
    lines.append("## Landmarks")
    lines.append("")
    lines.append('<div align="center">')
    lines.append("<table>")
    for row_start in range(0, len(cards), 2):
        lines.append("<tr>")
        for c in cards[row_start:row_start + 2]:
            repo_url = f"https://github.com/{login}/{c['name']}"
            lines.append(
                f'<td><a href="{repo_url}">'
                f'<img src="./assets/card-{slugify(c["name"])}.svg" width="400" alt="{esc(c["name"])}">'
                f"</a></td>"
            )
        lines.append("</tr>")
    lines.append("</table>")
    lines.append("</div>")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append('<div align="center">')
    lines.append(
        f'<sub>{esc(name)} &middot; self-hosted profile, built with the GitHub REST API</sub>'
    )
    lines.append("</div>")
    lines.append("")
    return "\n".join(lines)


def main():
    user = fetch_user()
    user["avatar_data_uri"] = fetch_avatar_data_uri(user.get("avatar_url", ""))

    all_repos = fetch_all_public_repos()
    stars_total = sum(r.get("stargazers_count", 0) for r in all_repos if not r.get("fork"))
    public_repo_count = user.get("public_repos", len(all_repos))
    followers = user.get("followers", 0)

    cards = []
    languages = []
    seen_lang = set()
    for nm in FEATURED_REPOS:
        nm = nm.strip()
        if not nm:
            continue
        try:
            r = fetch_repo(nm)
            langs = fetch_languages(nm)
        except Exception as e:
            print(f"skip {nm}: {e}", file=sys.stderr)
            continue
        total_bytes = sum(langs.values()) or 1
        top_lang = max(langs, key=langs.get) if langs else (r.get("language") or "Code")
        pct = round(100 * langs.get(top_lang, 0) / total_bytes)
        cards.append(
            {
                "name": r["name"],
                "description": r.get("description"),
                "language": top_lang,
                "lang_pct": pct,
                "stars": r.get("stargazers_count", 0),
                "updated": relative_time(r["pushed_at"]),
            }
        )
        for lang in sorted(langs, key=langs.get, reverse=True):
            if lang not in seen_lang:
                seen_lang.add(lang)
                languages.append(lang)
    languages = languages[:4]

    contrib = fetch_total_contributions()
    if contrib is None:
        contrib = 0

    os.makedirs("assets", exist_ok=True)
    with open("assets/header.svg", "w", encoding="utf-8") as f:
        f.write(build_header_svg(user))
    for lang in languages:
        with open(f"assets/lang-{slugify(lang)}.svg", "w", encoding="utf-8") as f:
            f.write(build_lang_pill_svg(lang))
    with open("assets/population.svg", "w", encoding="utf-8") as f:
        f.write(build_population_svg(stars_total, contrib, public_repo_count, followers))
    for c in cards:
        with open(f"assets/card-{slugify(c['name'])}.svg", "w", encoding="utf-8") as f:
            f.write(build_card_svg(c))

    with open("README.md", "w", encoding="utf-8") as f:
        f.write(build_readme(user, languages, cards))

    print(
        f"generated: header, {len(languages)} pills, population, {len(cards)} cards, README "
        f"(contrib={contrib}, repos={public_repo_count}, followers={followers})"
    )


if __name__ == "__main__":
    main()
