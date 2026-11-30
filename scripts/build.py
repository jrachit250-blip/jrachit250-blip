#!/usr/bin/env python3
"""Regenerates a dual-theme (dark/light) Bento GitHub profile from live telemetry + codebase introspection."""

import html
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = json.load(open(os.path.join(ROOT, "profile.json"), encoding="utf-8"))
USER = os.environ.get("GH_USER") or CFG["username"]
ACCOUNTS = list(dict.fromkeys([USER, *CFG.get("accounts", [])]))
TOKEN = os.environ.get("GITHUB_TOKEN", "")
ASSETS = os.path.join(ROOT, "assets")
CACHE = os.path.join(ROOT, "data", "cache.json")
os.makedirs(os.path.join(ASSETS, "dark"), exist_ok=True)
os.makedirs(os.path.join(ASSETS, "light"), exist_ok=True)
os.makedirs(os.path.dirname(CACHE), exist_ok=True)

IST = timezone(timedelta(hours=5, minutes=30))
MONO = "ui-monospace,'SF Mono',SFMono-Regular,Menlo,Consolas,'DejaVu Sans Mono',monospace"
SANS = "'Segoe UI',-apple-system,'Helvetica Neue',Arial,sans-serif"

THEMES = {
    "dark": {
        "bg": "#0A0E13",
        "panel": "#10161E",
        "panel2": "#0D131A",
        "line": "#1E2935",
        "txt": "#E6EDF3",
        "dim": "#7D8B99",
        "grn": "#3DFFA2",
        "cya": "#38BDF8",
        "amb": "#FFB547",
        "mag": "#FF5C9E",
        "vio": "#9B7BFF",
        "inv": "#06110B",
        "lvl": ["#131B24", "#114734", "#1C7C54", "#28B874", "#3DFFA2"],
        "shadow_op": ".45",
    },
    "light": {
        "bg": "#F8FAFC",
        "panel": "#FFFFFF",
        "panel2": "#F1F5F9",
        "line": "#CBD5E1",
        "txt": "#0F172A",
        "dim": "#475569",
        "grn": "#059669",
        "cya": "#0284C7",
        "amb": "#D97706",
        "mag": "#DB2777",
        "vio": "#7C3AED",
        "inv": "#FFFFFF",
        "lvl": ["#E2E8F0", "#A7F3D0", "#34D399", "#10B981", "#059669"],
        "shadow_op": ".08",
    },
}

LANGCOL = {
    "Python": "#3572A5",
    "JavaScript": "#D9B611",
    "TypeScript": "#3178C6",
    "HTML": "#E34C26",
    "CSS": "#8E5BD9",
    "SQL": "#E38C00",
    "Java": "#B07219",
    "C++": "#F34B7D",
    "C": "#8A8A8A",
    "Shell": "#4EAA25",
    "PowerShell": "#0175C2",
    "Dockerfile": "#2496ED",
}

WMO_WEATHER = {
    0: "CLEAR", 1: "MAINLY CLEAR", 2: "PARTLY CLOUDY", 3: "OVERCAST",
    45: "FOG", 48: "FROST FOG", 51: "DRIZZLE", 61: "RAIN", 63: "RAIN",
    80: "SHOWERS", 95: "STORM",
}

esc = lambda s: html.escape(str(s), quote=True)


# ---------- network & introspection ----------
def _request_text(url, accept="application/vnd.github+json", timeout=20):
    headers = {"Accept": accept, "User-Agent": "profile-builder"}
    if TOKEN and "api.github.com" in url:
        headers["Authorization"] = f"Bearer {TOKEN}"
    t0 = time.perf_counter()
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read().decode("utf-8", errors="replace")
        return body, int((time.perf_counter() - t0) * 1000)


def gh(path):
    body, ms = _request_text("https://api.github.com" + path)
    return json.loads(body), ms


def raw_gh(owner, repo, path):
    for br in ("main", "master"):
        try:
            body, _ = _request_text(f"https://raw.githubusercontent.com/{owner}/{repo}/{br}/{path}", accept="text/plain", timeout=10)
            return body
        except Exception:
            continue
    return None


def fetch_contributions(account):
    try:
        body, _ = _request_text(f"https://github.com/users/{account}/contributions", accept="text/html", timeout=15)
        return {d: int(lvl) for d, lvl in re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d)"', body)}
    except Exception:
        return {}


def fetch_weather():
    try:
        body, _ = _request_text(
            "https://api.open-meteo.com/v1/forecast?latitude=22.7196&longitude=75.8577&current=temperature_2m,weather_code,is_day",
            accept="application/json",
            timeout=10,
        )
        cur = json.loads(body).get("current", {})
        temp = round(cur["temperature_2m"])
        cond = WMO_WEATHER.get(cur.get("weather_code"), "INDORE")
        return {"temp_c": temp, "cond": cond, "is_day": bool(cur.get("is_day", 1))}
    except Exception:
        return None


def introspect_pipeline(owner, repo):
    """Auto-detect real architecture nodes from repository manifests & files (zero REST API quota)."""
    pkg_blobs = []
    for p in ("frontend/package.json", "client/package.json", "package.json", "server/package.json"):
        txt = raw_gh(owner, repo, p)
        if txt:
            pkg_blobs.append(txt.lower())
    pkg_all = "\n".join(pkg_blobs)

    req_txt = ""
    for p in ("backend/requirements.txt", "requirements.txt"):
        txt = raw_gh(owner, repo, p)
        if txt:
            req_txt += txt.lower()

    has_firebase = raw_gh(owner, repo, "firebase.json") is not None
    has_docker = raw_gh(owner, repo, "Dockerfile") is not None or raw_gh(owner, repo, "render.yaml") is not None

    nodes = []
    # 1. Client layer
    if "@react-three" in pkg_all or "three" in pkg_all:
        nodes.append(("CLIENT", "React + 3D"))
    elif "react" in pkg_all and ("typescript" in pkg_all or '"vite"' in pkg_all):
        nodes.append(("CLIENT", "React + Vite"))
    elif "react" in pkg_all:
        nodes.append(("CLIENT", "React UI"))

    # 2. API / Core layer
    if "fastapi" in req_txt:
        nodes.append(("API", "FastAPI"))
    elif "express" in pkg_all:
        nodes.append(("API", "Express REST"))

    # 3. Domain / Engine layer
    if "pandas" in req_txt or "scipy" in req_txt or "scikit" in req_txt:
        nodes.append(("ENGINE", "Pandas · SciPy"))
    elif "jwt" in req_txt or "jsonwebtoken" in pkg_all or "bcryptjs" in pkg_all or "argon2" in req_txt:
        nodes.append(("SECURITY", "JWT + Auth"))
    elif "compression" in pkg_all:
        nodes.append(("PERF", "Gzip + Cache"))

    # 4. Data / Infra layer
    if "pymongo" in req_txt or "mongoose" in pkg_all or "mongodb" in pkg_all:
        nodes.append(("DATA", "MongoDB"))
    elif has_firebase:
        nodes.append(("HOSTING", "Firebase"))
    elif has_docker:
        nodes.append(("DEPLOY", "Docker/Render"))

    return nodes[:4]


