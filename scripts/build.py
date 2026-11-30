#!/usr/bin/env python3
"""Regenerates animated GitHub profile SVGs and README from live GitHub data + profile.json."""

import html
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = json.load(open(os.path.join(ROOT, "profile.json"), encoding="utf-8"))
USER = os.environ.get("GH_USER") or CFG["username"]
ACCOUNTS = list(dict.fromkeys([USER, *CFG.get("accounts", [])]))
TOKEN = os.environ.get("GITHUB_TOKEN", "")
ASSETS = os.path.join(ROOT, "assets")
CACHE = os.path.join(ROOT, "data", "cache.json")
os.makedirs(ASSETS, exist_ok=True)
os.makedirs(os.path.dirname(CACHE), exist_ok=True)

# ---------- palette (terminal / blueprint) ----------
BG = "#0A0E13"
PANEL = "#10161E"
LINE = "#1E2935"
TXT = "#E6EDF3"
DIM = "#7D8B99"
GRN = "#3DFFA2"
CYA = "#38BDF8"
AMB = "#FFB547"
MAG = "#FF5C9E"
VIO = "#9B7BFF"

MONO = "ui-monospace,'SF Mono',SFMono-Regular,Menlo,Consolas,'DejaVu Sans Mono',monospace"
SANS = "'Segoe UI',-apple-system,'Helvetica Neue',Arial,sans-serif"
LANGCOL = {
    "Python": "#3572A5",
    "JavaScript": "#F1E05A",
    "TypeScript": "#3178C6",
    "HTML": "#E34C26",
    "CSS": "#8E5BD9",
    "SQL": "#E38C00",
    "Java": "#B07219",
    "C++": "#F34B7D",
    "C": "#8A8A8A",
    "Jupyter Notebook": "#DA5B0B",
    "Shell": "#89E051",
    "Go": "#00ADD8",
    "Rust": "#DEA584",
}

esc = lambda s: html.escape(str(s), quote=True)


# ---------- GitHub fetchers ----------
def _request_text(url, accept="application/vnd.github+json"):
    headers = {"Accept": accept, "User-Agent": "profile-builder"}
    if TOKEN and "api.github.com" in url:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read().decode("utf-8", errors="replace")


def gh(path):
    return json.loads(_request_text("https://api.github.com" + path))


def fetch_contributions(account):
    """Parse daily contribution levels (YYYY-MM-DD -> 0..4) from GitHub's public calendar."""
    try:
        body = _request_text(f"https://github.com/users/{account}/contributions", accept="text/html")
        pairs = re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d)"', body)
        return {d: int(lvl) for d, lvl in pairs}
    except Exception:
        return {}


