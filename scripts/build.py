#!/usr/bin/env python3
"""Regenerates a high-craft dual-theme (dark/light) Bento GitHub profile with 3D isometric visuals and live telemetry."""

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
        "bg": "#080C11",
        "panel": "#0F151E",
        "panel2": "#0B1017",
        "line": "#1D2836",
        "txt": "#EBF2F7",
        "dim": "#7B8A99",
        "grn": "#3DFFA2",
        "cya": "#38BDF8",
        "amb": "#FFB547",
        "mag": "#FF5C9E",
        "vio": "#9B7BFF",
        "inv": "#06110B",
        "iso_top": ["#16202C", "#134E3A", "#1C7E57", "#27C07D", "#3DFFA2"],
        "iso_left": ["#101822", "#0E3B2B", "#145D40", "#1C915E", "#29C47B"],
        "iso_right": ["#0B1118", "#09291E", "#0E422D", "#146A44", "#1D945C"],
        "shadow_op": ".5",
    },
    "light": {
        "bg": "#F6F8FB",
        "panel": "#FFFFFF",
        "panel2": "#EEF2F7",
        "line": "#CBD5E1",
        "txt": "#0F172A",
        "dim": "#475569",
        "grn": "#059669",
        "cya": "#0284C7",
        "amb": "#D97706",
        "mag": "#DB2777",
        "vio": "#7C3AED",
        "inv": "#FFFFFF",
        "iso_top": ["#E2E8F0", "#A7F3D0", "#34D399", "#10B981", "#059669"],
        "iso_left": ["#CBD5E1", "#6EE7B7", "#10B981", "#059669", "#047857"],
        "iso_right": ["#94A3B8", "#34D399", "#059669", "#047857", "#065F46"],
        "shadow_op": ".1",
    },
}