def fetch_commits_atom(owner, repo):
    """Fallback commit fetcher via github.com Atom feed (does not consume REST API quota)."""
    try:
        body, _ = _request_text(f"https://github.com/{owner}/{repo}/commits.atom", accept="application/atom+xml", timeout=12)
        root = ET.fromstring(body)
        ns = {"a": "http://www.w3.org/2005/Atom"}
        out = []
        for e in root.findall("a:entry", ns):
            sha = e.findtext("a:id", "", ns).split("/")[-1][:7]
            lines = (e.findtext("a:title", "", ns) or "").strip().splitlines()
            msg = lines[0].strip() if lines else ""
            at = (e.findtext("a:updated", "", ns) or "").strip()
            if sha and msg:
                out.append({"sha": sha, "msg": msg, "at": at})
        return out
    except Exception:
        return []


def classify_commit(msg):
    m = msg.lower().strip()
    if m.startswith(("feat", "add", "implement", "create", "build")):
        return "feat"
    if m.startswith(("fix", "bug", "hotfix", "resolve", "patch")):
        return "fix"
    if m.startswith(("perf", "opt", "cache", "speed")):
        return "perf"
    if m.startswith(("style", "ui", "design", "css", "layout")):
        return "style"
    if m.startswith(("doc", "readme", "update readme")):
        return "docs"
    return "other"


def load_data():
    cached = json.load(open(CACHE, encoding="utf-8")) if os.path.exists(CACHE) else {}
    weather = fetch_weather() or cached.get("weather")
    try:
        users = {}
        repos_map = {}
        langs = {}
        commits = []
        contrib = {}
        latencies = []
        all_ok = True

        for acc in ACCOUNTS:
            for d, lvl in fetch_contributions(acc).items():
                contrib[d] = max(contrib.get(d, 0), lvl)
            try:
                u, ms = gh(f"/users/{acc}")
                latencies.append(ms)
                users[acc] = {k: u.get(k) for k in ("public_repos", "followers", "following", "created_at")}
                acc_repos, ms2 = gh(f"/users/{acc}/repos?per_page=100&sort=pushed")
                latencies.append(ms2)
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

        if not all_ok and cached:
            raise RuntimeError("partial API failure; using cache")

        repos = sorted(repos_map.values(), key=lambda r: r.get("pushed_at") or "", reverse=True)
        for r in repos[:25]:
            try:
                rl, _ = gh(f"/repos/{r['owner']}/{r['name']}/languages")
                for k, v in rl.items():
                    langs[k] = langs.get(k, 0) + v
            except Exception:
                pass

        hours = [0] * 24
        dna = {"feat": 0, "fix": 0, "perf": 0, "style": 0, "docs": 0, "other": 0}
        seen_shas = set()
        for r in repos[:6]:
            parsed_commits = []
            try:
                rc, _ = gh(f"/repos/{r['owner']}/{r['name']}/commits?per_page=30")
                for c in rc:
                    parsed_commits.append({
                        "sha": c["sha"][:7],
                        "msg": (c.get("commit", {}).get("message") or "").splitlines()[0].strip(),
                        "at": c.get("commit", {}).get("author", {}).get("date"),
                    })
            except Exception:
                parsed_commits = fetch_commits_atom(r["owner"], r["name"])

            for c in parsed_commits:
                sha, msg, at = c["sha"], c["msg"], c.get("at")
                if not msg or "[skip ci]" in msg or sha in seen_shas:
                    continue
                seen_shas.add(sha)
                if at:
                    dt_ist = datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(IST)
                    hours[dt_ist.hour] += 1
                dna[classify_commit(msg)] += 1
                commits.append({"sha": sha, "repo": r["name"], "owner": r["owner"], "msg": msg, "at": at})

        commits.sort(key=lambda c: c.get("at") or "", reverse=True)

        # Preserve cached langs/commits if rate-limited during sub-requests
        if not langs and cached.get("langs"):
            langs = cached["langs"]
        if not commits and cached.get("commits"):
            commits = cached["commits"]
            hours = cached.get("hours", hours)
            dna = cached.get("dna", dna)

        pipelines = {}
        for p in CFG["projects"]:
            owner = p.get("owner") or USER
            key = f"{owner}/{p['repo']}".lower()
            nodes = introspect_pipeline(owner, p["repo"])
            pipelines[key] = nodes or (cached.get("pipelines", {}).get(key) or [])

        data = {
            "user": {"public_repos": len(repos), "followers": sum((u.get("followers") or 0) for u in users.values()), "accounts": users},
            "repos": repos,
            "langs": langs,
            "commits": commits[:8],
            "hours": hours,
            "dna": dna,
            "total_commits_sampled": sum(dna.values()),
            "contrib": dict(sorted(contrib.items())),
            "pipelines": pipelines,
            "weather": weather,
            "api_ms": round(sum(latencies) / max(1, len(latencies))),
            "fetched": datetime.now(timezone.utc).isoformat(),
        }
        with open(CACHE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        print(f"live data ok ({len(repos)} repos, {sum(dna.values())} commits sampled, {len(contrib)} contrib days)")
        return data
    except Exception as e:
        print("API fallback:", e, file=sys.stderr)
        base = dict(cached) if cached else {"user": {}, "repos": [], "langs": {}, "commits": [], "hours": [0] * 24, "dna": {}, "total_commits_sampled": 0, "contrib": {}, "pipelines": {}, "api_ms": 0}
        if weather:
            base["weather"] = weather

        # Refresh contributions without REST API quota
        c_map = dict(base.get("contrib") or {})
        for acc in ACCOUNTS:
            for d, lvl in fetch_contributions(acc).items():
                c_map[d] = max(c_map.get(d, 0), lvl)
        if c_map:
            base["contrib"] = dict(sorted(c_map.items()))

        # Refresh commits via Atom feed if missing (zero REST API quota)
        if not base.get("commits"):
            targets = [(r["owner"], r["name"]) for r in base.get("repos", [])[:6]] or [(p.get("owner") or USER, p["repo"]) for p in CFG["projects"]]
            hours = [0] * 24
            dna = {"feat": 0, "fix": 0, "perf": 0, "style": 0, "docs": 0, "other": 0}
            seen = set()
            cmts = []
            for owner, rname in targets:
                for c in fetch_commits_atom(owner, rname):
                    sha, msg, at = c["sha"], c["msg"], c.get("at")
                    if not msg or "[skip ci]" in msg or sha in seen:
                        continue
                    seen.add(sha)
                    if at:
                        dt_ist = datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(IST)
                        hours[dt_ist.hour] += 1
                    dna[classify_commit(msg)] += 1
                    cmts.append({"sha": sha, "repo": rname, "owner": owner, "msg": msg, "at": at})
            cmts.sort(key=lambda c: c.get("at") or "", reverse=True)
            if cmts:
                base["commits"] = cmts[:8]
                base["hours"] = hours
                base["dna"] = dna
                base["total_commits_sampled"] = sum(dna.values())

        if base.get("repos") or base.get("commits"):
            with open(CACHE, "w", encoding="utf-8") as f:
                json.dump(base, f, indent=1)
        return base


D = load_data()


# ---------- helpers ----------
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


STYLE = f"""
text{{font-family:{MONO}}} .sans{{font-family:{SANS}}}
@keyframes blink{{0%,49%{{opacity:1}}50%,100%{{opacity:0}}}}
.cur{{animation:blink 1s steps(1) infinite}}
@keyframes pulse{{0%,100%{{opacity:.28;transform:scale(1)}}50%{{opacity:.92;transform:scale(1.22)}}}}
.pulse{{animation:pulse 2.2s ease-in-out infinite;transform-box:fill-box;transform-origin:center}}
@keyframes ping{{0%{{opacity:.7;transform:scale(.85)}}100%{{opacity:0;transform:scale(1.65)}}}}
.ping{{animation:ping 2.4s cubic-bezier(0,0,.2,1) infinite;transform-box:fill-box;transform-origin:center}}
@keyframes flow{{to{{stroke-dashoffset:-24}}}}
.flow{{animation:flow 1.2s linear infinite}}
"""


def shell(w, h, body, T, title=None, glow_x="82%", glow_y="18%", glow_c=None, minimal_hdr=None):
    gc = glow_c or T["grn"]
    chrome = ""
    if title:
        chrome = (
            f'<rect width="{w}" height="42" fill="{T["panel2"]}"/>'
            f'<rect y="41" width="{w}" height="1" fill="{T["line"]}"/>'
            f'<circle cx="22" cy="21" r="5.5" fill="#FF5F57"/>'
            f'<circle cx="40" cy="21" r="5.5" fill="#FEBC2E"/>'
            f'<circle cx="58" cy="21" r="5.5" fill="#28C840"/>'
            f'<text x="{w / 2}" y="25" text-anchor="middle" font-size="12.5" fill="{T["dim"]}">{esc(title)}</text>'
        )
    elif minimal_hdr:
        lh, rh, rc = minimal_hdr
        chrome = (
            f'<rect width="{w}" height="34" fill="{T["panel2"]}"/>'
            f'<rect y="33" width="{w}" height="1" fill="{T["line"]}"/>'
            f'<text x="18" y="21" font-size="10.5" font-weight="700" letter-spacing="1.6" fill="{T["dim"]}">{esc(lh)}</text>'
            f'<text x="{w - 18}" y="21" text-anchor="end" font-size="10.5" font-weight="700" letter-spacing="1.2" fill="{rc}">{esc(rh)}</text>'
        )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="100%">'
        f'<defs><style>{STYLE}</style>'
        f'<clipPath id="r"><rect width="{w}" height="{h}" rx="14"/></clipPath>'
        f'<pattern id="g" width="24" height="24" patternUnits="userSpaceOnUse">'
        f'<path d="M24 0H0V24" fill="none" stroke="{T["line"]}" stroke-width=".6" opacity=".45"/></pattern>'
        f'<radialGradient id="amb" cx="{glow_x}" cy="{glow_y}" r="58%">'
        f'<stop offset="0" stop-color="{gc}" stop-opacity=".11"/>'
        f'<stop offset="1" stop-color="{T["bg"]}" stop-opacity="0"/></radialGradient>'
        f'<linearGradient id="hg" x1="0" x2="1"><stop offset="0" stop-color="{T["grn"]}"/><stop offset="1" stop-color="{T["cya"]}"/></linearGradient>'
        f'</defs>'
        f'<g clip-path="url(#r)">'
        f'<rect width="{w}" height="{h}" fill="{T["bg"]}"/>'
        f'<rect width="{w}" height="{h}" fill="url(#g)"/>'
        f'<rect width="{w}" height="{h}" fill="url(#amb)"/>'
        f'{chrome}{body}</g>'
        f'<rect x=".75" y=".75" width="{w - 1.5}" height="{h - 1.5}" rx="14" fill="none" stroke="{T["line"]}" stroke-width="1.5"/>'
        f'</svg>'
    )