def load_data():
    try:
        users = {}
        repos_map = {}
        langs = {}
        commits = []
        contrib = {}

        all_ok = True
        for acc in ACCOUNTS:
            for d, lvl in fetch_contributions(acc).items():
                contrib[d] = max(contrib.get(d, 0), lvl)

            try:
                u = gh(f"/users/{acc}")
                users[acc] = {k: u.get(k) for k in ("public_repos", "followers", "following", "created_at")}
                acc_repos = gh(f"/users/{acc}/repos?per_page=100&sort=pushed")
            except Exception as e:
                print(f"API warning for {acc}: {e}", file=sys.stderr)
                all_ok = False
                acc_repos = []

            for r in acc_repos:
                if r.get("fork") or r["name"].lower() == acc.lower():
                    continue
                full = f"{acc}/{r['name']}".lower()
                repos_map[full] = {
                    "owner": acc,
                    **{k: r.get(k) for k in ("name", "description", "language", "stargazers_count", "forks_count", "pushed_at", "html_url", "topics")},
                }

        if not all_ok and os.path.exists(CACHE):
            raise RuntimeError("partial API failure; falling back to cache")

        repos = sorted(repos_map.values(), key=lambda r: r.get("pushed_at") or "", reverse=True)

        for r in repos[:30]:
            try:
                for k, v in gh(f"/repos/{r['owner']}/{r['name']}/languages").items():
                    langs[k] = langs.get(k, 0) + v
            except Exception:
                pass

        # Pull real commits directly from active repos (PushEvent payloads often omit commits now)
        seen_shas = set()
        for r in repos[:8]:
            try:
                rc = gh(f"/repos/{r['owner']}/{r['name']}/commits?per_page=4")
                for c in rc:
                    sha = c["sha"][:7]
                    msg = (c.get("commit", {}).get("message") or "").splitlines()[0].strip()
                    at = c.get("commit", {}).get("author", {}).get("date")
                    if not msg or "[skip ci]" in msg or sha in seen_shas:
                        continue
                    seen_shas.add(sha)
                    commits.append({"sha": sha, "repo": r["name"], "owner": r["owner"], "msg": msg, "at": at})
            except Exception:
                pass

        commits.sort(key=lambda c: c.get("at") or "", reverse=True)

        total_followers = sum((u.get("followers") or 0) for u in users.values())
        data = {
            "user": {
                "public_repos": len(repos),
                "followers": total_followers,
                "accounts": users,
            },
            "repos": repos,
            "langs": langs,
            "commits": commits[:6],
            "contrib": dict(sorted(contrib.items())),
            "fetched": datetime.now(timezone.utc).isoformat(),
        }
        with open(CACHE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        print(f"live data ok ({len(repos)} repos, {len(commits)} commits, {len(contrib)} contrib days)")
        return data
    except Exception as e:
        print("API failed:", e, file=sys.stderr)
        if os.path.exists(CACHE):
            print("using cache")
            return json.load(open(CACHE, encoding="utf-8"))
        print("using fallback")
        return {"user": {}, "repos": [], "langs": {}, "commits": [], "contrib": {}, "fetched": None}


D = load_data()


# ---------- formatting helpers ----------
def ago(iso):
    if not iso:
        return "—"
    s = (datetime.now(timezone.utc) - datetime.fromisoformat(iso.replace("Z", "+00:00"))).total_seconds()
    for n, u in ((86400 * 365, "y"), (86400 * 30, "mo"), (86400, "d"), (3600, "h"), (60, "m")):
        if s >= n:
            return f"{int(s // n)}{u} ago"
    return "just now"


def fmt_bytes(b):
    if b >= 1_000_000:
        return f"{b / 1_000_000:.1f} MB"
    if b >= 1_000:
        return f"{b / 1_000:.1f} KB"
    return f"{b} B"


def wrap(t, n):
    out, line = [], ""
    for w in t.split():
        if len(line) + len(w) + 1 > n and line:
            out.append(line)
            line = w
        else:
            line = (line + " " + w).strip()
    return out + ([line] if line else [])


# ---------- shared svg shell ----------
STYLE = f"""
text{{font-family:{MONO}}} .sans{{font-family:{SANS}}}
@keyframes blink{{0%,49%{{opacity:1}}50%,100%{{opacity:0}}}}
.cur{{animation:blink 1s steps(1) infinite}}
@keyframes pulse{{0%,100%{{opacity:.28;transform:scale(1)}}50%{{opacity:.9;transform:scale(1.25)}}}}
.pulse{{animation:pulse 2.2s ease-in-out infinite;transform-box:fill-box;transform-origin:center}}
@keyframes ping{{0%{{opacity:.7;transform:scale(.85)}}100%{{opacity:0;transform:scale(1.65)}}}}
.ping{{animation:ping 2.4s cubic-bezier(0,0,.2,1) infinite;transform-box:fill-box;transform-origin:center}}
@keyframes flow{{to{{stroke-dashoffset:-24}}}}
.flow{{animation:flow 1.2s linear infinite}}
"""


def shell(w, h, body, title=None, defs="", glow_x="82%", glow_y="18%", glow_c=GRN):
    chrome = ""
    if title:
        chrome = (
            f'<rect width="{w}" height="44" fill="#0D131A"/>'
            f'<rect y="43" width="{w}" height="1" fill="{LINE}"/>'
            f'<circle cx="24" cy="22" r="6" fill="#FF5F57"/>'
            f'<circle cx="44" cy="22" r="6" fill="#FEBC2E"/>'
            f'<circle cx="64" cy="22" r="6" fill="#28C840"/>'
            f'<text x="{w / 2}" y="27" text-anchor="middle" font-size="13" fill="{DIM}">{esc(title)}</text>'
        )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="100%">'
        f'<defs><style>{STYLE}</style>'
        f'<clipPath id="r"><rect width="{w}" height="{h}" rx="16"/></clipPath>'
        f'<pattern id="g" width="24" height="24" patternUnits="userSpaceOnUse">'
        f'<path d="M24 0H0V24" fill="none" stroke="{LINE}" stroke-width=".6" opacity=".5"/></pattern>'
        f'<radialGradient id="amb" cx="{glow_x}" cy="{glow_y}" r="55%">'
        f'<stop offset="0" stop-color="{glow_c}" stop-opacity=".11"/>'
        f'<stop offset="1" stop-color="{BG}" stop-opacity="0"/></radialGradient>'
        f'<linearGradient id="hg" x1="0" x2="1"><stop offset="0" stop-color="{GRN}"/><stop offset="1" stop-color="{CYA}"/></linearGradient>'
        f'{defs}</defs>'
        f'<g clip-path="url(#r)">'
        f'<rect width="{w}" height="{h}" fill="{BG}"/>'
        f'<rect width="{w}" height="{h}" fill="url(#g)"/>'
        f'<rect width="{w}" height="{h}" fill="url(#amb)"/>'
        f'{chrome}{body}</g>'
        f'<rect x=".75" y=".75" width="{w - 1.5}" height="{h - 1.5}" rx="16" fill="none" stroke="{LINE}" stroke-width="1.5"/>'
        f'</svg>'
    )