LANGCOL = {
    "Python": "#3572A5",
    "JavaScript": "#E5C119",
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
        return {"temp_c": round(cur["temperature_2m"]), "cond": WMO_WEATHER.get(cur.get("weather_code"), "INDORE"), "is_day": bool(cur.get("is_day", 1))}
    except Exception:
        return None


def introspect_pipeline(owner, repo):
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
    if "@react-three" in pkg_all or "three" in pkg_all:
        nodes.append(("CLIENT", "React + 3D"))
    elif "react" in pkg_all and ("typescript" in pkg_all or '"vite"' in pkg_all):
        nodes.append(("CLIENT", "React + Vite"))
    elif "react" in pkg_all:
        nodes.append(("CLIENT", "React UI"))

    if "fastapi" in req_txt:
        nodes.append(("API", "FastAPI"))
    elif "express" in pkg_all:
        nodes.append(("API", "Express REST"))

    if "pandas" in req_txt or "scipy" in req_txt or "scikit" in req_txt:
        nodes.append(("ENGINE", "Pandas · SciPy"))
    elif "jwt" in req_txt or "jsonwebtoken" in pkg_all or "bcryptjs" in pkg_all or "argon2" in req_txt:
        nodes.append(("SECURITY", "JWT + Auth"))
    elif "compression" in pkg_all:
        nodes.append(("PERF", "Gzip + Cache"))

    if "pymongo" in req_txt or "mongoose" in pkg_all or "mongodb" in pkg_all:
        nodes.append(("DATA", "MongoDB"))
    elif has_firebase:
        nodes.append(("HOSTING", "Firebase"))
    elif has_docker:
        nodes.append(("DEPLOY", "Docker/Render"))
    return nodes[:4]


def fetch_commits_atom(owner, repo):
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
        users, repos_map, langs, commits, contrib, latencies = {}, {}, {}, [], {}, []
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
            parsed = []
            try:
                rc, _ = gh(f"/repos/{r['owner']}/{r['name']}/commits?per_page=30")
                for c in rc:
                    lines = (c.get("commit", {}).get("message") or "").strip().splitlines()
                    parsed.append({"sha": c["sha"][:7], "msg": lines[0].strip() if lines else "", "at": c.get("commit", {}).get("author", {}).get("date")})
            except Exception:
                parsed = fetch_commits_atom(r["owner"], r["name"])
            for c in parsed:
                sha, msg, at = c["sha"], c["msg"], c.get("at")
                if not msg or "[skip ci]" in msg or sha in seen_shas:
                    continue
                seen_shas.add(sha)
                if at:
                    hours[datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(IST).hour] += 1
                dna[classify_commit(msg)] += 1
                commits.append({"sha": sha, "repo": r["name"], "owner": r["owner"], "msg": msg, "at": at})

        commits.sort(key=lambda c: c.get("at") or "", reverse=True)
        if not langs and cached.get("langs"):
            langs = cached["langs"]
        if not commits and cached.get("commits"):
            commits, hours, dna = cached["commits"], cached.get("hours", hours), cached.get("dna", dna)

        pipelines = {}
        for p in CFG["projects"]:
            owner = p.get("owner") or USER
            key = f"{owner}/{p['repo']}".lower()
            pipelines[key] = introspect_pipeline(owner, p["repo"]) or (cached.get("pipelines", {}).get(key) or [])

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
        c_map = dict(base.get("contrib") or {})
        for acc in ACCOUNTS:
            for d, lvl in fetch_contributions(acc).items():
                c_map[d] = max(c_map.get(d, 0), lvl)
        if c_map:
            base["contrib"] = dict(sorted(c_map.items()))
        if not base.get("commits"):
            targets = [(r["owner"], r["name"]) for r in base.get("repos", [])[:6]] or [(p.get("owner") or USER, p["repo"]) for p in CFG["projects"]]
            hours = [0] * 24
            dna = {"feat": 0, "fix": 0, "perf": 0, "style": 0, "docs": 0, "other": 0}
            seen, cmts = set(), []
            for owner, rname in targets:
                for c in fetch_commits_atom(owner, rname):
                    sha, msg, at = c["sha"], c["msg"], c.get("at")
                    if not msg or "[skip ci]" in msg or sha in seen:
                        continue
                    seen.add(sha)
                    if at:
                        hours[datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(IST).hour] += 1
                    dna[classify_commit(msg)] += 1
                    cmts.append({"sha": sha, "repo": rname, "owner": owner, "msg": msg, "at": at})
            cmts.sort(key=lambda c: c.get("at") or "", reverse=True)
            if cmts:
                base["commits"], base["hours"], base["dna"], base["total_commits_sampled"] = cmts[:8], hours, dna, sum(dna.values())
        if not base.get("pipelines"):
            base["pipelines"] = {f"{(p.get('owner') or USER)}/{p['repo']}".lower(): introspect_pipeline(p.get("owner") or USER, p["repo"]) for p in CFG["projects"]}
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
@keyframes pulse{{0%,100%{{opacity:.28;transform:scale(1)}}50%{{opacity:.95;transform:scale(1.25)}}}}
.pulse{{animation:pulse 2.2s ease-in-out infinite;transform-box:fill-box;transform-origin:center}}
@keyframes ping{{0%{{opacity:.75;transform:scale(.85)}}100%{{opacity:0;transform:scale(1.7)}}}}
.ping{{animation:ping 2.4s cubic-bezier(0,0,.2,1) infinite;transform-box:fill-box;transform-origin:center}}
@keyframes flow{{to{{stroke-dashoffset:-24}}}}
.flow{{animation:flow 1.1s linear infinite}}
"""


def shell(w, h, body, T, title=None, glow_x="80%", glow_y="20%", glow_c=None, minimal_hdr=None, defs="", crosshairs=False):
    gc = glow_c or T["grn"]
    chrome = ""
    if title:
        chrome = (
            f'<rect width="{w}" height="40" fill="{T["panel2"]}"/>'
            f'<rect y="39" width="{w}" height="1" fill="{T["line"]}"/>'
            f'<circle cx="20" cy="20" r="5" fill="#FF5F57"/>'
            f'<circle cx="37" cy="20" r="5" fill="#FEBC2E"/>'
            f'<circle cx="54" cy="20" r="5" fill="#28C840"/>'
            f'<text x="{w / 2}" y="24" text-anchor="middle" font-size="12" fill="{T["dim"]}">{esc(title)}</text>'
        )
    elif minimal_hdr:
        lh, rh, rc = minimal_hdr
        chrome = (
            f'<rect width="{w}" height="32" fill="{T["panel2"]}"/>'
            f'<rect y="31" width="{w}" height="1" fill="{T["line"]}"/>'
            f'<text x="16" y="20" font-size="10" font-weight="700" letter-spacing="1.6" fill="{T["dim"]}">{esc(lh)}</text>'
            f'<text x="{w - 16}" y="20" text-anchor="end" font-size="10" font-weight="700" letter-spacing="1.2" fill="{rc}">{esc(rh)}</text>'
        )
    ch = ""
    if crosshairs:
        pts_ch = ((14, h - 14), (w - 14, h - 14)) if minimal_hdr else ((14, 14), (w - 14, 14), (14, h - 14), (w - 14, h - 14))
        for cx, cy in pts_ch:
            ch += f'<path d="M{cx - 5} {cy}h10M{cx} {cy - 5}v10" stroke="{T["dim"]}" stroke-width="1" opacity=".45"/>'
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="100%">'
        f'<defs><style>{STYLE}</style>'
        f'<clipPath id="r"><rect width="{w}" height="{h}" rx="14"/></clipPath>'
        f'<pattern id="g" width="24" height="24" patternUnits="userSpaceOnUse">'
        f'<path d="M24 0H0V24" fill="none" stroke="{T["line"]}" stroke-width=".6" opacity=".45"/></pattern>'
        f'<radialGradient id="amb" cx="{glow_x}" cy="{glow_y}" r="60%">'
        f'<stop offset="0" stop-color="{gc}" stop-opacity=".14"/>'
        f'<stop offset="1" stop-color="{T["bg"]}" stop-opacity="0"/></radialGradient>'
        f'<linearGradient id="hg" x1="0" x2="1">'
        f'<stop offset="0" stop-color="{T["grn"]}"/>'
        f'<stop offset=".5" stop-color="{T["cya"]}"/>'
        f'<stop offset="1" stop-color="{T["grn"]}"/></linearGradient>'
        f'{defs}</defs>'
        f'<g clip-path="url(#r)">'
        f'<rect width="{w}" height="{h}" fill="{T["bg"]}"/>'
        f'<rect width="{w}" height="{h}" fill="url(#g)"/>'
        f'<rect width="{w}" height="{h}" fill="url(#amb)"/>'
        f'{chrome}{ch}{body}</g>'
        f'<rect x=".75" y=".75" width="{w - 1.5}" height="{h - 1.5}" rx="14" fill="none" stroke="{T["line"]}" stroke-width="1.5"/>'
        f'</svg>'
    )


def tline(x, y, parts, delay=0, size=14.5):
    t = "".join(f'<tspan fill="{c}">{esc(s)}</tspan>' for s, c in parts)
    return f'<text x="{x}" y="{y}" font-size="{size}" xml:space="preserve">{t}</text>'


def iso_slab(cx, cy, rx, ry, h, top_c, left_c, right_c, stroke_c, opacity=".95"):
    tx, ty = cx, cy - ry
    rxp, ryp = cx + rx, cy
    bx, by = cx, cy + ry
    lxp, lyp = cx - rx, cy
    top = f"{tx},{ty} {rxp},{ryp} {bx},{by} {lxp},{lyp}"
    left = f"{lxp},{lyp} {bx},{by} {bx},{by + h} {lxp},{lyp + h}"
    right = f"{bx},{by} {rxp},{ryp} {rxp},{ryp + h} {bx},{by + h}"
    return (
        f'<polygon points="{left}" fill="{left_c}" stroke="{stroke_c}" stroke-width=".8" opacity="{opacity}"/>'
        f'<polygon points="{right}" fill="{right_c}" stroke="{stroke_c}" stroke-width=".8" opacity="{opacity}"/>'
        f'<polygon points="{top}" fill="{top_c}" stroke="{stroke_c}" stroke-width="1.1" opacity="{opacity}"/>'
    )


def render_pipeline(nodes, x0, y0, nw, ng, T, font_sz=9.8):
    out = ""
    for k, (role, tech) in enumerate(nodes[:4]):
        nx = x0 + k * (nw + ng)
        ncol = [T["cya"], T["grn"], T["vio"], T["amb"]][k % 4]
        if k < len(nodes) - 1:
            ax1, ax2, ay = nx + nw, nx + nw + ng, y0 + 13
            out += f'<line x1="{ax1}" y1="{ay}" x2="{ax2}" y2="{ay}" stroke="{T["line"]}" stroke-width="2"/>'
            out += (
                f'<circle r="2.8" fill="{T["grn"]}">'
                f'<animate attributeName="cx" values="{ax1 + 2};{ax2 - 2}" dur="1.3s" begin="{k * 0.3:.2f}s" repeatCount="indefinite"/>'
                f'<animate attributeName="cy" values="{ay};{ay}" dur="1.3s" repeatCount="indefinite"/></circle>'
            )
        out += (
            f'<rect x="{nx}" y="{y0}" width="{nw}" height="26" rx="6" fill="{T["panel"]}" stroke="{ncol}" stroke-width="1.1"/>'
            f'<text x="{nx + 7}" y="{y0 + 10.5}" font-size="7" letter-spacing=".8" fill="{ncol}">{esc(role)}</text>'
            f'<text x="{nx + 7}" y="{y0 + 21}" font-size="{font_sz}" font-weight="700" fill="{T["txt"]}">{esc(tech[:15])}</text>'
        )
    return out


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

    # 1. HERO (800x504) — 3D ISOMETRIC EXPLODED STACK + SHIMMER TYPOGRAPHY
    h1, h2 = CFG["headline"]
    hero_defs = (
        f'<linearGradient id="shimmer" x1="-100%" y1="0%" x2="200%" y2="0%">'
        f'<stop offset="0%" stop-color="{T["grn"]}"/>'
        f'<stop offset="35%" stop-color="{T["cya"]}"/>'
        f'<stop offset="50%" stop-color="#FFFFFF"/>'
        f'<stop offset="65%" stop-color="{T["cya"]}"/>'
        f'<stop offset="100%" stop-color="{T["grn"]}"/>'
        f'<animate attributeName="x1" values="-100%;100%" dur="5s" repeatCount="indefinite"/>'
        f'<animate attributeName="x2" values="0%;200%" dur="5s" repeatCount="indefinite"/>'
        f'</linearGradient>'
        f'<radialGradient id="isoGlow" cx="50%" cy="50%" r="50%">'
        f'<stop offset="0%" stop-color="{T["cya"]}" stop-opacity=".28"/>'
        f'<stop offset="100%" stop-color="{T["bg"]}" stop-opacity="0"/>'
        f'</radialGradient>'
    )
    pw_pill = max(210, len(telemetry_pill) * 6.0 + 30)
    b = (
        f'<text x="760" y="34" text-anchor="end" font-size="9.5" letter-spacing="1.4" fill="{T["dim"]}" opacity=".7">22.7196° N · 75.8577° E</text>'
        f'<rect x="40" y="54" width="{pw_pill:.0f}" height="24" rx="12" fill="{T["panel"]}" stroke="{T["line"]}"/>'
        f'<circle cx="54" cy="66" r="3.8" fill="{T["grn"]}" class="pulse"/>'
        f'<text x="65" y="70" font-size="10" letter-spacing=".8" fill="{T["dim"]}">{esc(telemetry_pill)}</text>'
    )
    b += f'<text class="sans" x="40" y="142" font-size="66" font-weight="800" fill="{T["txt"]}" letter-spacing="-2.2">{esc(h1)}</text>'
    b += f'<text class="sans" x="40" y="210" font-size="66" font-weight="800" fill="url(#shimmer)" letter-spacing="-2.2">{esc(h2)}</text>'
    b += tline(40, 266, [("$ ", T["grn"]), ("whoami", T["txt"])])
    b += tline(40, 290, [("  " + CFG["name"], T["cya"]), (" · B.Tech CS", T["dim"])])
    b += tline(40, 326, [("$ ", T["grn"]), ("cat focus.txt", T["txt"])])
    b += tline(40, 350, [("  " + CFG["focus"], T["amb"])])
    b += (
        f'<text x="40" y="388" font-size="14.5" xml:space="preserve">'
        f'<tspan fill="{T["grn"]}">$ </tspan><tspan fill="{T["txt"]}">./think --mode layers </tspan>'
        f'<tspan class="cur" fill="{T["grn"]}">█</tspan></text>'
    )
    x = 40
    for t, c in (("AI", T["grn"]), ("NETWORKING", T["cya"]), ("SCALABLE SYSTEMS", T["vio"])):
        w = len(t) * 8.1 + 24
        b += (
            f'<rect x="{x}" y="432" width="{w}" height="28" rx="14" fill="{T["panel"]}" stroke="{c}" stroke-width="1.3"/>'
            f'<text x="{x + w / 2}" y="450" text-anchor="middle" font-size="10.5" font-weight="700" letter-spacing="1.3" fill="{c}">{t}</text>'
        )
        x += w + 10

    IX, IY0 = 560, 128
    b += f'<ellipse cx="{IX}" cy="412" rx="150" ry="62" fill="url(#isoGlow)"/>'
    floor = f"{IX},{350} {IX + 135},{412} {IX},{474} {IX - 135},{412}"
    b += f'<polygon points="{floor}" fill="none" stroke="{T["line"]}" stroke-width="1" stroke-dasharray="4 4"/>'
    b += f'<line x1="{IX}" y1="88" x2="{IX}" y2="412" stroke="{T["cya"]}" stroke-width="1.6" stroke-dasharray="3 5" opacity=".65"/>'

    iso_layers = [
        ("L7", "AI & ML APPS", T["grn"], T["iso_top"][3], T["iso_left"][3], T["iso_right"][3]),
        ("L5", "AUTH & API", T["cya"], T["iso_top"][2], T["iso_left"][2], T["iso_right"][2]),
        ("L4", "TCP / UDP", T["vio"], T["panel"], T["panel2"], T["bg"]),
        ("L3", "IP ROUTING", T["amb"], T["panel"], T["panel2"], T["bg"]),
        ("L1", "FIBER PHY", T["mag"], T["iso_top"][0], T["iso_left"][0], T["iso_right"][0]),
    ]
    for rev_i in range(len(iso_layers) - 1, -1, -1):
        code, lbl, col, tc, lc, rc = iso_layers[rev_i]
        cy_l = IY0 + rev_i * 58
        delay = rev_i * 0.4
        slab = iso_slab(IX, cy_l, 96, 42, 14, tc, lc, rc, col, opacity=".9")
        lx_end = IX + 114
        b += (
            f'<g>'
            f'<animateTransform attributeName="transform" type="translate" values="0 0;0 -4;0 0" dur="4s" begin="{delay}s" repeatCount="indefinite"/>'
            f'{slab}'
            f'<circle cx="{IX}" cy="{cy_l}" r="4.5" fill="{col}"/>'
            f'<line x1="{IX + 92}" y1="{cy_l}" x2="{lx_end}" y2="{cy_l}" stroke="{col}" stroke-width="1.1" opacity=".8"/>'
            f'<circle cx="{lx_end}" cy="{cy_l}" r="2.2" fill="{col}"/>'
            f'<text x="{lx_end + 8}" y="{cy_l - 2}" font-size="10.5" font-weight="700" fill="{col}">{esc(code)}</text>'
            f'<text x="{lx_end + 8}" y="{cy_l + 10}" font-size="9" letter-spacing=".8" fill="{T["txt"]}">{esc(lbl)}</text>'
            f'</g>'
        )

    for p_i, p_col in enumerate((T["amb"], T["grn"])):
        b += (
            f'<circle cx="{IX}" cy="96" r="4.5" fill="{p_col}">'
            f'<animate attributeName="cy" values="96;406;96" dur="4.2s" begin="{p_i * 2.1:.1f}s" repeatCount="indefinite"/>'
            f'<animate attributeName="opacity" values="0;1;1;0" keyTimes="0;.1;.9;1" dur="4.2s" begin="{p_i * 2.1:.1f}s" repeatCount="indefinite"/></circle>'
        )
    out["hero"] = shell(800, 504, b, T, glow_x="72%", glow_y="52%", glow_c=T["cya"], defs=hero_defs, crosshairs=True)

    # 2. COMMAND DOCK PILLS (4 x 192x52)
    latest_repo = repos[0]["name"] if repos else CFG["projects"][0]["repo"]
    latest_owner = repos[0]["owner"] if repos else USER
    latest_short = latest_repo if len(latest_repo) <= 13 else latest_repo[:12].rstrip("-_") + "…"
    dock_specs = [
        ("dock-site", "WEBSITE", CFG["website"].replace("https://", "") + " ↗", T["grn"]),
        ("dock-main", "PRIMARY", "@Aagam124 ↗", T["cya"]),
        ("dock-alt", "PROFILE", f"@{USER} ↗", T["vio"]),
        ("dock-now", "NOW BUILDING", f"● {latest_short}", T["amb"]),
    ]
    for fn, tag, val, col in dock_specs:
        db = (
            f'<rect x="10" y="13" width="3.5" height="24" rx="1.7" fill="{col}"/>'
            f'<circle cx="176" cy="14" r="3" fill="{col}" class="pulse"/>'
            f'<text x="22" y="21" font-size="8.5" letter-spacing="1.4" fill="{T["dim"]}">{esc(tag)}</text>'
            f'<text x="22" y="38" font-size="12" font-weight="700" fill="{col}">{esc(val)}</text>'
        )
        out[fn] = shell(192, 52, db, T, glow_x="90%", glow_y="30%", glow_c=col)

    # 3. ABOUT BENTO CARD (396x380)
    ab = ""
    rows = [
        ("name", f'"{CFG["name"]}"', T["amb"]),
        ("focus", '"AI · Net · Scale"', T["grn"]),
        ("study", f'"{CFG["studying"]["name"]} · Apr 2027"', T["amb"]),
        ("shipped", f'{len(CFG["projects"])}', T["mag"]),
        ("based", f'"{CFG["location"]}"', T["amb"]),
        ("edu", '"B.Tech CS @ MediCaps"', T["amb"]),
    ]
    ab += f'<text x="22" y="60" font-size="11.5" fill="{T["dim"]}">{{</text>'
    for i, (k, v, c) in enumerate(rows):
        y = 83 + i * 24
        ab += (
            f'<text x="22" y="{y}" font-size="11.5" xml:space="preserve">'
            f'<tspan fill="{T["cya"]}">  "{k}"</tspan><tspan fill="{T["dim"]}">: </tspan>'
            f'<tspan fill="{c}">{esc(v)}</tspan><tspan fill="{T["dim"]}">{"," if i < len(rows) - 1 else ""}</tspan></text>'
        )
    ab += f'<text x="22" y="228" font-size="11.5" fill="{T["dim"]}">}}</text>'
    for j, ln in enumerate(wrap("// " + CFG["bio"], 46)[:2]):
        ab += f'<text x="22" y="{252 + j * 15}" font-size="10.2" fill="{T["dim"]}">{esc(ln)}</text>'

    kpis = [
        ("REPOS", str(U.get("public_repos") or len(repos)), T["grn"]),
        ("ACTIVE DAYS", str(active_days), T["vio"]),
        ("FOLLOWERS", str(U.get("followers") or 0), T["cya"]),
        ("COMMITS", str(D.get("total_commits_sampled") or len(D["commits"])), T["amb"]),
    ]
    for idx, (lbl, val, col) in enumerate(kpis):
        kx = 20 + (idx % 2) * 182
        ky = 286 + (idx // 2) * 42
        ab += (
            f'<rect x="{kx}" y="{ky}" width="174" height="36" rx="8" fill="{T["panel"]}" stroke="{T["line"]}"/>'
            f'<rect x="{kx}" y="{ky}" width="3.5" height="36" rx="1.7" fill="{col}"/>'
            f'<text x="{kx + 12}" y="{ky + 22}" font-size="9.5" letter-spacing="1" fill="{T["dim"]}">{lbl}</text>'
            f'<text class="sans" x="{kx + 162}" y="{ky + 25}" text-anchor="end" font-size="18" font-weight="800" fill="{col}">{val}</text>'
        )
    out["about"] = shell(396, 380, ab, T, minimal_hdr=("ABOUT.JSON", "● LIVE", T["grn"]), glow_x="85%", glow_y="85%", glow_c=T["grn"], crosshairs=True)

    # 4. MISSION-CONTROL SONAR CODING RADAR (396x380)
    hours = D.get("hours") or [0] * 24
    max_h = max(hours) or 1
    cx, cy, R = 198, 156, 76
    best_s, best_sum = 0, -1
    for h0 in range(24):
        s4 = sum(hours[(h0 + k) % 24] for k in range(4))
        if s4 > best_sum:
            best_sum, best_s = s4, h0
    peak_lbl = f"PEAK {best_s:02d}H–{(best_s + 4) % 24:02d}H IST"

    radar_defs = (
        f'<linearGradient id="sweepG" x1="0%" y1="0%" x2="100%" y2="100%">'
        f'<stop offset="0%" stop-color="{T["grn"]}" stop-opacity=".35"/>'
        f'<stop offset="100%" stop-color="{T["grn"]}" stop-opacity="0"/></linearGradient>'
        f'<radialGradient id="polyG" cx="50%" cy="50%" r="55%">'
        f'<stop offset="0%" stop-color="{T["cya"]}" stop-opacity=".15"/>'
        f'<stop offset="100%" stop-color="{T["grn"]}" stop-opacity=".42"/></radialGradient>'
    )
    rb = ""
    for deg in range(0, 360, 15):
        a = math.radians(deg - 90)
        r1 = R + (4 if deg % 90 == 0 else 2)
        rb += f'<line x1="{cx + R * math.cos(a):.1f}" y1="{cy + R * math.sin(a):.1f}" x2="{cx + r1 * math.cos(a):.1f}" y2="{cy + r1 * math.sin(a):.1f}" stroke="{T["dim"]}" stroke-width="1" opacity=".6"/>'
    for rad in (25, 50, R):
        rb += f'<circle cx="{cx}" cy="{cy}" r="{rad}" fill="none" stroke="{T["line"]}" stroke-width="1" stroke-dasharray="3 4"/>'
    for h_idx in range(24):
        ang = math.radians(h_idx * 15 - 90)
        rb += f'<line x1="{cx}" y1="{cy}" x2="{cx + R * math.cos(ang):.1f}" y2="{cy + R * math.sin(ang):.1f}" stroke="{T["line"]}" stroke-width=".6" opacity=".6"/>'

    pts = []
    for h_idx in range(24):
        ang = math.radians(h_idx * 15 - 90)
        mag = 12 + (R - 12) * (hours[h_idx] / max_h)
        px, py = cx + mag * math.cos(ang), cy + mag * math.sin(ang)
        pts.append(f"{px:.1f},{py:.1f}")
        if hours[h_idx] >= max_h * 0.65 and hours[h_idx] > 0:
            rb += f'<circle cx="{px:.1f}" cy="{py:.1f}" r="5.5" fill="{T["grn"]}" opacity=".25" class="pulse"/>'
        if hours[h_idx] > 0:
            rb += f'<circle cx="{px:.1f}" cy="{py:.1f}" r="2.6" fill="{T["cya"]}"/>'

    rb += f'<polygon points="{" ".join(pts)}" fill="url(#polyG)" stroke="{T["grn"]}" stroke-width="1.8"/>'
    wx1, wy1 = cx, cy - R
    ang_w = math.radians(45 - 90)
    wx2, wy2 = cx + R * math.cos(ang_w), cy + R * math.sin(ang_w)
    rb += (
        f'<g><animateTransform attributeName="transform" type="rotate" from="0 {cx} {cy}" to="360 {cx} {cy}" dur="8s" repeatCount="indefinite"/>'
        f'<path d="M {cx} {cy} L {wx1} {wy1} A {R} {R} 0 0 1 {wx2:.1f} {wy2:.1f} Z" fill="url(#sweepG)"/>'
        f'<line x1="{cx}" y1="{cy}" x2="{wx2:.1f}" y2="{wy2:.1f}" stroke="{T["grn"]}" stroke-width="1.5" opacity=".9"/></g>'
        f'<circle cx="{cx}" cy="{cy}" r="3.5" fill="{T["grn"]}"/>'
    )
    rb += (
        f'<text x="{cx}" y="{cy - R - 10}" text-anchor="middle" font-size="9.5" font-weight="700" fill="{T["dim"]}">00h</text>'
        f'<text x="{cx + R + 11}" y="{cy + 3.5}" text-anchor="start" font-size="9.5" font-weight="700" fill="{T["dim"]}">06h</text>'
        f'<text x="{cx}" y="{cy + R + 17}" text-anchor="middle" font-size="9.5" font-weight="700" fill="{T["dim"]}">12h</text>'
        f'<text x="{cx - R - 11}" y="{cy + 3.5}" text-anchor="end" font-size="9.5" font-weight="700" fill="{T["dim"]}">18h</text>'
    )
    dna = D.get("dna") or {"feat": 1}
    dna_tot = sum(dna.values()) or 1
    dna_cols = [("feat", T["grn"]), ("fix", T["mag"]), ("perf", T["cya"]), ("style", T["vio"]), ("docs", T["amb"]), ("other", T["dim"])]
    rb += f'<text x="22" y="282" font-size="9.2" letter-spacing="1.4" fill="{T["dim"]}">COMMIT DNA (CONVENTIONAL DISTRIBUTION)</text>'
    dx, dw = 22, 352
    for key, col in dna_cols:
        cnt = dna.get(key, 0)
        if cnt <= 0:
            continue
        w = max(4, dw * cnt / dna_tot)
        rb += f'<rect x="{dx:.1f}" y="292" width="{max(2, w - 2):.1f}" height="11" rx="3" fill="{col}"/>'
        dx += w
    lx, ly = 22, 326
    for key, col in dna_cols:
        cnt = dna.get(key, 0)
        if cnt <= 0:
            continue
        tag = f"{key} {round(100 * cnt / dna_tot)}%"
        if lx + len(tag) * 6.5 + 16 > 378:
            lx, ly = 22, ly + 18
        rb += f'<circle cx="{lx + 4}" cy="{ly - 3.5}" r="3.4" fill="{col}"/><text x="{lx + 12}" y="{ly}" font-size="10" fill="{T["txt"]}">{tag}</text>'
        lx += len(tag) * 6.5 + 18
    out["radar"] = shell(396, 380, rb, T, minimal_hdr=("CODING SONAR // IST", peak_lbl, T["amb"]), glow_x="50%", glow_y="45%", glow_c=T["cya"], defs=radar_defs, crosshairs=True)

    # 5. PRECISION CONTRIBUTION PULSE + VELOCITY SPARKLINE (800x316)
    pb = ""
    WEEKS = 30
    pulse_defs = (
        f'<linearGradient id="sparkFill" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0%" stop-color="{T["cya"]}" stop-opacity=".32"/>'
        f'<stop offset="100%" stop-color="{T["cya"]}" stop-opacity="0"/></linearGradient>'
    )
    if contrib_map:
        dates = sorted(contrib_map.keys())
        last_dt = datetime.strptime(dates[-1], "%Y-%m-%d").date()
        end_dow = (last_dt.weekday() + 1) % 7
        total_cells = (WEEKS - 1) * 7 + (end_dow + 1)
        start_dt = last_dt - timedelta(days=total_cells - 1)

        cur_streak = 0
        for d in reversed(dates):
            if contrib_map[d] > 0:
                cur_streak += 1
            elif d == dates[-1]:
                continue
            else:
                break
        best_streak, run = 0, 0
        for d in dates:
            if contrib_map[d] > 0:
                run += 1
                best_streak = max(best_streak, run)
            else:
                run = 0

        pb += f'<text x="36" y="64" font-size="11" letter-spacing="1.6" font-weight="700" fill="{T["grn"]}">$ git pulse --weeks {WEEKS}</text>'
        pb += f'<text class="sans" x="36" y="102" font-size="32" font-weight="800" fill="{T["txt"]}" letter-spacing="-1">Shipping <tspan fill="url(#hg)">cadence.</tspan></text>'

        pills = [(f"ACTIVE {active_days}D", T["grn"]), (f"STREAK {cur_streak}D", T["amb"]), (f"BEST {best_streak}D", T["cya"])]
        px = 764
        for txt, col in reversed(pills):
            pw = len(txt) * 7.1 + 20
            px -= pw
            pb += (
                f'<rect x="{px:.0f}" y="72" width="{pw:.0f}" height="24" rx="12" fill="{T["panel"]}" stroke="{col}" stroke-width="1.2"/>'
                f'<text x="{px + pw / 2:.0f}" y="88" text-anchor="middle" font-size="10" font-weight="700" fill="{col}">{txt}</text>'
            )
            px -= 8

        # Clean 30-week heatmap grid on the left (x=54..558, y=134..250) + Weekly Velocity Sparkline panel on the right (x=578..764)
        CELL, GAP = 13, 3.8
        STEP = CELL + GAP
        GX, GY = 54, 142
        MONTHS = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        last_m = None
        weekly = [0] * WEEKS
        for idx in range(total_cells):
            cur_d = start_dt + timedelta(days=idx)
            ci, ri = idx // 7, idx % 7
            cx_c, cy_c = GX + ci * STEP, GY + ri * STEP
            if ri == 0 and cur_d.month != last_m and ci < WEEKS - 1:
                last_m = cur_d.month
                pb += f'<text x="{cx_c:.1f}" y="{GY - 9}" font-size="9.5" fill="{T["dim"]}">{MONTHS[cur_d.month]}</text>'
            lvl = min(4, max(0, contrib_map.get(cur_d.isoformat(), 0)))
            weekly[min(WEEKS - 1, ci)] += lvl
            fill = T["iso_top"][lvl]
            stroke = T["line"] if lvl == 0 else fill
            anim = ""
            if lvl >= 3:
                anim = f'<animate attributeName="opacity" values=".68;1;.68" dur="{2.1 + (idx % 4) * 0.35:.2f}s" repeatCount="indefinite"/>'
            pb += f'<rect x="{cx_c:.1f}" y="{cy_c:.1f}" width="{CELL}" height="{CELL}" rx="3.2" fill="{fill}" stroke="{stroke}" stroke-width=".7">{anim}</rect>'

        for r_lbl, r_idx in (("M", 1), ("W", 3), ("F", 5)):
            pb += f'<text x="36" y="{GY + r_idx * STEP + 10:.1f}" font-size="9.5" fill="{T["dim"]}">{r_lbl}</text>'

        # Right mini telemetry card: Weekly Velocity Sparkline
        VX, VY, VW, VH = 582, 128, 184, 130
        pb += f'<rect x="{VX}" y="{VY}" width="{VW}" height="{VH}" rx="10" fill="{T["panel2"]}" stroke="{T["line"]}"/>'
        pb += f'<text x="{VX + 14}" y="{VY + 20}" font-size="9" letter-spacing="1.2" fill="{T["dim"]}">WEEKLY VELOCITY</text>'
        pb += f'<text x="{VX + 14}" y="{VY + 36}" font-size="11" font-weight="700" fill="{T["cya"]}">{sum(weekly[-4:])} pts / 4w</text>'
        w_max = max(weekly) or 1
        pts_sp = []
        for i, wv in enumerate(weekly):
            sx = VX + 14 + i * ((VW - 28) / max(1, WEEKS - 1))
            sy = VY + VH - 18 - 54 * (wv / w_max)
            pts_sp.append((sx, sy))
        poly_line = " ".join(f"{sx:.1f},{sy:.1f}" for sx, sy in pts_sp)
        area_line = f"{pts_sp[0][0]:.1f},{VY + VH - 18} " + poly_line + f" {pts_sp[-1][0]:.1f},{VY + VH - 18}"
        pb += f'<polygon points="{area_line}" fill="url(#sparkFill)"/>'
        pb += f'<polyline points="{poly_line}" fill="none" stroke="{T["cya"]}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
        pb += f'<circle cx="{pts_sp[-1][0]:.1f}" cy="{pts_sp[-1][1]:.1f}" r="3.5" fill="{T["grn"]}" class="pulse"/>'

        pb += f'<text x="36" y="294" font-size="10" fill="{T["dim"]}">combined daily activity across {" + ".join(ACCOUNTS)}</text>'
        lx = 626
        pb += f'<text x="{lx - 6}" y="294" text-anchor="end" font-size="10" fill="{T["dim"]}">Less</text>'
        for k, lc in enumerate(T["iso_top"]):
            pb += f'<rect x="{lx + k * 16}" y="284" width="11" height="11" rx="2.5" fill="{lc}" stroke="{T["line"] if k == 0 else lc}" stroke-width=".6"/>'
        pb += f'<text x="{lx + 5 * 16 + 4}" y="294" font-size="10" fill="{T["dim"]}">More</text>'
    out["pulse"] = shell(800, 316, pb, T, minimal_hdr=("TELEMETRY // ACTIVITY PULSE", f"{WEEKS} WEEKS LIVE", T["grn"]), glow_x="22%", glow_y="70%", glow_c=T["grn"], defs=pulse_defs, crosshairs=True)

    # 6. LANGUAGES WIDE SPECTRUM BAR (800x208)
    L = D["langs"] or CFG["fallback_languages"]
    is_bytes = bool(D["langs"])
    tot = sum(L.values()) or 1
    top = sorted(L.items(), key=lambda kv: -kv[1])[:6]
    lb = ""
    x, W = 32, 736
    for i, (k, v) in enumerate(top):
        w = max(6, W * v / tot)
        c = LANGCOL.get(k, [T["grn"], T["cya"], T["vio"], T["amb"], T["mag"]][i % 5])
        lb += f'<rect x="{x:.1f}" y="52" width="{max(3, w - 3):.1f}" height="14" rx="4" fill="{c}"/>'
        x += w
    for i, (k, v) in enumerate(top):
        c = LANGCOL.get(k, [T["grn"], T["cya"], T["vio"], T["amb"], T["mag"]][i % 5])
        col_i, row_i = i % 2, i // 2
        bx = 32 + col_i * 378
        by = 100 + row_i * 34
        pct = 100 * v / tot
        bw = max(10, 145 * pct / 100)
        lb += f'<circle cx="{bx + 5}" cy="{by - 4}" r="4.8" fill="{c}"/><text x="{bx + 17}" y="{by}" font-size="12" font-weight="700" fill="{T["txt"]}">{esc(k[:12])}</text>'
        lb += f'<rect x="{bx + 114}" y="{by - 10}" width="145" height="10" rx="5" fill="{T["panel"]}" stroke="{T["line"]}"/>'
        lb += (
            f'<rect x="{bx + 114}" y="{by - 10}" width="{bw:.0f}" height="10" rx="5" fill="{c}">'
            f'<animate attributeName="width" from="10" to="{bw:.0f}" dur="1s" begin="{i * 0.1:.2f}s" calcMode="spline" keyTimes="0;1" keySplines=".2 .8 .2 1"/></rect>'
        )
        if is_bytes:
            lb += f'<text x="{bx + 314}" y="{by}" text-anchor="end" font-size="10" fill="{T["dim"]}">{fmt_bytes(v)}</text>'
        lb += f'<text x="{bx + 358}" y="{by}" text-anchor="end" font-size="11.5" font-weight="700" fill="{c}">{pct:.1f}%</text>'
    lb += f'<text x="32" y="194" font-size="9.8" fill="{T["dim"]}">aggregated code volume across {len(repos) or len(CFG["projects"])} public repositories</text>'
    out["languages"] = shell(800, 208, lb, T, minimal_hdr=("DAILY DRIVERS // CODEBASE", "BYTES + SHARE", T["vio"]), glow_x="20%", glow_y="20%", glow_c=T["vio"])

    # 7. BESPOKE PROJECTS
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
        nodes = D.get("pipelines", {}).get(f"{owner}/{p['repo']}".lower()) or []
        chips = [(f"● {lang}", lc), (f"★ {r.get('stargazers_count', 0)}", T["amb"]), (f"⑂ {r.get('forks_count', 0)}", T["vio"]), (f"{'●' if fresh else '○'} {ago(pushed)}", cc)]

        if i == 0:
            b = f'<text x="32" y="64" font-size="11" letter-spacing="1.2" fill="{T["cya"]}">{esc(p.get("stack", ""))}</text>'
            b += f'<text class="sans" x="32" y="106" font-size="38" font-weight="800" fill="{T["txt"]}" letter-spacing="-1.2">{esc(p["title"])}</text>'
            for j, ln in enumerate(wrap(p.get("tagline") or r.get("description") or "", 42)[:2]):
                b += f'<text x="32" y="{130 + j * 18}" font-size="12.5" fill="{T["dim"]}">{esc(ln)}</text>'
            xc = 32
            for t, c in chips:
                w = len(t) * 6.7 + 14
                b += f'<rect x="{xc}" y="168" width="{w:.0f}" height="21" rx="10.5" fill="{T["panel"]}" stroke="{c}" stroke-width="1.1"/><text x="{xc + w / 2:.0f}" y="182" text-anchor="middle" font-size="10" fill="{c}">{esc(t)}</text>'
                xc += w + 6
            if nodes:
                b += f'<rect x="32" y="206" width="430" height="58" rx="9" fill="{T["panel2"]}" stroke="{T["line"]}"/>'
                b += f'<text x="42" y="221" font-size="8.2" letter-spacing="1.2" fill="{T["dim"]}">AUTO-INTROSPECTED PIPELINE</text>'
                b += render_pipeline(nodes, 42, 229, 88, 18, T)

            SX, SY, SW, SH = 486, 52, 286, 212
            b += f'<rect x="{SX}" y="{SY}" width="{SW}" height="{SH}" rx="10" fill="{T["panel2"]}" stroke="{T["line"]}"/>'
            b += f'<text x="{SX + 14}" y="{SY + 20}" font-size="9" letter-spacing="1.2" fill="{T["dim"]}">DATA-QUALITY SCANNER // LIVE</text>'
            b += f'<text x="{SX + SW - 14}" y="{SY + 20}" text-anchor="end" font-size="9" font-weight="700" fill="{T["grn"]}">98.4% READY</text>'
            risk_cells = {(1, 2), (2, 4), (3, 1), (4, 5)}
            for rr in range(6):
                for cc_i in range(7):
                    gx, gy = SX + 18 + cc_i * 36, SY + 38 + rr * 24
                    is_risk = (rr, cc_i) in risk_cells
                    col_c = T["amb"] if is_risk else T["grn"]
                    b += f'<rect x="{gx}" y="{gy}" width="28" height="14" rx="3" fill="{col_c}" opacity="{".75" if is_risk else ".24"}"/>'
                    if is_risk:
                        b += f'<rect x="{gx}" y="{gy}" width="28" height="14" rx="3" fill="none" stroke="{T["mag"]}" stroke-width="1.2" class="pulse"/>'
            b += (
                f'<line x1="{SX + 16}" y1="{SY + 32}" x2="{SX + 16}" y2="{SY + SH - 14}" stroke="{T["cya"]}" stroke-width="2.2" opacity=".9">'
                f'<animate attributeName="x1" values="{SX + 16};{SX + SW - 16};{SX + 16}" dur="4s" repeatCount="indefinite"/>'
                f'<animate attributeName="x2" values="{SX + 16};{SX + SW - 16};{SX + 16}" dur="4s" repeatCount="indefinite"/></line>'
            )
            out["project-1"] = shell(800, 284, b, T, minimal_hdr=(f"FLAGSHIP 01 // {owner}/{p['repo']}", "OPEN REPO →", T["grn"]), glow_x="80%", glow_y="50%", glow_c=lc, crosshairs=True)
            proj_files.append(("project-1", {**p, "owner": owner}))

        elif i == 1:
            b = f'<text x="20" y="56" font-size="10.5" letter-spacing="1" fill="{T["cya"]}">{esc(p.get("stack", ""))}</text>'
            b += f'<text class="sans" x="20" y="90" font-size="30" font-weight="800" fill="{T["txt"]}" letter-spacing="-1">{esc(p["title"])}</text>'
            for j, ln in enumerate(wrap(p.get("tagline") or "", 44)[:2]):
                b += f'<text x="20" y="{112 + j * 16}" font-size="11.5" fill="{T["dim"]}">{esc(ln)}</text>'

            SX, SY = 20, 148
            b += f'<rect x="{SX}" y="{SY}" width="356" height="106" rx="10" fill="{T["panel2"]}" stroke="{T["line"]}"/>'
            b += f'<path d="M {SX + 60} {SY + 18} Q {SX + 178} {SY + 6} {SX + 296} {SY + 18}" fill="none" stroke="{T["cya"]}" stroke-width="2.5"/>'
            b += f'<text x="{SX + 178}" y="{SY + 28}" text-anchor="middle" font-size="7.5" letter-spacing="2" fill="{T["cya"]}">IMAX SCREEN</text>'
            taken = {(0, 2), (0, 3), (1, 1), (1, 4), (1, 5), (2, 3), (2, 4)}
            selected = {(1, 2), (1, 3)}
            for r_s in range(3):
                for c_s in range(8):
                    stx = SX + 46 + c_s * 34 + (10 if c_s >= 4 else 0)
                    sty = SY + 40 + r_s * 19
                    if (r_s, c_s) in selected:
                        b += f'<rect x="{stx}" y="{sty}" width="20" height="12" rx="3" fill="{T["grn"]}" class="pulse"/>'
                    elif (r_s, c_s) in taken:
                        b += f'<rect x="{stx}" y="{sty}" width="20" height="12" rx="3" fill="{T["amb"]}" opacity=".5"/>'
                    else:
                        b += f'<rect x="{stx}" y="{sty}" width="20" height="12" rx="3" fill="{T["panel"]}" stroke="{T["line"]}"/>'

            xc = 20
            for t, c in chips[:3]:
                w = len(t) * 6.5 + 14
                b += f'<rect x="{xc}" y="266" width="{w:.0f}" height="20" rx="10" fill="{T["panel"]}" stroke="{c}" stroke-width="1"/><text x="{xc + w / 2:.0f}" y="279.5" text-anchor="middle" font-size="9.5" fill="{c}">{esc(t)}</text>'
                xc += w + 6
            if nodes:
                b += render_pipeline(nodes, 19, 298, 82, 10, T, font_sz=8.6)
            out["project-2"] = shell(396, 344, b, T, minimal_hdr=(f"02 // {owner}/{p['title']}", "OPEN →", T["grn"]), glow_x="50%", glow_y="55%", glow_c=T["amb"])
            proj_files.append(("project-2", {**p, "owner": owner}))

        else:
            b = f'<text x="20" y="56" font-size="10.5" letter-spacing="1" fill="{T["cya"]}">{esc(p.get("stack", ""))}</text>'
            b += f'<text class="sans" x="20" y="90" font-size="30" font-weight="800" fill="{T["txt"]}" letter-spacing="-1">{esc(p["title"])}</text>'
            for j, ln in enumerate(wrap(p.get("tagline") or "", 44)[:2]):
                b += f'<text x="20" y="{112 + j * 16}" font-size="11.5" fill="{T["dim"]}">{esc(ln)}</text>'

            GX, GY = 20, 148
            b += f'<rect x="{GX}" y="{GY}" width="356" height="106" rx="10" fill="{T["panel2"]}" stroke="{T["line"]}"/>'
            g_nodes = [
                (GX + 62, GY + 54, "SKILLS", T["grn"]),
                (GX + 150, GY + 28, "3D UI", T["cya"]),
                (GX + 156, GY + 80, "GIGS", T["amb"]),
                (GX + 244, GY + 34, "PEERS", T["vio"]),
                (GX + 298, GY + 66, "PORTFOLIO", T["mag"]),
            ]
            edges = [(0, 1), (0, 2), (1, 3), (2, 3), (1, 2), (3, 4), (2, 4)]
            for idx_e, (a_i, b_i) in enumerate(edges):
                x1, y1, _, _ = g_nodes[a_i]
                x2, y2, _, _ = g_nodes[b_i]
                b += f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{T["line"]}" stroke-width="1.5"/>'
                if idx_e % 2 == 0:
                    b += (
                        f'<circle r="2.4" fill="{T["cya"]}">'
                        f'<animate attributeName="cx" values="{x1};{x2}" dur="2s" begin="{idx_e * 0.4:.1f}s" repeatCount="indefinite"/>'
                        f'<animate attributeName="cy" values="{y1};{y2}" dur="2s" begin="{idx_e * 0.4:.1f}s" repeatCount="indefinite"/></circle>'
                    )
            for nx, ny, nlbl, ncol in g_nodes:
                b += f'<circle cx="{nx}" cy="{ny}" r="11" fill="{T["panel"]}" stroke="{ncol}" stroke-width="1.6"/>'
                b += f'<circle cx="{nx}" cy="{ny}" r="3.2" fill="{ncol}" class="pulse"/>'
                b += f'<text x="{nx}" y="{ny + 20}" text-anchor="middle" font-size="7.2" font-weight="700" fill="{T["dim"]}">{nlbl}</text>'

            xc = 20
            for t, c in chips[:3]:
                w = len(t) * 6.5 + 14
                b += f'<rect x="{xc}" y="266" width="{w:.0f}" height="20" rx="10" fill="{T["panel"]}" stroke="{c}" stroke-width="1"/><text x="{xc + w / 2:.0f}" y="279.5" text-anchor="middle" font-size="9.5" fill="{c}">{esc(t)}</text>'
                xc += w + 6
            if nodes:
                b += render_pipeline(nodes, 19, 298, 82, 10, T, font_sz=8.6)
            out["project-3"] = shell(396, 344, b, T, minimal_hdr=(f"03 // {owner}/{p['title']}", "OPEN →", T["grn"]), glow_x="50%", glow_y="55%", glow_c=T["vio"])
            proj_files.append(("project-3", {**p, "owner": owner}))

    # 8. ACTIVITY DRAWER SVG (800xheight)
    if D["commits"]:
        cmts = D["commits"][:6]
        ab2 = f'<text x="36" y="72" font-size="11.5" font-weight="700" letter-spacing="1.6" fill="{T["grn"]}">$ git log --graph --oneline --all</text>'
        y_top, y_bot = 110, 110 + (len(cmts) - 1) * 32
        if len(cmts) > 1:
            ab2 += f'<line x1="44" y1="{y_top}" x2="44" y2="{y_bot}" stroke="{T["line"]}" stroke-width="2"/>'
            ab2 += f'<line class="flow" x1="44" y1="{y_top}" x2="44" y2="{y_bot}" stroke="{T["grn"]}" stroke-width="1.5" stroke-dasharray="4 10" opacity=".65"/>'
        for i, c in enumerate(cmts):
            y = 110 + i * 32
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
        out["activity"] = shell(800, 132 + len(cmts) * 32, ab2, T, title="~/git — recent commits", glow_x="12%", glow_y="35%", glow_c=T["grn"])

    # 9. ROADMAP (800x360)
    R = CFG["roadmap"]
    n = len(R)
    xs = [115 + i * (570 / max(1, n - 1)) for i in range(n)]
    ys = [206, 264, 206, 264][:n]
    rm = f'<text x="40" y="64" font-size="11" letter-spacing="1.6" font-weight="700" fill="{T["grn"]}">$ traceroute future.dev</text>'
    rm += f'<text class="sans" x="40" y="110" font-size="36" font-weight="800" fill="{T["txt"]}" letter-spacing="-1">Up <tspan fill="url(#hg)">next.</tspan></text>'
    for i in range(n - 1):
        mx = (xs[i] + xs[i + 1]) / 2
        seg = f"M {xs[i]} {ys[i]} C {mx} {ys[i]}, {mx} {ys[i + 1]}, {xs[i + 1]} {ys[i + 1]}"
        rm += (
            f'<path d="{seg}" fill="none" stroke="{T["line"]}" stroke-width="3.2"/>'
            f'<path class="flow" d="{seg}" fill="none" stroke="{T["cya"]}" stroke-width="2" stroke-dasharray="6 18" opacity=".85"/>'
            f'<text x="{mx}" y="{(ys[i] + ys[i + 1]) / 2 - 14}" text-anchor="middle" font-size="10" fill="{T["dim"]}">hop {i + 1}</text>'
        )
    if n > 1:
        full_path = f"M {xs[0]} {ys[0]} " + " ".join(
            f"C {(xs[i] + xs[i + 1]) / 2} {ys[i]}, {(xs[i] + xs[i + 1]) / 2} {ys[i + 1]}, {xs[i + 1]} {ys[i + 1]}"
            for i in range(n - 1)
        )
        rm += f'<circle r="4.8" fill="{T["grn"]}"><animateMotion dur="4.2s" repeatCount="indefinite" path="{full_path}"/></circle>'

    SC = {"done": T["grn"], "active": T["amb"], "next": T["dim"]}
    for i, s in enumerate(R):
        c = SC.get(s["status"], T["dim"])
        x, y = xs[i], ys[i]
        if s["status"] == "active":
            rm += (
                f'<circle cx="{x}" cy="{y}" r="31" fill="none" stroke="{c}" stroke-width="1.2" stroke-dasharray="5 5" opacity=".7">'
                f'<animateTransform attributeName="transform" type="rotate" from="0 {x} {y}" to="360 {x} {y}" dur="12s" repeatCount="indefinite"/></circle>'
                f'<circle cx="{x}" cy="{y}" r="25" fill="none" stroke="{c}" stroke-width="1.5" class="ping"/>'
            )
        rm += (
            f'<circle cx="{x}" cy="{y}" r="23" fill="{T["panel"]}" stroke="{c}" stroke-width="2.8"/>'
            f'<text class="sans" x="{x}" y="{y + 6}" text-anchor="middle" font-size="15.5" font-weight="800" fill="{c}">{"✓" if s["status"] == "done" else i + 1}</text>'
            f'<text x="{x}" y="{y + 49}" text-anchor="middle" font-size="14.5" font-weight="700" fill="{T["txt"]}">{esc(s["name"])}</text>'
            f'<text x="{x}" y="{y + 66}" text-anchor="middle" font-size="10.8" fill="{T["dim"]}">{esc(s["note"])}</text>'
            f'<text x="{x}" y="{y - 38}" text-anchor="middle" font-size="9.5" letter-spacing="2" fill="{c}">{s["status"].upper()}</text>'
        )
    out["roadmap"] = shell(800, 360, rm, T, minimal_hdr=("TOPOLOGY // ROADMAP", "TRACEROUTE", T["amb"]), glow_x="50%", glow_y="60%", glow_c=T["amb"], crosshairs=True)

    # 10. FOOTER (800x140)
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    stamp = f"auto-updated {now_utc}"
    dot_x = 760 - len(stamp) * 7.2 - 14
    ft = (
        f'<text class="sans" x="40" y="52" font-size="32" font-weight="800" fill="{T["txt"]}" letter-spacing="-1">Designed in <tspan fill="url(#hg)">Indore.</tspan></text>'
        f'<text x="40" y="80" font-size="13.5" fill="{T["dim"]}">Every layer matters.</text>'
        f'<rect y="102" width="800" height="38" fill="{T["panel2"]}"/><rect y="102" width="800" height="1" fill="{T["line"]}"/>'
        f'<rect y="102" width="94" height="38" fill="{T["grn"]}"/><text x="47" y="126" text-anchor="middle" font-size="11.5" font-weight="800" fill="{T["inv"]}" letter-spacing="2">NORMAL</text>'
        f'<text x="112" y="126" font-size="12" fill="{T["txt"]}">main</text><text x="156" y="126" font-size="12" fill="{T["dim"]}">·  {esc(USER)}</text>'
        f'<circle cx="{dot_x:.0f}" cy="121" r="4" fill="{T["grn"]}" class="pulse"/><text x="760" y="126" text-anchor="end" font-size="11.8" fill="{T["dim"]}">{stamp}</text>'
    )
    out["footer"] = shell(800, 140, ft, T, glow_x="15%", glow_y="20%", glow_c=T["grn"])
    return out, proj_files, (latest_owner, latest_repo)


# ---------- write dark + light SVGs & Asymmetric Bento README ----------
for folder in (ASSETS, os.path.join(ASSETS, "dark"), os.path.join(ASSETS, "light")):
    for f in os.listdir(folder):
        if f.endswith(".svg"):
            os.remove(os.path.join(folder, f))

proj_files, latest_target, built_keys = [], (USER, CFG["projects"][0]["repo"]), []
for tname, T in THEMES.items():
    out, pfiles, ltarget = build_theme(tname, T)
    proj_files, latest_target, built_keys = pfiles, ltarget, list(out.keys())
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
    f'<p align="center">{pic("about", "About", "49.5%")} {pic("radar", "Coding Sonar", "49.5%")}</p>',
    f'<p align="center">{pic("pulse", "3D Commit Skyline")}</p>',
    f'<p align="center">{pic("languages", "Daily Drivers")}</p>',
    f'<p align="center">{pic("project-1", proj_files[0][1]["title"], "100%", f"https://github.com/{proj_files[0][1]["owner"]}/{proj_files[0][1]["repo"]}")}</p>',
    (
        '<p align="center">'
        f'{pic("project-2", proj_files[1][1]["title"], "49.5%", f"https://github.com/{proj_files[1][1]["owner"]}/{proj_files[1][1]["repo"]}")} '
        f'{pic("project-3", proj_files[2][1]["title"], "49.5%", f"https://github.com/{proj_files[2][1]["owner"]}/{proj_files[2][1]["repo"]}")}'
        '</p>'
    ),
]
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