def fade(delay, dur=0.45):
    return f'<animate attributeName="opacity" from="0" to="1" begin="{delay}s" dur="{dur}s" fill="freeze"/>'


def tline(x, y, parts, delay, size=15):
    t = "".join(f'<tspan fill="{c}">{esc(s)}</tspan>' for s, c in parts)
    return f'<text x="{x}" y="{y}" font-size="{size}" opacity="0" xml:space="preserve">{t}{fade(delay)}</text>'


# ---------- theme renderer ----------
def build_theme(theme_name, T):
    out = {}
    repos = D["repos"]
    U = D["user"]
    contrib_map = D.get("contrib", {})
    active_days = sum(1 for v in contrib_map.values() if v > 0)
    now_ist = datetime.now(IST)
    wx = D.get("weather")
    wx_str = f" · {wx['temp_c']}°C {wx['cond']}" if wx else ""
    api_ms = D.get("api_ms") or 0
    lat_str = f" · API {api_ms}ms" if api_ms else ""
    telemetry_pill = f"INDORE · {now_ist.strftime('%H:%M')} IST{wx_str}{lat_str}"

    # 1. HERO (800x496)
    h1, h2 = CFG["headline"]
    pw_pill = max(240, len(telemetry_pill) * 6.5 + 34)
    b = (
        f'<rect x="40" y="62" width="{pw_pill:.0f}" height="24" rx="12" fill="{T["panel"]}" stroke="{T["line"]}"/>'
        f'<circle cx="54" cy="74" r="3.8" fill="{T["grn"]}" class="pulse"/>'
        f'<text x="65" y="78" font-size="10.2" letter-spacing="1" fill="{T["dim"]}">{esc(telemetry_pill)}</text>'
    )
    b += f'<text class="sans" x="40" y="148" font-size="64" font-weight="800" fill="{T["txt"]}" letter-spacing="-2">{esc(h1)}</text>'
    b += f'<text class="sans" x="40" y="216" font-size="64" font-weight="800" fill="url(#hg)" letter-spacing="-2">{esc(h2)}</text>'
    b += tline(40, 270, [("$ ", T["grn"]), ("whoami", T["txt"])], 0.25)
    b += tline(40, 294, [("  " + CFG["name"], T["cya"]), (" · B.Tech CS", T["dim"])], 0.65)
    b += tline(40, 328, [("$ ", T["grn"]), ("cat focus.txt", T["txt"])], 1.05)
    b += tline(40, 352, [("  " + CFG["focus"], T["amb"])], 1.45)
    b += (
        f'<text x="40" y="388" font-size="15" opacity="0" xml:space="preserve">'
        f'<tspan fill="{T["grn"]}">$ </tspan><tspan fill="{T["txt"]}">./think --mode layers </tspan>'
        f'<tspan class="cur" fill="{T["grn"]}">█</tspan>{fade(1.85)}</text>'
    )
    x = 40
    for t, c in (("AI", T["grn"]), ("NETWORKING", T["cya"]), ("SCALABLE SYSTEMS", T["vio"])):
        w = len(t) * 8.2 + 24
        b += (
            f'<rect x="{x}" y="428" width="{w}" height="27" rx="13.5" fill="{T["panel"]}" stroke="{c}" stroke-width="1.3"/>'
            f'<text x="{x + w / 2}" y="445.5" text-anchor="middle" font-size="10.5" font-weight="700" letter-spacing="1.3" fill="{c}">{t}</text>'
        )
        x += w + 10

    layers = [
        ("L7", "APPLICATION", "ML · APIs", T["grn"]),
        ("L6", "PRESENTATION", "JSON · TLS", T["grn"]),
        ("L5", "SESSION", "Auth · State", T["cya"]),
        ("L4", "TRANSPORT", "TCP · UDP", T["cya"]),
        ("L3", "NETWORK", "IP · Routing", T["vio"]),
        ("L2", "DATA LINK", "Switching", T["vio"]),
        ("L1", "PHYSICAL", "Fiber · PHY", T["mag"]),
    ]
    LX, LY = 486, 74
    b += f'<line x1="{LX - 18}" y1="{LY + 20}" x2="{LX - 18}" y2="{LY + 6 * 54 + 20}" stroke="{T["line"]}" stroke-width="2"/>'
    b += f'<line class="flow" x1="{LX - 18}" y1="{LY + 20}" x2="{LX - 18}" y2="{LY + 6 * 54 + 20}" stroke="{T["cya"]}" stroke-width="1.5" stroke-dasharray="5 12" opacity=".75"/>'
    for i, (n, name, tech, c) in enumerate(layers):
        y = LY + i * 54
        s = i / 8
        b += (
            f'<g transform="translate({i * 3} 0)">'
            f'<rect x="{LX + 3}" y="{y + 3}" width="250" height="39" rx="9" fill="#000" opacity="{T["shadow_op"]}"/>'
            f'<rect x="{LX}" y="{y}" width="250" height="39" rx="9" fill="{T["panel"]}" stroke="{c}" stroke-width="1.4"/>'
            f'<rect x="{LX}" y="{y}" width="250" height="39" rx="9" fill="{c}" opacity="0">'
            f'<animate attributeName="opacity" values="0;0;.26;0;0" keyTimes="0;{s:.3f};{s + 0.06:.3f};{s + 0.16:.3f};1" dur="7s" repeatCount="indefinite"/></rect>'
            f'<circle cx="{LX + 15}" cy="{y + 19.5}" r="3.2" fill="{c}" opacity=".9"/>'
            f'<text x="{LX + 27}" y="{y + 23.5}" font-size="11.5" font-weight="700" fill="{c}">{n}</text>'
            f'<text x="{LX + 52}" y="{y + 23.5}" font-size="10.8" letter-spacing=".8" fill="{T["txt"]}">{name}</text>'
            f'<text x="{LX + 238}" y="{y + 23.5}" text-anchor="end" font-size="9.8" fill="{T["dim"]}">{esc(tech)}</text>'
            f'</g>'
        )
    b += (
        f'<circle r="8.5" fill="{T["amb"]}" opacity=".25" cx="{LX - 18}" cy="{LY + 20}">'
        f'<animate attributeName="cy" values="{LY + 20};{LY + 20 + 6 * 54}" dur="7s" repeatCount="indefinite"/></circle>'
        f'<circle r="5" fill="{T["amb"]}" cx="{LX - 18}" cy="{LY + 20}">'
        f'<animate attributeName="cy" values="{LY + 20};{LY + 20 + 6 * 54}" dur="7s" repeatCount="indefinite"/>'
        f'<animate attributeName="opacity" values="1;1;0" keyTimes="0;.9;1" dur="7s" repeatCount="indefinite"/></circle>'
        f'<text x="{LX - 18}" y="{LY - 9}" text-anchor="middle" font-size="9" letter-spacing="1" fill="{T["amb"]}">PKT</text>'
    )
    out["hero"] = shell(800, 492, b, T, title=f"{USER}@indore: ~/layers", glow_x="80%", glow_y="24%", glow_c=T["cya"])

    # 2. COMMAND DOCK PILLS (4 x 192x48)
    latest_repo = repos[0]["name"] if repos else CFG["projects"][0]["repo"]
    latest_owner = repos[0]["owner"] if repos else USER
    latest_short = latest_repo if len(latest_repo) <= 14 else latest_repo[:13].rstrip("-_") + "…"
    dock_specs = [
        ("dock-site", "WEBSITE", CFG["website"].replace("https://", "") + " ↗", T["grn"]),
        ("dock-main", "PRIMARY", "@Aagam124 ↗", T["cya"]),
        ("dock-alt", "PROFILE", f"@{USER} ↗", T["vio"]),
        ("dock-now", "NOW BUILDING", f"● {latest_short}", T["amb"]),
    ]
    for fn, tag, val, col in dock_specs:
        db = (
            f'<rect x="10" y="14" width="3" height="22" rx="1.5" fill="{col}"/>'
            f'<text x="22" y="21" font-size="8.8" letter-spacing="1.4" fill="{T["dim"]}">{esc(tag)}</text>'
            f'<text x="22" y="37" font-size="12" font-weight="700" fill="{col}">{esc(val)}</text>'
        )
        out[fn] = shell(192, 50, db, T, glow_x="90%", glow_y="50%", glow_c=col)

    # 3. ABOUT BENTO CARD (396x376)
    ab = ""
    rows = [
        ("name", f'"{CFG["name"]}"', T["amb"]),
        ("focus", '"AI · Net · Scale"', T["grn"]),
        ("study", f'"{CFG["studying"]["name"]} · Apr 2027"', T["amb"]),
        ("shipped", f'{len(CFG["projects"])}', T["mag"]),
        ("based", f'"{CFG["location"]}"', T["amb"]),
        ("edu", '"B.Tech CS @ MediCaps"', T["amb"]),
    ]
    ab += f'<text x="22" y="64" font-size="11.5" fill="{T["dim"]}">{{</text>'
    for i, (k, v, c) in enumerate(rows):
        y = 87 + i * 24
        ab += (
            f'<text x="22" y="{y}" font-size="11.5" xml:space="preserve">'
            f'<tspan fill="{T["cya"]}">  "{k}"</tspan><tspan fill="{T["dim"]}">: </tspan>'
            f'<tspan fill="{c}">{esc(v)}</tspan><tspan fill="{T["dim"]}">{"," if i < len(rows) - 1 else ""}</tspan></text>'
        )
    ab += f'<text x="22" y="232" font-size="11.5" fill="{T["dim"]}">}}</text>'
    for j, ln in enumerate(wrap("// " + CFG["bio"], 46)[:2]):
        ab += f'<text x="22" y="{255 + j * 15}" font-size="10.2" fill="{T["dim"]}">{esc(ln)}</text>'

    kpis = [
        ("REPOS", str(U.get("public_repos") or len(repos)), T["grn"]),
        ("ACTIVE DAYS", str(active_days), T["vio"]),
        ("FOLLOWERS", str(U.get("followers") or 0), T["cya"]),
        ("SAMPLED COMMITS", str(D.get("total_commits_sampled") or len(D["commits"])), T["amb"]),
    ]
    for idx, (lbl, val, col) in enumerate(kpis):
        kx = 20 + (idx % 2) * 182
        ky = 284 + (idx // 2) * 42
        ab += (
            f'<rect x="{kx}" y="{ky}" width="174" height="36" rx="8" fill="{T["panel"]}" stroke="{T["line"]}"/>'
            f'<rect x="{kx}" y="{ky}" width="3.5" height="36" rx="1.7" fill="{col}"/>'
            f'<text x="{kx + 12}" y="{ky + 22}" font-size="9.5" letter-spacing="1" fill="{T["dim"]}">{lbl}</text>'
            f'<text class="sans" x="{kx + 162}" y="{ky + 25}" text-anchor="end" font-size="18" font-weight="800" fill="{col}">{val}</text>'
        )
    out["about"] = shell(396, 376, ab, T, minimal_hdr=("ABOUT.JSON", "● LIVE", T["grn"]), glow_x="85%", glow_y="85%", glow_c=T["grn"])

    # 4. CIRCADIAN CODING RADAR + COMMIT DNA (396x376)
    hours = D.get("hours") or [0] * 24
    max_h = max(hours) or 1
    cx, cy, R = 198, 168, 78
    # Find peak 4-hour window
    best_s, best_sum = 0, -1
    for h0 in range(24):
        s4 = sum(hours[(h0 + k) % 24] for k in range(4))
        if s4 > best_sum:
            best_sum, best_s = s4, h0
    peak_lbl = f"PEAK {best_s:02d}H–{(best_s + 4) % 24:02d}H IST"

    rb = ""
    for rad in (26, 52, 78):
        rb += f'<circle cx="{cx}" cy="{cy}" r="{rad}" fill="none" stroke="{T["line"]}" stroke-width="1" stroke-dasharray="3 4"/>'
    for h_idx in range(24):
        ang = math.radians(h_idx * 15 - 90)
        x2 = cx + R * math.cos(ang)
        y2 = cy + R * math.sin(ang)
        rb += f'<line x1="{cx}" y1="{cy}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{T["line"]}" stroke-width=".7" opacity=".7"/>'

    pts = []
    for h_idx in range(24):
        ang = math.radians(h_idx * 15 - 90)
        mag = 12 + (R - 12) * (hours[h_idx] / max_h)
        px = cx + mag * math.cos(ang)
        py = cy + mag * math.sin(ang)
        pts.append(f"{px:.1f},{py:.1f}")
        if hours[h_idx] > 0:
            rb += f'<circle cx="{px:.1f}" cy="{py:.1f}" r="2.6" fill="{T["cya"]}"/>'

    rb += f'<polygon points="{" ".join(pts)}" fill="{T["grn"]}" fill-opacity=".2" stroke="{T["grn"]}" stroke-width="1.8"/>'
    # Sweep hand
    rb += (
        f'<line x1="{cx}" y1="{cy}" x2="{cx}" y2="{cy - R}" stroke="{T["amb"]}" stroke-width="1.5" opacity=".7">'
        f'<animateTransform attributeName="transform" type="rotate" from="0 {cx} {cy}" to="360 {cx} {cy}" dur="12s" repeatCount="indefinite"/></line>'
        f'<circle cx="{cx}" cy="{cy}" r="3.5" fill="{T["grn"]}"/>'
    )
    rb += (
        f'<text x="{cx}" y="{cy - R - 10}" text-anchor="middle" font-size="10" font-weight="700" fill="{T["dim"]}">00h</text>'
        f'<text x="{cx + R + 12}" y="{cy + 4}" text-anchor="start" font-size="10" font-weight="700" fill="{T["dim"]}">06h</text>'
        f'<text x="{cx}" y="{cy + R + 18}" text-anchor="middle" font-size="10" font-weight="700" fill="{T["dim"]}">12h</text>'
        f'<text x="{cx - R - 12}" y="{cy + 4}" text-anchor="end" font-size="10" font-weight="700" fill="{T["dim"]}">18h</text>'
    )
    # Commit DNA strip
    dna = D.get("dna") or {"feat": 1}
    dna_tot = sum(dna.values()) or 1
    dna_cols = [("feat", T["grn"]), ("fix", T["mag"]), ("perf", T["cya"]), ("style", T["vio"]), ("docs", T["amb"]), ("other", T["dim"])]
    rb += f'<text x="22" y="294" font-size="9.5" letter-spacing="1.4" fill="{T["dim"]}">COMMIT DNA (CONVENTIONAL DISTRIBUTION)</text>'
    dx, dw = 22, 352
    for key, col in dna_cols:
        cnt = dna.get(key, 0)
        if cnt <= 0:
            continue
        w = max(4, dw * cnt / dna_tot)
        rb += f'<rect x="{dx:.1f}" y="304" width="{max(2, w - 2):.1f}" height="12" rx="3" fill="{col}"/>'
        dx += w
    lx, ly = 22, 338
    for key, col in dna_cols:
        cnt = dna.get(key, 0)
        if cnt <= 0:
            continue
        pct = round(100 * cnt / dna_tot)
        tag = f"{key} {pct}%"
        if lx + len(tag) * 6.5 + 16 > 380:
            lx = 22
            ly += 16
        rb += f'<circle cx="{lx + 4}" cy="{ly - 3.5}" r="3.5" fill="{col}"/><text x="{lx + 12}" y="{ly}" font-size="10" fill="{T["txt"]}">{tag}</text>'
        lx += len(tag) * 6.5 + 18

    out["radar"] = shell(396, 376, rb, T, minimal_hdr=("CODING RADAR // IST", peak_lbl, T["amb"]), glow_x="50%", glow_y="45%", glow_c=T["cya"])

    # 5. PULSE BENTO CARD (396x316)
    pb = ""
    if contrib_map:
        dates = sorted(contrib_map.keys())
        last_dt = datetime.strptime(dates[-1], "%Y-%m-%d").date()
        end_dow = (last_dt.weekday() + 1) % 7
        total_cells = 19 * 7 + (end_dow + 1)
        start_dt = last_dt - timedelta(days=total_cells - 1)

        cur_streak = 0
        for d in reversed(dates):
            if contrib_map[d] > 0:
                cur_streak += 1
            elif d == dates[-1]:
                continue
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

        pills = [(f"ACTIVE {active_days}D", T["grn"]), (f"STREAK {cur_streak}D", T["amb"]), (f"BEST {best_streak}D", T["cya"])]
        px = 22
        for txt, col in pills:
            pw = len(txt) * 6.6 + 18
            pb += (
                f'<rect x="{px:.0f}" y="48" width="{pw:.0f}" height="22" rx="11" fill="{T["panel"]}" stroke="{col}" stroke-width="1.1"/>'
                f'<text x="{px + pw / 2:.0f}" y="62.5" text-anchor="middle" font-size="9.5" font-weight="700" fill="{col}">{txt}</text>'
            )
            px += pw + 8

        CELL, GAP = 13, 4
        STEP = CELL + GAP
        GX, GY = 36, 94
        MONTHS = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        last_m = None
        weekly = [0] * 20
        for idx in range(total_cells):
            cur_d = start_dt + timedelta(days=idx)
            ci, ri = idx // 7, idx % 7
            cx_c, cy_c = GX + ci * STEP, GY + ri * STEP
            if ri == 0 and cur_d.month != last_m and ci < 19:
                last_m = cur_d.month
                pb += f'<text x="{cx_c}" y="{GY - 7}" font-size="9" fill="{T["dim"]}">{MONTHS[cur_d.month]}</text>'
            lvl = contrib_map.get(cur_d.isoformat(), 0)
            weekly[min(19, ci)] += lvl
            fill = T["lvl"][min(4, max(0, lvl))]
            anim = ""
            if lvl >= 3:
                anim = f'<animate attributeName="opacity" values=".68;1;.68" dur="{2.1 + (idx % 4) * 0.35:.2f}s" repeatCount="indefinite"/>'
            pb += f'<rect x="{cx_c}" y="{cy_c}" width="{CELL}" height="{CELL}" rx="3.2" fill="{fill}" stroke="{T["line"] if lvl == 0 else fill}" stroke-width=".7">{anim}</rect>'

        for r_lbl, r_idx in (("M", 1), ("W", 3), ("F", 5)):
            pb += f'<text x="22" y="{GY + r_idx * STEP + 10}" font-size="9" fill="{T["dim"]}">{r_lbl}</text>'

        # Weekly velocity sparkline
        w_max = max(weekly) or 1
        sp_pts = " ".join(f"{GX + i * STEP + 6},{268 - 32 * (w / w_max):.1f}" for i, w in enumerate(weekly))
        pb += f'<text x="22" y="234" font-size="9" letter-spacing="1.2" fill="{T["dim"]}">20-WEEK VELOCITY</text>'
        pb += f'<polyline points="{sp_pts}" fill="none" stroke="{T["cya"]}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>'

        lx = 248
        pb += f'<text x="{lx - 6}" y="295" text-anchor="end" font-size="9" fill="{T["dim"]}">Less</text>'
        for k, lc in enumerate(T["lvl"]):
            pb += f'<rect x="{lx + k * 14}" y="286" width="10" height="10" rx="2.5" fill="{lc}" stroke="{T["line"] if k == 0 else lc}" stroke-width=".6"/>'
        pb += f'<text x="{lx + 5 * 14 + 4}" y="295" font-size="9" fill="{T["dim"]}">More</text>'
    out["pulse"] = shell(396, 316, pb, T, minimal_hdr=("SHIPPING CADENCE", "20W PULSE", T["grn"]), glow_x="20%", glow_y="75%", glow_c=T["grn"])

    # 6. LANGUAGES BENTO CARD (396x316)
    L = D["langs"] or CFG["fallback_languages"]
    is_bytes = bool(D["langs"])
    tot = sum(L.values()) or 1
    top = sorted(L.items(), key=lambda kv: -kv[1])[:5]
    lb = ""
    x, W = 22, 352
    for i, (k, v) in enumerate(top):
        w = max(5, W * v / tot)
        c = LANGCOL.get(k, [T["grn"], T["cya"], T["vio"], T["amb"], T["mag"]][i % 5])
        lb += f'<rect x="{x:.1f}" y="52" width="{max(3, w - 2):.1f}" height="12" rx="3.5" fill="{c}"/>'
        x += w
    for i, (k, v) in enumerate(top):
        c = LANGCOL.get(k, [T["grn"], T["cya"], T["vio"], T["amb"], T["mag"]][i % 5])
        y = 100 + i * 38
        pct = 100 * v / tot
        bw = max(10, 136 * pct / 100)
        lb += f'<circle cx="27" cy="{y - 4}" r="4.8" fill="{c}"/><text x="39" y="{y}" font-size="12" font-weight="700" fill="{T["txt"]}">{esc(k[:12])}</text>'
        lb += f'<rect x="128" y="{y - 10}" width="136" height="10" rx="5" fill="{T["panel"]}" stroke="{T["line"]}"/>'
        lb += (
            f'<rect x="128" y="{y - 10}" width="{bw:.0f}" height="10" rx="5" fill="{c}">'
            f'<animate attributeName="width" from="10" to="{bw:.0f}" dur="1s" begin="{i * 0.1:.2f}s" calcMode="spline" keyTimes="0;1" keySplines=".2 .8 .2 1"/></rect>'
        )
        if is_bytes:
            lb += f'<text x="326" y="{y}" text-anchor="end" font-size="10" fill="{T["dim"]}">{fmt_bytes(v)}</text>'
        lb += f'<text x="376" y="{y}" text-anchor="end" font-size="11.5" font-weight="700" fill="{c}">{pct:.1f}%</text>'
    lb += f'<text x="22" y="295" font-size="9.8" fill="{T["dim"]}">across {len(repos) or len(CFG["projects"])} public repos · auto-aggregated</text>'
    out["languages"] = shell(396, 316, lb, T, minimal_hdr=("DAILY DRIVERS", "CODEBASE", T["vio"]), glow_x="80%", glow_y="20%", glow_c=T["vio"])

    # 7. PROJECTS WITH AUTO-INTROSPECTED ARCHITECTURE SCHEMATIC (800x264)
    byname_full = {f"{r['owner']}/{r['name']}".lower(): r for r in repos}
    byname = {r["name"].lower(): r for r in repos}
    proj_files = []
    for i, p in enumerate(CFG["projects"]):
        owner = p.get("owner") or USER
        r = byname_full.get(f"{owner}/{p['repo']}".lower()) or byname.get(p["repo"].lower(), {})
        lang = r.get("language") or "—"
        lc = LANGCOL.get(lang, T["grn"])
        pushed = r.get("pushed_at")
        fresh = bool(pushed) and (datetime.now(timezone.utc) - datetime.fromisoformat(pushed.replace("Z", "+00:00"))).days < 30
        cc = T["grn"] if fresh else T["amb"]

        b = f'<rect x="0" y="34" width="146" height="230" fill="{T["panel2"]}"/><rect x="146" y="34" width="1" height="230" fill="{T["line"]}"/>'
        cx_n, cy_n = 73, 142
        pts = " ".join(f"{cx_n + 38 * math.cos(math.pi / 3 * k + math.pi / 6):.1f},{cy_n + 38 * math.sin(math.pi / 3 * k + math.pi / 6):.1f}" for k in range(6))
        b += (
            f'<circle cx="{cx_n}" cy="{cy_n}" r="47" fill="none" stroke="{lc}" stroke-width="1" stroke-dasharray="4 6" opacity=".5">'
            f'<animateTransform attributeName="transform" type="rotate" from="0 {cx_n} {cy_n}" to="360 {cx_n} {cy_n}" dur="18s" repeatCount="indefinite"/></circle>'
            f'<polygon points="{pts}" fill="none" stroke="{lc}" stroke-width="2.2"/>'
            f'<polygon points="{pts}" fill="{lc}" opacity=".14" class="pulse"/>'
            f'<text class="sans" x="{cx_n}" y="{cy_n + 10}" text-anchor="middle" font-size="26" font-weight="800" fill="{T["txt"]}">{i + 1:02d}</text>'
            f'<text x="73" y="216" text-anchor="middle" font-size="9.5" letter-spacing="2" fill="{T["dim"]}">NODE</text>'
        )
        b += f'<text x="168" y="66" font-size="11.5" letter-spacing="1" fill="{T["cya"]}">{esc(p.get("stack", ""))}</text>'
        b += f'<text class="sans" x="168" y="106" font-size="34" font-weight="800" fill="{T["txt"]}" letter-spacing="-1">{esc(p["title"])}</text>'
        for j, ln in enumerate(wrap(p.get("tagline") or r.get("description") or "", 58)[:2]):
            b += f'<text x="168" y="{128 + j * 18}" font-size="12.5" fill="{T["dim"]}">{esc(ln)}</text>'

        chips = [
            (f"● {lang}", lc),
            (f"★ {r.get('stargazers_count', 0)}", T["amb"]),
            (f"⑂ {r.get('forks_count', 0)}", T["vio"]),
            (f"{'●' if fresh else '○'} pushed {ago(pushed)}", cc),
        ]
        x_c = 168
        for t, c in chips:
            w = len(t) * 6.8 + 16
            b += (
                f'<rect x="{x_c}" y="158" width="{w:.0f}" height="21" rx="10.5" fill="{T["panel"]}" stroke="{c}" stroke-width="1.1"/>'
                f'<text x="{x_c + w / 2:.0f}" y="172" text-anchor="middle" font-size="10.2" fill="{c}">{esc(t)}</text>'
            )
            x_c += w + 7

        # Auto-introspected live architecture schematic strip
        nodes = D.get("pipelines", {}).get(f"{owner}/{p['repo']}".lower()) or []
        if nodes:
            b += f'<rect x="168" y="192" width="612" height="56" rx="9" fill="{T["panel2"]}" stroke="{T["line"]}"/>'
            b += f'<text x="180" y="207" font-size="8.8" letter-spacing="1.4" fill="{T["dim"]}">AUTO-INTROSPECTED ARCHITECTURE</text>'
            nw, ng = 128, 22
            nx0, ny0 = 180, 215
            for k, (role, tech) in enumerate(nodes[:4]):
                nx = nx0 + k * (nw + ng)
                ncol = [T["cya"], T["grn"], T["vio"], T["amb"]][k % 4]
                if k < len(nodes) - 1:
                    ax1, ax2, ay = nx + nw, nx + nw + ng, ny0 + 13
                    b += f'<line x1="{ax1}" y1="{ay}" x2="{ax2}" y2="{ay}" stroke="{T["line"]}" stroke-width="2"/>'
                    b += f'<circle r="2.8" fill="{T["grn"]}"><animate attributeName="cx" values="{ax1 + 2};{ax2 - 2}" dur="1.4s" begin="{k * 0.35:.2f}s" repeatCount="indefinite"/><animate attributeName="cy" values="{ay};{ay}" dur="1.4s" repeatCount="indefinite"/></circle>'
                b += (
                    f'<rect x="{nx}" y="{ny0}" width="{nw}" height="26" rx="6" fill="{T["panel"]}" stroke="{ncol}" stroke-width="1.1"/>'
                    f'<text x="{nx + 8}" y="{ny0 + 11}" font-size="7.5" letter-spacing="1" fill="{ncol}">{esc(role)}</text>'
                    f'<text x="{nx + 8}" y="{ny0 + 21.5}" font-size="10.2" font-weight="700" fill="{T["txt"]}">{esc(tech[:16])}</text>'
                )

        fn = f"project-{i + 1}"
        out[fn] = shell(800, 264, b, T, minimal_hdr=(f"BLUEPRINT // 0{i + 1} · {owner}/{p['repo']}", "OPEN REPO →", T["grn"]), glow_x="88%", glow_y="25%", glow_c=lc)
        proj_files.append((fn, {**p, "owner": owner}))

    # 8. ACTIVITY DRAWER SVG (800xheight)
    if D["commits"]:
        cmts = D["commits"][:6]
        ab2 = f'<text x="36" y="74" font-size="11.5" font-weight="700" letter-spacing="1.6" fill="{T["grn"]}">$ git log --graph --oneline --all</text>'
        y_top, y_bot = 112, 112 + (len(cmts) - 1) * 32
        if len(cmts) > 1:
            ab2 += f'<line x1="44" y1="{y_top}" x2="44" y2="{y_bot}" stroke="{T["line"]}" stroke-width="2"/>'
            ab2 += f'<line class="flow" x1="44" y1="{y_top}" x2="44" y2="{y_bot}" stroke="{T["grn"]}" stroke-width="1.5" stroke-dasharray="4 10" opacity=".65"/>'
        for i, c in enumerate(cmts):
            y = 112 + i * 32
            nc = T["grn"] if i == 0 else T["cya"]
            raw_msg = c["msg"]
            short_msg = raw_msg if len(raw_msg) <= 46 else raw_msg[:45].rstrip() + "…"
            ab2 += f'<circle cx="44" cy="{y - 4}" r="4.2" fill="{T["panel"]}" stroke="{nc}" stroke-width="2"/>'
            ab2 += (
                f'<text x="62" y="{y}" font-size="13" xml:space="preserve">'
                f'<tspan fill="{T["amb"]}">{esc(c["sha"])}</tspan>'
                f'<tspan fill="{T["txt"]}"> {esc(short_msg)}</tspan>'
                f'<tspan fill="{T["dim"]}">  ({esc(c["repo"])} · {ago(c.get("at"))})</tspan></text>'
            )
        out["activity"] = shell(800, 134 + len(cmts) * 32, ab2, T, title="~/git — recent commits", glow_x="12%", glow_y="35%", glow_c=T["grn"])

    # 9. ROADMAP (800x372)
    R = CFG["roadmap"]
    n = len(R)
    xs = [115 + i * (570 / max(1, n - 1)) for i in range(n)]
    ys = [214, 272, 214, 272][:n]
    rm = f'<text x="40" y="66" font-size="11.5" letter-spacing="1.6" font-weight="700" fill="{T["grn"]}">$ traceroute future.dev</text>'
    rm += f'<text class="sans" x="40" y="114" font-size="36" font-weight="800" fill="{T["txt"]}" letter-spacing="-1">Up <tspan fill="url(#hg)">next.</tspan></text>'
    for i in range(n - 1):
        mx = (xs[i] + xs[i + 1]) / 2
        seg = f"M {xs[i]} {ys[i]} C {mx} {ys[i]}, {mx} {ys[i + 1]}, {xs[i + 1]} {ys[i + 1]}"
        rm += (
            f'<path d="{seg}" fill="none" stroke="{T["line"]}" stroke-width="3"/>'
            f'<path class="flow" d="{seg}" fill="none" stroke="{T["cya"]}" stroke-width="2" stroke-dasharray="6 18" opacity=".8"/>'
            f'<text x="{mx}" y="{(ys[i] + ys[i + 1]) / 2 - 14}" text-anchor="middle" font-size="10" fill="{T["dim"]}">hop {i + 1}</text>'
        )
    if n > 1:
        full_path = f"M {xs[0]} {ys[0]} " + " ".join(
            f"C {(xs[i] + xs[i + 1]) / 2} {ys[i]}, {(xs[i] + xs[i + 1]) / 2} {ys[i + 1]}, {xs[i + 1]} {ys[i + 1]}"
            for i in range(n - 1)
        )
        rm += f'<circle r="4.5" fill="{T["grn"]}"><animateMotion dur="4.5s" repeatCount="indefinite" path="{full_path}"/></circle>'

    SC = {"done": T["grn"], "active": T["amb"], "next": T["dim"]}
    for i, s in enumerate(R):
        c = SC.get(s["status"], T["dim"])
        x, y = xs[i], ys[i]
        if s["status"] == "active":
            rm += (
                f'<circle cx="{x}" cy="{y}" r="25" fill="none" stroke="{c}" stroke-width="1.5" class="ping"/>'
                f'<circle cx="{x}" cy="{y}" r="29" fill="{c}" opacity=".16" class="pulse"/>'
            )
        rm += (
            f'<circle cx="{x}" cy="{y}" r="23" fill="{T["panel"]}" stroke="{c}" stroke-width="2.8"/>'
            f'<text class="sans" x="{x}" y="{y + 6}" text-anchor="middle" font-size="15.5" font-weight="800" fill="{c}">{"✓" if s["status"] == "done" else i + 1}</text>'
            f'<text x="{x}" y="{y + 49}" text-anchor="middle" font-size="14.5" font-weight="700" fill="{T["txt"]}">{esc(s["name"])}</text>'
            f'<text x="{x}" y="{y + 66}" text-anchor="middle" font-size="10.8" fill="{T["dim"]}">{esc(s["note"])}</text>'
            f'<text x="{x}" y="{y - 36}" text-anchor="middle" font-size="9.5" letter-spacing="2" fill="{c}">{s["status"].upper()}</text>'
        )
    out["roadmap"] = shell(800, 368, rm, T, minimal_hdr=("TOPOLOGY // ROADMAP", "TRACEROUTE", T["amb"]), glow_x="50%", glow_y="60%", glow_c=T["amb"])

    # 10. FOOTER (800x142)
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    stamp = f"auto-updated {now_utc}"
    dot_x = 760 - len(stamp) * 7.2 - 14
    ft = (
        f'<text class="sans" x="40" y="54" font-size="32" font-weight="800" fill="{T["txt"]}" letter-spacing="-1">Designed in <tspan fill="url(#hg)">Indore.</tspan></text>'
        f'<text x="40" y="82" font-size="13.5" fill="{T["dim"]}">Every layer matters.</text>'
        f'<rect y="104" width="800" height="38" fill="{T["panel2"]}"/><rect y="104" width="800" height="1" fill="{T["line"]}"/>'
        f'<rect y="104" width="94" height="38" fill="{T["grn"]}"/><text x="47" y="128" text-anchor="middle" font-size="11.5" font-weight="800" fill="{T["inv"]}" letter-spacing="2">NORMAL</text>'
        f'<text x="112" y="128" font-size="12" fill="{T["txt"]}">main</text><text x="156" y="128" font-size="12" fill="{T["dim"]}">·  {esc(USER)}</text>'
        f'<circle cx="{dot_x:.0f}" cy="123" r="4" fill="{T["grn"]}" class="pulse"/><text x="760" y="128" text-anchor="end" font-size="11.8" fill="{T["dim"]}">{stamp}</text>'
    )
    out["footer"] = shell(800, 142, ft, T, glow_x="15%", glow_y="20%", glow_c=T["grn"])

    return out, proj_files, (latest_owner, latest_repo)


# ---------- write dark + light SVGs & Bento README ----------
for folder in (ASSETS, os.path.join(ASSETS, "dark"), os.path.join(ASSETS, "light")):
    for f in os.listdir(folder):
        if f.endswith(".svg"):
            os.remove(os.path.join(folder, f))

proj_files = []
latest_target = (USER, CFG["projects"][0]["repo"])
built_keys = []
for tname, T in THEMES.items():
    out, pfiles, ltarget = build_theme(tname, T)
    proj_files = pfiles
    latest_target = ltarget
    built_keys = list(out.keys())
    for k, v in out.items():
        with open(os.path.join(ASSETS, tname, f"{k}.svg"), "w", encoding="utf-8") as f:
            f.write(v)

ver = str(int(time.time()))


def pic(name, alt, width="100%", href=None):
    tag = (
        f'<picture>'
        f'<source media="(prefers-color-scheme: dark)" srcset="./assets/dark/{name}.svg?v={ver}">'
        f'<source media="(prefers-color-scheme: light)" srcset="./assets/light/{name}.svg?v={ver}">'
        f'<img alt="{esc(alt)}" src="./assets/dark/{name}.svg?v={ver}" width="{width}">'
        f'</picture>'
    )
    return f'<a href="{href}">{tag}</a>' if href else tag


md = [
    f'<p align="center">{pic("hero", f"{CFG["name"]}: {" ".join(CFG["headline"])}")}</p>',
    (
        '<p align="center">'
        f'{pic("dock-site", CFG["website"], "24%", CFG["website"])} '
        f'{pic("dock-main", "Aagam124", "24%", "https://github.com/Aagam124")} '
        f'{pic("dock-alt", USER, "24%", f"https://github.com/{USER}")} '
        f'{pic("dock-now", f"Latest: {latest_target[1]}", "24%", f"https://github.com/{latest_target[0]}/{latest_target[1]}")}'
        '</p>'
    ),
    f'<p align="center">{pic("about", "About", "49.5%")} {pic("radar", "Coding Radar", "49.5%")}</p>',
    f'<p align="center">{pic("pulse", "Shipping Cadence", "49.5%")} {pic("languages", "Daily Drivers", "49.5%")}</p>',
]
for fn, p in proj_files:
    md.append(f'<p align="center">{pic(fn, p["title"], "100%", f"https://github.com/{p["owner"]}/{p["repo"]}")}</p>')
if "activity" in built_keys:
    md.append(
        '<details>\n'
        '<summary><b>▸ Inspect live <code>$ git log --graph --oneline</code> across repositories</b></summary>\n\n'
        f'<p align="center">{pic("activity", "Recent commits")}</p>\n'
        '</details>'
    )
md += [
    f'<p align="center">{pic("roadmap", "Roadmap")}</p>',
    f'<p align="center">{pic("footer", "Designed in Indore")}</p>',
]

with open(os.path.join(ROOT, "README.md"), "w", encoding="utf-8") as f:
    f.write("\n".join(md) + "\n")

print(f"built dark+light ({len(built_keys)} cards each): {', '.join(built_keys)}")