def fade(delay, dur=0.45):
    return f'<animate attributeName="opacity" from="0" to="1" begin="{delay}s" dur="{dur}s" fill="freeze"/>'


def tline(x, y, parts, delay, size=15.5):
    t = "".join(f'<tspan fill="{c}">{esc(s)}</tspan>' for s, c in parts)
    return f'<text x="{x}" y="{y}" font-size="{size}" opacity="0" xml:space="preserve">{t}{fade(delay)}</text>'


def label(x, y, t, c=DIM):
    return f'<text x="{x}" y="{y}" font-size="12" letter-spacing="2" font-weight="700" fill="{c}">{esc(t)}</text>'


OUT = {}

# ---------- 1. HERO ----------
h1, h2 = CFG["headline"]
b = (
    f'<rect x="44" y="68" width="232" height="24" rx="12" fill="{PANEL}" stroke="{LINE}"/>'
    f'<circle cx="58" cy="80" r="4" fill="{GRN}" class="pulse"/>'
    f'<text x="70" y="84" font-size="10.5" letter-spacing="1.4" fill="{DIM}">ONLINE · {esc(CFG["location"].upper())}</text>'
)
b += f'<text class="sans" x="44" y="156" font-size="66" font-weight="800" fill="{TXT}" letter-spacing="-2">{esc(h1)}</text>'
b += f'<text class="sans" x="44" y="226" font-size="66" font-weight="800" fill="url(#hg)" letter-spacing="-2">{esc(h2)}</text>'
b += tline(44, 282, [("$ ", GRN), ("whoami", TXT)], 0.3)
b += tline(44, 306, [("  " + CFG["name"], CYA), (" · B.Tech CS", DIM)], 0.75)
b += tline(44, 342, [("$ ", GRN), ("cat focus.txt", TXT)], 1.2)
b += tline(44, 366, [("  " + CFG["focus"], AMB)], 1.65)
b += (
    f'<text x="44" y="404" font-size="15.5" opacity="0" xml:space="preserve">'
    f'<tspan fill="{GRN}">$ </tspan><tspan fill="{TXT}">./think --mode layers </tspan>'
    f'<tspan class="cur" fill="{GRN}">█</tspan>{fade(2.1)}</text>'
)
x = 44
for t, c in (("AI", GRN), ("NETWORKING", CYA), ("SCALABLE SYSTEMS", VIO)):
    w = len(t) * 8.4 + 26
    b += (
        f'<rect x="{x}" y="446" width="{w}" height="28" rx="14" fill="{PANEL}" stroke="{c}" stroke-width="1.4"/>'
        f'<text x="{x + w / 2}" y="464" text-anchor="middle" font-size="11" font-weight="700" letter-spacing="1.4" fill="{c}">{t}</text>'
    )
    x += w + 10

layers = [
    ("L7", "APPLICATION", "ML · APIs", GRN),
    ("L6", "PRESENTATION", "JSON · TLS", GRN),
    ("L5", "SESSION", "Auth · State", CYA),
    ("L4", "TRANSPORT", "TCP · UDP", CYA),
    ("L3", "NETWORK", "IP · Routing", VIO),
    ("L2", "DATA LINK", "Switching", VIO),
    ("L1", "PHYSICAL", "Fiber · PHY", MAG),
]
LX, LY = 482, 86
b += f'<line x1="{LX - 18}" y1="{LY + 20}" x2="{LX - 18}" y2="{LY + 6 * 54 + 20}" stroke="{LINE}" stroke-width="2"/>'
b += f'<line class="flow" x1="{LX - 18}" y1="{LY + 20}" x2="{LX - 18}" y2="{LY + 6 * 54 + 20}" stroke="{CYA}" stroke-width="1.5" stroke-dasharray="5 12" opacity=".7"/>'
for i, (n, name, tech, c) in enumerate(layers):
    y = LY + i * 54
    s = i / 8
    dx = i * 3
    b += (
        f'<g transform="translate({dx} 0)">'
        f'<rect x="{LX + 4}" y="{y + 4}" width="252" height="40" rx="9" fill="#000" opacity=".48"/>'
        f'<rect x="{LX}" y="{y}" width="252" height="40" rx="9" fill="{PANEL}" stroke="{c}" stroke-width="1.4"/>'
        f'<rect x="{LX}" y="{y}" width="252" height="40" rx="9" fill="{c}" opacity="0">'
        f'<animate attributeName="opacity" values="0;0;.32;0;0" keyTimes="0;{s:.3f};{s + 0.06:.3f};{s + 0.16:.3f};1" dur="7s" repeatCount="indefinite"/></rect>'
        f'<circle cx="{LX + 16}" cy="{y + 20}" r="3.5" fill="{c}" opacity=".85"/>'
        f'<text x="{LX + 28}" y="{y + 24}" font-size="12" font-weight="700" fill="{c}">{n}</text>'
        f'<text x="{LX + 54}" y="{y + 24}" font-size="11" letter-spacing="1" fill="{TXT}">{name}</text>'
        f'<text x="{LX + 240}" y="{y + 24}" text-anchor="end" font-size="10" fill="{DIM}">{esc(tech)}</text>'
        f'</g>'
    )
b += (
    f'<circle r="9" fill="{AMB}" opacity=".22" cx="{LX - 18}" cy="{LY + 20}">'
    f'<animate attributeName="cy" values="{LY + 20};{LY + 20 + 6 * 54}" dur="7s" repeatCount="indefinite"/></circle>'
    f'<circle r="5.5" fill="{AMB}" cx="{LX - 18}" cy="{LY + 20}">'
    f'<animate attributeName="cy" values="{LY + 20};{LY + 20 + 6 * 54}" dur="7s" repeatCount="indefinite"/>'
    f'<animate attributeName="opacity" values="1;1;0" keyTimes="0;.9;1" dur="7s" repeatCount="indefinite"/></circle>'
    f'<text x="{LX - 18}" y="{LY - 10}" text-anchor="middle" font-size="9.5" letter-spacing="1" fill="{AMB}">PKT</text>'
)
OUT["hero"] = shell(800, 512, b, f"{USER}@indore: ~/layers", glow_x="80%", glow_y="25%", glow_c=CYA)

# ---------- 2. ABOUT ----------
U = D["user"]
repos = D["repos"]
stars = sum(r.get("stargazers_count") or 0 for r in repos)
cfgp = CFG["projects"]
shipped = len(cfgp)
contrib_map = D.get("contrib", {})
active_days = sum(1 for v in contrib_map.values() if v > 0)


def kv(i, k, v, c, comma=True, delay=0):
    y = 112 + i * 29
    return (
        f'<text x="38" y="{y}" font-size="12" fill="{DIM}" text-anchor="end" opacity="0">{i + 1:>2}{fade(delay)}</text>'
        f'<text x="54" y="{y}" font-size="13.5" opacity="0" xml:space="preserve">'
        f'<tspan fill="{CYA}">  "{k}"</tspan><tspan fill="{DIM}">: </tspan>'
        f'<tspan fill="{c}">{esc(v)}</tspan><tspan fill="{DIM}">{"," if comma else ""}</tspan>{fade(delay)}</text>'
    )


b = (
    f'<rect y="44" width="800" height="34" fill="#0D131A"/>'
    f'<rect x="0" y="44" width="170" height="34" fill="{BG}"/>'
    f'<rect x="0" y="76" width="170" height="2" fill="{GRN}"/>'
    f'<text x="18" y="66" font-size="13" fill="{TXT}">about.json</text>'
    f'<text x="148" y="66" font-size="11" fill="{GRN}">●</text>'
    f'<text x="192" y="66" font-size="12" fill="{DIM}">telemetry.live</text>'
)
edu_short = f'{CFG["education"]["degree"]} @ {CFG["education"]["school"]}'
rows = [
    ("{", None, None),
    ("name", f'"{CFG["name"]}"', AMB),
    ("focus", '["AI", "Networking", "Scalable systems"]', GRN),
    ("studying", f'"{CFG["studying"]["name"]} · {CFG["studying"]["note"].split("·")[-1].strip()}"', AMB),
    ("shipped", f"{shipped}", MAG),
    ("based_in", f'"{CFG["location"]}"', AMB),
    ("education", f'"{edu_short}"', AMB),
    ("}", None, None),
]
for i, (k, v, c) in enumerate(rows):
    if v is None:
        b += (
            f'<text x="38" y="{112 + i * 29}" font-size="12" fill="{DIM}" text-anchor="end">{i + 1:>2}</text>'
            f'<text x="54" y="{112 + i * 29}" font-size="13.5" fill="{DIM}">{k}</text>'
        )
    else:
        b += kv(i, k, v, c, comma=(i < 6), delay=0.25 + i * 0.2)

b += f'<text x="54" y="366" font-size="12.5" fill="{DIM}">// {esc(CFG["bio"])}</text>'

cards = [
    ("REPOS", str(U.get("public_repos") or len(repos) or shipped), GRN),
    ("STARS", str(stars), AMB),
    ("FOLLOWERS", str(U.get("followers") or 0), CYA),
    ("ACTIVE DAYS", str(active_days), VIO),
]
for i, (l, v, c) in enumerate(cards):
    x, y = 588, 98 + i * 68
    b += (
        f'<rect x="{x}" y="{y}" width="182" height="58" rx="10" fill="{PANEL}" stroke="{LINE}"/>'
        f'<rect x="{x}" y="{y}" width="4" height="58" rx="2" fill="{c}"/>'
        f'<text x="{x + 20}" y="{y + 22}" font-size="10" letter-spacing="1.8" fill="{DIM}">{l}</text>'
        f'<text class="sans" x="{x + 20}" y="{y + 49}" font-size="26" font-weight="800" fill="{c}">{v}</text>'
        f'<circle cx="{x + 164}" cy="{y + 16}" r="3.8" fill="{c}" class="pulse"/>'
    )
b += f'<text x="588" y="384" font-size="10" fill="{DIM}">● synced across {len(ACCOUNTS)} GitHub accounts</text>'
OUT["about"] = shell(800, 412, b, "~/profile — about.json", glow_x="88%", glow_y="50%", glow_c=GRN)

# ---------- 3. PULSE (CONTRIBUTION HEATMAP) ----------
if contrib_map:
    dates = sorted(contrib_map.keys())
    # Align grid to the last 32 weeks (224 days) ending at the latest date
    last_dt = datetime.strptime(dates[-1], "%Y-%m-%d").date()
    # Sunday=0 .. Saturday=6 (GitHub weekday: Sunday first -> (weekday()+1)%7)
    end_dow = (last_dt.weekday() + 1) % 7
    total_cells = 31 * 7 + (end_dow + 1)
    from datetime import timedelta

    start_dt = last_dt - timedelta(days=total_cells - 1)

    # Compute streaks across the full year
    cur_streak = 0
    for d in reversed(dates):
        if contrib_map[d] > 0:
            cur_streak += 1
        elif d == dates[-1]:
            continue  # today might not have a commit yet
        else:
            break
    best_streak = 0
    run = 0
    for d in dates:
        if contrib_map[d] > 0:
            run += 1
            best_streak = max(best_streak, run)
        else:
            run = 0

    b = label(40, 82, "$ git pulse --last-32w", GRN)
    b += f'<text class="sans" x="40" y="128" font-size="38" font-weight="800" fill="{TXT}" letter-spacing="-1">Shipping <tspan fill="url(#hg)">cadence.</tspan></text>'

    pills = [(f"ACTIVE {active_days}D", GRN), (f"STREAK {cur_streak}D", AMB), (f"BEST {best_streak}D", CYA)]
    px = 760
    for txt, col in reversed(pills):
        pw = len(txt) * 7.2 + 22
        px -= pw
        b += (
            f'<rect x="{px:.0f}" y="102" width="{pw:.0f}" height="24" rx="12" fill="{PANEL}" stroke="{col}" stroke-width="1.2"/>'
            f'<text x="{px + pw / 2:.0f}" y="118" text-anchor="middle" font-size="10.5" font-weight="700" fill="{col}">{txt}</text>'
        )
        px -= 8

    CELL, GAP = 16, 5
    STEP = CELL + GAP
    GX, GY = 64, 158
    LVL_COL = ["#121922", "#114734", "#1C7C54", "#28B874", GRN]
    MONTHS = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    last_m = None
    for idx in range(total_cells):
        cur_d = start_dt + timedelta(days=idx)
        col_i = idx // 7
        row_i = idx % 7
        cx = GX + col_i * STEP
        cy = GY + row_i * STEP
        if row_i == 0 and cur_d.month != last_m and col_i < 31:
            last_m = cur_d.month
            b += f'<text x="{cx}" y="{GY - 10}" font-size="10" fill="{DIM}">{MONTHS[cur_d.month]}</text>'
        lvl = contrib_map.get(cur_d.isoformat(), 0)
        fill = LVL_COL[min(4, max(0, lvl))]
        stroke = LINE if lvl == 0 else fill
        op = ".55" if lvl == 0 else ".95"
        anim = ""
        if lvl >= 3:
            anim = f'<animate attributeName="opacity" values=".65;1;.65" dur="{2.2 + (idx % 5) * 0.35:.2f}s" repeatCount="indefinite"/>'
        b += f'<rect x="{cx}" y="{cy}" width="{CELL}" height="{CELL}" rx="4" fill="{fill}" stroke="{stroke}" stroke-width=".8" opacity="{op}">{anim}</rect>'

    for r_lbl, r_idx in (("M", 1), ("W", 3), ("F", 5)):
        b += f'<text x="44" y="{GY + r_idx * STEP + 12}" font-size="10" fill="{DIM}">{r_lbl}</text>'

    # Legend
    lx = 610
    b += f'<text x="{lx - 8}" y="{GY + 7 * STEP + 16}" text-anchor="end" font-size="10" fill="{DIM}">Less</text>'
    for k, lc in enumerate(LVL_COL):
        b += f'<rect x="{lx + k * 18}" y="{GY + 7 * STEP + 5}" width="13" height="13" rx="3" fill="{lc}" stroke="{LINE if k == 0 else lc}" stroke-width=".8"/>'
    b += f'<text x="{lx + 5 * 18 + 6}" y="{GY + 7 * STEP + 16}" font-size="10" fill="{DIM}">More</text>'
    b += f'<text x="64" y="{GY + 7 * STEP + 16}" font-size="10.5" fill="{DIM}">combined activity across {" + ".join(ACCOUNTS)}</text>'
    OUT["pulse"] = shell(800, 340, b, "~/telemetry — contributions", glow_x="25%", glow_y="75%", glow_c=GRN)

# ---------- 4. LANGUAGES ----------
L = D["langs"] or CFG["fallback_languages"]
is_bytes = bool(D["langs"])
tot = sum(L.values()) or 1
top = sorted(L.items(), key=lambda kv: -kv[1])[:6]
b = label(40, 84, "$ git stats --languages", GRN)
b += f'<text class="sans" x="40" y="134" font-size="38" font-weight="800" fill="{TXT}" letter-spacing="-1">Daily <tspan fill="url(#hg)">drivers.</tspan></text>'
x = 40
W = 720
for i, (k, v) in enumerate(top):
    w = max(6, W * v / tot)
    c = LANGCOL.get(k, [GRN, CYA, VIO, AMB, MAG][i % 5])
    b += (
        f'<rect x="{x:.1f}" y="158" width="{max(3, w - 3):.1f}" height="14" rx="4" fill="{c}" opacity="0">'
        f'<animate attributeName="opacity" from="0" to="1" begin="{i * 0.12:.2f}s" dur=".4s" fill="freeze"/></rect>'
    )
    x += w

for i, (k, v) in enumerate(top):
    c = LANGCOL.get(k, [GRN, CYA, VIO, AMB, MAG][i % 5])
    y = 212 + i * 42
    pct = 100 * v / tot
    bw = max(14, 370 * pct / 100)
    b += f'<circle cx="48" cy="{y - 5}" r="6" fill="{c}"/><text x="66" y="{y}" font-size="15.5" font-weight="700" fill="{TXT}">{esc(k)}</text>'
    b += f'<rect x="225" y="{y - 14}" width="370" height="14" rx="7" fill="{PANEL}" stroke="{LINE}"/>'
    b += (
        f'<rect x="225" y="{y - 14}" width="{bw:.0f}" height="14" rx="7" fill="{c}">'
        f'<animate attributeName="width" from="14" to="{bw:.0f}" dur="1.1s" begin="{i * 0.1:.2f}s" calcMode="spline" keyTimes="0;1" keySplines=".2 .8 .2 1"/></rect>'
    )
    if is_bytes:
        b += f'<text x="684" y="{y}" text-anchor="end" font-size="12.5" fill="{DIM}">{fmt_bytes(v)}</text>'
    b += f'<text x="760" y="{y}" text-anchor="end" font-size="15" font-weight="700" fill="{c}">{pct:.1f}%</text>'

repo_count = len(repos) or len(cfgp)
b += f'<text x="40" y="{212 + len(top) * 42 + 6}" font-size="11" fill="{DIM}">bytes of code across {repo_count} public repos · refreshed automatically</text>'
OUT["languages"] = shell(800, 212 + len(top) * 42 + 34, b, "~/stats — languages", glow_x="18%", glow_y="20%", glow_c=VIO)

# ---------- 5. PROJECTS ----------
byname_full = {f"{r['owner']}/{r['name']}".lower(): r for r in repos}
byname = {r["name"].lower(): r for r in repos}
proj_files = []
for i, p in enumerate(cfgp):
    owner = p.get("owner") or USER
    r = byname_full.get(f"{owner}/{p['repo']}".lower()) or byname.get(p["repo"].lower(), {})
    lang = r.get("language") or "—"
    lc = LANGCOL.get(lang, GRN)
    pushed = r.get("pushed_at")
    fresh = bool(pushed) and (datetime.now(timezone.utc) - datetime.fromisoformat(pushed.replace("Z", "+00:00"))).days < 30
    cc = GRN if fresh else AMB

    b = f'<rect x="0" y="44" width="154" height="196" fill="{PANEL}"/><rect x="154" y="44" width="1" height="196" fill="{LINE}"/>'
    cx, cy = 77, 138
    pts = " ".join(f"{cx + 40 * math.cos(math.pi / 3 * k + math.pi / 6):.1f},{cy + 40 * math.sin(math.pi / 3 * k + math.pi / 6):.1f}" for k in range(6))
    b += (
        f'<circle cx="{cx}" cy="{cy}" r="50" fill="none" stroke="{lc}" stroke-width="1" stroke-dasharray="4 6" opacity=".45">'
        f'<animateTransform attributeName="transform" type="rotate" from="0 {cx} {cy}" to="360 {cx} {cy}" dur="18s" repeatCount="indefinite"/></circle>'
        f'<polygon points="{pts}" fill="none" stroke="{lc}" stroke-width="2.4"/>'
        f'<polygon points="{pts}" fill="{lc}" opacity=".14" class="pulse"/>'
        f'<text class="sans" x="{cx}" y="{cy + 11}" text-anchor="middle" font-size="28" font-weight="800" fill="{TXT}">{i + 1:02d}</text>'
        f'<text x="77" y="212" text-anchor="middle" font-size="10" letter-spacing="2" fill="{DIM}">NODE</text>'
    )
    b += f'<text x="178" y="82" font-size="12" letter-spacing="1" fill="{CYA}">{esc(p.get("stack", ""))}</text>'
    b += f'<text class="sans" x="178" y="128" font-size="38" font-weight="800" fill="{TXT}" letter-spacing="-1">{esc(p["title"])}</text>'
    for j, ln in enumerate(wrap(p.get("tagline") or r.get("description") or "", 48)[:2]):
        b += f'<text x="178" y="{154 + j * 20}" font-size="13.5" fill="{DIM}">{esc(ln)}</text>'

    chips = [
        (f"● {lang}", lc),
        (f"★ {r.get('stargazers_count', 0)}", AMB),
        (f"⑂ {r.get('forks_count', 0)}", VIO),
        (f"{'●' if fresh else '○'} pushed {ago(pushed)}", cc),
    ]
    x = 178
    for t, c in chips:
        w = len(t) * 7.3 + 18
        b += (
            f'<rect x="{x}" y="198" width="{w:.0f}" height="22" rx="11" fill="none" stroke="{c}" stroke-width="1.2" opacity=".88"/>'
            f'<text x="{x + w / 2:.0f}" y="213" text-anchor="middle" font-size="11" fill="{c}">{esc(t)}</text>'
        )
        x += w + 8
    b += f'<text x="760" y="82" text-anchor="end" font-size="12" fill="{GRN}">open repo →</text>'
    fn = f"project-{i + 1}"
    OUT[fn] = shell(800, 240, b, f"~/{owner}/{p['repo']}", glow_x="86%", glow_y="22%", glow_c=lc)
    proj_files.append((fn, {**p, "owner": owner}))

# ---------- 6. ACTIVITY (LIVE GIT GRAPH) ----------
if D["commits"]:
    cmts = D["commits"][:6]
    b = label(40, 82, "$ git log --graph --oneline --all", GRN)
    y_top, y_bot = 122, 122 + (len(cmts) - 1) * 34
    if len(cmts) > 1:
        b += f'<line x1="48" y1="{y_top}" x2="48" y2="{y_bot}" stroke="{LINE}" stroke-width="2"/>'
        b += f'<line class="flow" x1="48" y1="{y_top}" x2="48" y2="{y_bot}" stroke="{GRN}" stroke-width="1.5" stroke-dasharray="4 10" opacity=".6"/>'
    for i, c in enumerate(cmts):
        y = 122 + i * 34
        nc = GRN if i == 0 else CYA
        sha = c.get("sha") or format(abs(hash(c["msg"] + (c.get("at") or ""))) % 0xFFFFFFF, "07x")
        raw_msg = c["msg"]
        short_msg = raw_msg if len(raw_msg) <= 46 else raw_msg[:45].rstrip() + "…"
        b += f'<circle cx="48" cy="{y - 4}" r="4.5" fill="{PANEL}" stroke="{nc}" stroke-width="2"/>'
        b += (
            f'<text x="66" y="{y}" font-size="13.5" opacity="0" xml:space="preserve">'
            f'<tspan fill="{AMB}">{esc(sha)}</tspan>'
            f'<tspan fill="{TXT}"> {esc(short_msg)}</tspan>'
            f'<tspan fill="{DIM}">  ({esc(c["repo"])} · {ago(c.get("at"))})</tspan>{fade(0.2 + i * 0.2)}</text>'
        )
    OUT["activity"] = shell(800, 148 + len(cmts) * 34, b, "~/git — recent commits", glow_x="12%", glow_y="35%", glow_c=GRN)

# ---------- 7. ROADMAP (CURVED FIBER TOPOLOGY) ----------
R = CFG["roadmap"]
n = len(R)
xs = [115 + i * (570 / max(1, n - 1)) for i in range(n)]
ys = [232, 292, 232, 292][:n]
b = label(40, 82, "$ traceroute future.dev", GRN)
b += f'<text class="sans" x="40" y="132" font-size="38" font-weight="800" fill="{TXT}" letter-spacing="-1">Up <tspan fill="url(#hg)">next.</tspan></text>'

path_cmds = []
for i in range(n - 1):
    mx = (xs[i] + xs[i + 1]) / 2
    seg = f"M {xs[i]} {ys[i]} C {mx} {ys[i]}, {mx} {ys[i + 1]}, {xs[i + 1]} {ys[i + 1]}"
    path_cmds.append((seg, mx, (ys[i] + ys[i + 1]) / 2))
    b += (
        f'<path d="{seg}" fill="none" stroke="{LINE}" stroke-width="3"/>'
        f'<path class="flow" d="{seg}" fill="none" stroke="{CYA}" stroke-width="2" stroke-dasharray="6 18" opacity=".8"/>'
        f'<text x="{mx}" y="{(ys[i] + ys[i + 1]) / 2 - 14}" text-anchor="middle" font-size="10" fill="{DIM}">hop {i + 1}</text>'
    )

# Composite smooth packet animation along all hops
if n > 1:
    full_path = f"M {xs[0]} {ys[0]} " + " ".join(
        f"C {(xs[i] + xs[i + 1]) / 2} {ys[i]}, {(xs[i] + xs[i + 1]) / 2} {ys[i + 1]}, {xs[i + 1]} {ys[i + 1]}"
        for i in range(n - 1)
    )
    b += (
        f'<circle r="4.5" fill="{GRN}"><animateMotion dur="4.5s" repeatCount="indefinite" path="{full_path}"/></circle>'
    )

SC = {"done": GRN, "active": AMB, "next": DIM}
for i, s in enumerate(R):
    c = SC.get(s["status"], DIM)
    x, y = xs[i], ys[i]
    if s["status"] == "active":
        b += (
            f'<circle cx="{x}" cy="{y}" r="26" fill="none" stroke="{c}" stroke-width="1.5" class="ping"/>'
            f'<circle cx="{x}" cy="{y}" r="30" fill="{c}" opacity=".18" class="pulse"/>'
        )
    b += (
        f'<circle cx="{x}" cy="{y}" r="24" fill="{PANEL}" stroke="{c}" stroke-width="3"/>'
        f'<text class="sans" x="{x}" y="{y + 6}" text-anchor="middle" font-size="16" font-weight="800" fill="{c}">{"✓" if s["status"] == "done" else i + 1}</text>'
        f'<text x="{x}" y="{y + 52}" text-anchor="middle" font-size="15" font-weight="700" fill="{TXT}">{esc(s["name"])}</text>'
        f'<text x="{x}" y="{y + 70}" text-anchor="middle" font-size="11" fill="{DIM}">{esc(s["note"])}</text>'
        f'<text x="{x}" y="{y - 38}" text-anchor="middle" font-size="9.5" letter-spacing="2" fill="{c}">{s["status"].upper()}</text>'
    )
OUT["roadmap"] = shell(800, 396, b, "~/network — roadmap.topology", glow_x="50%", glow_y="60%", glow_c=AMB)

# ---------- 8. FOOTER ----------
now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
stamp = f"auto-updated {now}"
dot_x = 760 - len(stamp) * 7.3 - 14
b = f'<rect y="0" width="800" height="154" fill="{BG}"/>'
b += f'<text class="sans" x="40" y="62" font-size="34" font-weight="800" fill="{TXT}" letter-spacing="-1">Designed in <tspan fill="url(#hg)">Indore.</tspan></text>'
b += f'<text x="40" y="92" font-size="14" fill="{DIM}">Every layer matters.</text>'
b += f'<rect y="116" width="800" height="38" fill="{PANEL}"/><rect y="116" width="800" height="1" fill="{LINE}"/>'
b += f'<rect y="116" width="96" height="38" fill="{GRN}"/><text x="48" y="140" text-anchor="middle" font-size="12" font-weight="800" fill="#06110B" letter-spacing="2">NORMAL</text>'
b += f'<text x="114" y="140" font-size="12" fill="{TXT}">main</text><text x="158" y="140" font-size="12" fill="{DIM}">·  {esc(USER)}</text>'
b += f'<circle cx="{dot_x:.0f}" cy="135" r="4" fill="{GRN}" class="pulse"/><text x="760" y="140" text-anchor="end" font-size="12" fill="{DIM}">{stamp}</text>'
OUT["footer"] = shell(800, 154, b, glow_x="15%", glow_y="20%", glow_c=GRN)

# ---------- write files + README ----------
for old in os.listdir(ASSETS):
    if old.endswith(".svg"):
        os.remove(os.path.join(ASSETS, old))
for k, v in OUT.items():
    with open(os.path.join(ASSETS, f"{k}.svg"), "w", encoding="utf-8") as f:
        f.write(v)

v = str(int(time.time()))


def img(name, alt, href=None):
    t = f'<img src="./assets/{name}.svg?v={v}" alt="{esc(alt)}" width="100%"/>'
    return f'<p align="center">{f"<a href={chr(34)}{href}{chr(34)}>{t}</a>" if href else t}</p>'


site = CFG["website"]
md = [
    img("hero", f"{CFG['name']}: {' '.join(CFG['headline'])}"),
    f'<p align="center"><a href="{site}"><b>{site.replace("https://", "")} →</b></a> · <a href="https://github.com/Aagam124"><b>@Aagam124</b></a> · <a href="https://github.com/{USER}"><b>@{USER}</b></a></p>',
    img("about", "About"),
]
if "pulse" in OUT:
    md.append(img("pulse", "Contribution Pulse"))
md.append(img("languages", "Languages"))
for fn, p in proj_files:
    md.append(img(fn, p["title"], f"https://github.com/{p['owner']}/{p['repo']}"))
if "activity" in OUT:
    md.append(img("activity", "Recent commits"))
md += [img("roadmap", "Roadmap"), img("footer", "Designed in Indore")]

with open(os.path.join(ROOT, "README.md"), "w", encoding="utf-8") as f:
    f.write("\n".join(md) + "\n")

print("built:", ", ".join(OUT))
