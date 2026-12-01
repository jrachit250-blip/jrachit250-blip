#!/usr/bin/env python3
"""Builds TRACE profile SVGs (light + dark) and updates only dynamic marker blocks in README.md."""

import html
import json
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
README_PATH = os.path.join(ROOT, "README.md")

os.makedirs(os.path.join(ASSETS, "light"), exist_ok=True)
os.makedirs(os.path.join(ASSETS, "dark"), exist_ok=True)
os.makedirs(os.path.dirname(CACHE), exist_ok=True)

MONO = "ui-monospace,'SF Mono',SFMono-Regular,Menlo,Consolas,'DejaVu Sans Mono',monospace"
SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"

DEFAULT_COLORS = {
    "light": {
        "bg": "#FAF9F6",
        "surface": "#FFFFFF",
        "ink": "#14171A",
        "muted": "#5B6570",
        "border": "#DFE3E8",
        "accent": "#0D7A5F",
        "signal": "#D97706",
        "track": "#EAEEF2",
    },
    "dark": {
        "bg": "#0D1117",
        "surface": "#131920",
        "ink": "#E6EDF3",
        "muted": "#8B949E",
        "border": "#262E38",
        "accent": "#2EA07A",
        "signal": "#E08B3C",
        "track": "#1C232C",
    },
}

esc = lambda s: html.escape(str(s), quote=True)


# ---------- GitHub data fetchers (with rate-limit resilient cache + Atom fallback) ----------
def _request_text(url, accept="application/vnd.github+json", timeout=20):
    headers = {"Accept": accept, "User-Agent": "trace-profile-builder"}
    if TOKEN and "api.github.com" in url:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")


def gh(path):
    return json.loads(_request_text("https://api.github.com" + path))


def fetch_contributions(account):
    """Parse daily contribution levels (YYYY-MM-DD -> 0..4) from GitHub's public calendar."""
    try:
        body = _request_text(f"https://github.com/users/{account}/contributions", accept="text/html", timeout=15)
        return {d: int(lvl) for d, lvl in re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d)"', body)}
    except Exception:
        return {}


def fetch_commits_atom(owner, repo):
    """Fetch recent commit entries from GitHub's public Atom feed without consuming REST API quota."""
    try:
        body = _request_text(f"https://github.com/{owner}/{repo}/commits.atom", accept="application/atom+xml", timeout=12)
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


def load_data():
    cached = json.load(open(CACHE, encoding="utf-8")) if os.path.exists(CACHE) else {}
    try:
        users, repos_map, langs, commits, contrib = {}, {}, {}, [], {}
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
                    **{k: r.get(k) for k in ("name", "description", "language", "stargazers_count", "forks_count", "pushed_at", "html_url")},
                }

        if not all_ok and cached:
            raise RuntimeError("partial API failure; using cache")

        repos = sorted(repos_map.values(), key=lambda r: r.get("pushed_at") or "", reverse=True)
        for r in repos[:25]:
            try:
                for k, v in gh(f"/repos/{r['owner']}/{r['name']}/languages").items():
                    langs[k] = langs.get(k, 0) + v
            except Exception:
                pass

        seen_shas = set()
        sampled_count = 0
        for r in repos[:8]:
            parsed = []
            try:
                for c in gh(f"/repos/{r['owner']}/{r['name']}/commits?per_page=30"):
                    lines = (c.get("commit", {}).get("message") or "").strip().splitlines()
                    parsed.append({
                        "sha": c["sha"][:7],
                        "msg": lines[0].strip() if lines else "",
                        "at": c.get("commit", {}).get("author", {}).get("date"),
                    })
            except Exception:
                parsed = fetch_commits_atom(r["owner"], r["name"])

            for c in parsed:
                sha, msg, at = c["sha"], c["msg"], c.get("at")
                if not msg or "[skip ci]" in msg or sha in seen_shas:
                    continue
                seen_shas.add(sha)
                sampled_count += 1
                commits.append({"sha": sha, "repo": r["name"], "owner": r["owner"], "msg": msg, "at": at})

        commits.sort(key=lambda c: c.get("at") or "", reverse=True)
        if not langs and cached.get("langs"):
            langs = cached["langs"]
        if not commits and cached.get("commits"):
            commits = cached["commits"]
            sampled_count = cached.get("total_commits_sampled", len(commits))

        data = {
            "user": {
                "public_repos": len(repos),
                "followers": sum((u.get("followers") or 0) for u in users.values()),
                "accounts": users,
            },
            "repos": repos,
            "langs": langs,
            "commits": commits[:8],
            "total_commits_sampled": sampled_count,
            "contrib": dict(sorted(contrib.items())),
            "fetched": datetime.now(timezone.utc).isoformat(),
        }
        with open(CACHE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        print(f"live data ok ({len(repos)} repos, {sampled_count} commits, {len(contrib)} contrib days)")
        return data
    except Exception as e:
        print("API fallback:", e, file=sys.stderr)
        base = dict(cached) if cached else {"user": {}, "repos": [], "langs": {}, "commits": [], "total_commits_sampled": 0, "contrib": {}}
        c_map = dict(base.get("contrib") or {})
        for acc in ACCOUNTS:
            for d, lvl in fetch_contributions(acc).items():
                c_map[d] = max(c_map.get(d, 0), lvl)
        if c_map:
            base["contrib"] = dict(sorted(c_map.items()))
        if not base.get("commits"):
            targets = [(r["owner"], r["name"]) for r in base.get("repos", [])[:8]] or [
                (p.get("owner") or USER, p["repo"]) for p in CFG["projects"]
            ]
            seen, cmts = set(), []
            for owner, rname in targets:
                for c in fetch_commits_atom(owner, rname):
                    sha, msg, at = c["sha"], c["msg"], c.get("at")
                    if not msg or "[skip ci]" in msg or sha in seen:
                        continue
                    seen.add(sha)
                    cmts.append({"sha": sha, "repo": rname, "owner": owner, "msg": msg, "at": at})
            cmts.sort(key=lambda c: c.get("at") or "", reverse=True)
            if cmts:
                base["commits"] = cmts[:8]
                base["total_commits_sampled"] = len(cmts)
        if base.get("repos") or base.get("commits"):
            base["fetched"] = datetime.now(timezone.utc).isoformat()
            with open(CACHE, "w", encoding="utf-8") as f:
                json.dump(base, f, indent=1)
        return base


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
.sans{{font-family:{SANS}}}
.mono{{font-family:{MONO}}}
@keyframes slow-pulse{{0%,100%{{opacity:.9;transform:scale(1)}}50%{{opacity:.25;transform:scale(1.55)}}}}
.sig-ring{{animation:slow-pulse 3.2s ease-in-out infinite;transform-box:fill-box;transform-origin:center}}
@keyframes status-blink{{0%,70%{{opacity:1}}85%{{opacity:.35}}100%{{opacity:1}}}}
.sig-blink{{animation:status-blink 2.8s ease-in-out infinite}}
"""


def svg_wrap(w, h, body, C):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="100%" role="img">'
        f'<defs><style>{STYLE}</style>'
        f'<clipPath id="clip"><rect width="{w}" height="{h}" rx="8"/></clipPath></defs>'
        f'<g clip-path="url(#clip)">'
        f'<rect width="{w}" height="{h}" fill="{C["bg"]}"/>'
        f'{body}</g>'
        f'<rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="8" fill="none" stroke="{C["border"]}" stroke-width="1"/>'
        f'</svg>'
    )


# ---------- 1. SIGNATURE VISUAL: ENGINEERING TRACE (740x430) ----------
def render_trace_svg(C):
    nodes = CFG.get("trace_nodes", [])[:5]
    W, H = 740, 430

    # Header bar
    b = (
        f'<text class="mono" x="28" y="34" font-size="11" font-weight="700" letter-spacing="2" fill="{C["ink"]}">ENGINEERING TRACE</text>'
        f'<circle cx="548" cy="30" r="3" fill="{C["signal"]}" class="sig-blink"/>'
        f'<text class="mono" x="712" y="34" text-anchor="end" font-size="10.5" letter-spacing="1.4" fill="{C["muted"]}">TRACE 001  ·  5 HOPS  ·  ACTIVE</text>'
        f'<line x1="28" y1="48" x2="712" y2="48" stroke="{C["border"]}" stroke-width="1"/>'
    )

    # Subtle architectural coordinate ticks (ultra-restrained)
    for tx in (28, 256, 484, 712):
        b += f'<line x1="{tx}" y1="48" x2="{tx}" y2="53" stroke="{C["border"]}" stroke-width="1"/>'

    # Route geometry:
    # Row 1 (labels ABOVE line at y=144): Node 01 (68, 144) -> Node 02 (298, 144) -> Node 03 (528, 144)
    # Clean S-step in open gutter y=144..262 down to Node 04 (298, 262) -> Node 05 (528, 262)
    coords = [(68, 144), (298, 144), (528, 144), (298, 262), (528, 262)]
    route_path = (
        "M 68 144 L 528 144 "
        "C 584 144, 584 202, 528 202 "
        "L 354 202 "
        "C 298 202, 298 202, 298 262 "
        "L 528 262"
    )
    # Wait: simplify clean orthogonal step with rounded corners (radius 14) so it looks like a true network diagram!
    route_path = (
        "M 68 144 L 528 144 "
        "L 548 144 Q 562 144 562 158 "
        "L 562 188 Q 562 202 548 202 "
        "L 312 202 Q 298 202 298 216 "
        "L 298 262 L 528 262"
    )

    # Background guide line + animated subtle traveling signal dot
    b += f'<path d="{route_path}" fill="none" stroke="{C["border"]}" stroke-width="1.5"/>'
    b += f'<path d="M 68 144 L 528 144" fill="none" stroke="{C["accent"]}" stroke-width="1.5" opacity=".45"/>'
    b += f'<path d="M 298 262 L 528 262" fill="none" stroke="{C["accent"]}" stroke-width="1.5" opacity=".45"/>'
    b += (
        f'<circle r="3.5" fill="{C["signal"]}">'
        f'<animateMotion dur="7s" repeatCount="indefinite" path="{route_path}"/></circle>'
    )

    # Destination project fan-out lines from Node 05 (528, 262) to right endpoints (x=602)
    short_map = {"ML-READY": "ML-Ready", "IMOVIES": "IMovies", "MULTI-MODAL INPUT LAYER": "Multi-Modal", "ONCAMPUS": "OnCampus"}
    dest_display = [short_map.get(p["title"].upper(), p["title"][:13]) for p in CFG.get("projects", [])[:4]]
    n_dest = len(dest_display)
    for idx_d, dname in enumerate(dest_display):
        dy = 262 + (idx_d - (n_dest - 1) / 2) * 24
        b += f'<path d="M 528 262 C 564 262, 566 {dy:.1f}, 596 {dy:.1f}" fill="none" stroke="{C["border"]}" stroke-width="1.1"/>'
        b += f'<circle cx="596" cy="{dy:.1f}" r="2.2" fill="{C["accent"]}"/>'
        b += f'<text class="mono" x="605" y="{dy + 3.5:.1f}" font-size="10.5" fill="{C["ink"]}">{esc(dname)}</text>'

    # Left technical metadata legend on Row 2 (x=28..240) to balance composition cleanly
    b += (
        f'<text class="mono" x="28" y="254" font-size="9.5" letter-spacing="1.4" fill="{C["muted"]}">PATH METADATA</text>'
        f'<line x1="28" y1="262" x2="210" y2="262" stroke="{C["border"]}" stroke-width="1"/>'
        f'<text class="mono" x="28" y="280" font-size="10.5" fill="{C["muted"]}">ORIGIN    <tspan fill="{C["ink"]}">INDORE, IN</tspan></text>'
        f'<text class="mono" x="28" y="298" font-size="10.5" fill="{C["muted"]}">DOMAIN    <tspan fill="{C["ink"]}">AI × NET × SYS</tspan></text>'
        f'<text class="mono" x="28" y="316" font-size="10.5" fill="{C["muted"]}">TARGET    <tspan fill="{C["accent"]}">IMPACT</tspan></text>'
    )

    # Render the 5 Trace Nodes
    for i, node in enumerate(nodes):
        nx, ny = coords[i]
        is_dest = node.get("status") == "destination"
        ncol = C["signal"] if is_dest else C["accent"]

        # Node marker
        if is_dest:
            b += f'<circle cx="{nx}" cy="{ny}" r="11" fill="none" stroke="{ncol}" stroke-width="1" class="sig-ring"/>'
        b += f'<circle cx="{nx}" cy="{ny}" r="6" fill="{C["surface"]}" stroke="{ncol}" stroke-width="2"/>'
        b += f'<circle cx="{nx}" cy="{ny}" r="2.2" fill="{ncol}"/>'

        if i < 3:
            # Top row: labels neatly ABOVE node dot (y=72..126)
            lx = nx - 40
            b += f'<text class="mono" x="{lx}" y="76" font-size="9.5" letter-spacing="1.4" fill="{ncol}">NODE {esc(node["id"])}</text>'
            b += f'<text class="sans" x="{lx}" y="95" font-size="14.5" font-weight="700" fill="{C["ink"]}">{esc(node["name"])}</text>'
            b += f'<text class="mono" x="{lx}" y="112" font-size="10" fill="{C["muted"]}">{esc(node["stack"])}</text>'
            b += f'<text class="sans" x="{lx}" y="128" font-size="11" fill="{C["muted"]}">{esc(node["note"])}</text>'
        else:
            # Bottom row: labels neatly BELOW node dot (y=288..346)
            lx = nx - 40
            b += f'<text class="mono" x="{lx}" y="292" font-size="9.5" letter-spacing="1.4" fill="{ncol}">NODE {esc(node["id"])}</text>'
            b += f'<text class="sans" x="{lx}" y="311" font-size="14.5" font-weight="700" fill="{C["ink"]}">{esc(node["name"])}</text>'
            b += f'<text class="mono" x="{lx}" y="328" font-size="10" fill="{C["muted"]}">{esc(node["stack"])}</text>'
            b += f'<text class="sans" x="{lx}" y="344" font-size="11" fill="{C["muted"]}">{esc(node["note"])}</text>'

    # Subtle bottom trace footer bar inside diagram
    b += (
        f'<line x1="28" y1="382" x2="712" y2="382" stroke="{C["border"]}" stroke-width="1"/>'
        f'<text class="mono" x="28" y="404" font-size="10" fill="{C["muted"]}">1  systems.local   2  networks.ccna   3  apps.stack   4  intelligence.ai   5  impact.prod</text>'
        f'<text class="mono" x="712" y="404" text-anchor="end" font-size="10" fill="{C["accent"]}">0% LOSS</text>'
    )
    return svg_wrap(W, H, b, C)


# ---------- 2. LIVE TELEMETRY SVG (740x318) ----------
def render_telemetry_svg(C):
    W, H = 740, 318
    repos = D.get("repos", [])
    U = D.get("user", {})
    contrib = D.get("contrib", {})
    active_days = sum(1 for v in contrib.values() if v > 0)
    repo_count = U.get("public_repos") or len(repos) or len(CFG["projects"])
    commits_count = D.get("total_commits_sampled") or len(D.get("commits", []))
    followers = U.get("followers") or 0
    sync_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    # Header
    b = (
        f'<text class="mono" x="28" y="34" font-size="11" font-weight="700" letter-spacing="2" fill="{C["ink"]}">LIVE TELEMETRY</text>'
        f'<circle cx="520" cy="30" r="2.8" fill="{C["accent"]}" class="sig-blink"/>'
        f'<text class="mono" x="712" y="34" text-anchor="end" font-size="10" letter-spacing="1" fill="{C["muted"]}">SYNCED {esc(sync_utc)}</text>'
        f'<line x1="28" y1="48" x2="712" y2="48" stroke="{C["border"]}" stroke-width="1"/>'
    )

    # 4-Column Metric Row (pure typography + hairline vertical separators)
    metrics = [
        ("REPOSITORIES", f"{repo_count:02d}"),
        ("COMMITS SAMPLED", f"{commits_count:02d}"),
        ("ACTIVE DAYS", f"{active_days:02d}"),
        ("FOLLOWERS", f"{followers:02d}"),
    ]
    for i, (lbl, val) in enumerate(metrics):
        mx = 28 + i * 172
        if i > 0:
            b += f'<line x1="{mx - 14}" y1="68" x2="{mx - 14}" y2="114" stroke="{C["border"]}" stroke-width="1"/>'
        b += f'<text class="mono" x="{mx}" y="80" font-size="9.5" letter-spacing="1.4" fill="{C["muted"]}">{esc(lbl)}</text>'
        b += f'<text class="mono" x="{mx}" y="110" font-size="24" font-weight="700" fill="{C["ink"]}">{esc(val)}</text>'

    b += f'<line x1="28" y1="132" x2="712" y2="132" stroke="{C["border"]}" stroke-width="1"/>'

    # Activity Signal (Network Traffic Stem Waveform across last 32 weeks)
    b += f'<text class="mono" x="28" y="154" font-size="9.5" letter-spacing="1.6" fill="{C["muted"]}">ACTIVITY SIGNAL  ·  32 WEEKS</text>'
    dates = sorted(contrib.keys())
    if dates:
        last_dt = datetime.strptime(dates[-1], "%Y-%m-%d").date()
        WEEKS = 32
        start_dt = last_dt - timedelta(days=WEEKS * 7 - 1)
        MONTHS = ["", "JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
        b += f'<text class="mono" x="712" y="154" text-anchor="end" font-size="9.5" letter-spacing="1.2" fill="{C["muted"]}">{MONTHS[start_dt.month]} ───────── {MONTHS[last_dt.month]}</text>'

        # Compute weekly signal amplitude (sum of daily levels in each week)
        weekly = []
        for wi in range(WEEKS):
            w_sum = 0
            for di in range(7):
                d_iso = (start_dt + timedelta(days=wi * 7 + di)).isoformat()
                w_sum += contrib.get(d_iso, 0)
            weekly.append(w_sum)
        w_max = max(weekly) or 1

        base_y = 212
        b += f'<line x1="28" y1="{base_y}" x2="712" y2="{base_y}" stroke="{C["border"]}" stroke-width="1"/>'
        step_x = (712 - 28) / max(1, WEEKS - 1)
        for wi, val in enumerate(weekly):
            sx = 28 + wi * step_x
            h_bar = 4 if val == 0 else max(8, 44 * (val / w_max))
            col = C["border"] if val == 0 else (C["signal"] if val >= w_max * 0.7 else C["accent"])
            b += f'<line x1="{sx:.1f}" y1="{base_y}" x2="{sx:.1f}" y2="{base_y - h_bar:.1f}" stroke="{col}" stroke-width="3" stroke-linecap="round"/>'
            if val > 0:
                b += f'<circle cx="{sx:.1f}" cy="{base_y - h_bar:.1f}" r="2.2" fill="{col}"/>'

    # Language Distribution (thin restrained spectrum bar + clean monospace labels)
    b += f'<line x1="28" y1="232" x2="712" y2="232" stroke="{C["border"]}" stroke-width="1"/>'
    b += f'<text class="mono" x="28" y="252" font-size="9.5" letter-spacing="1.6" fill="{C["muted"]}">LANGUAGE SPECTRUM</text>'

    L = D.get("langs") or CFG.get("fallback_languages", {})
    tot = sum(L.values()) or 1
    top = sorted(L.items(), key=lambda kv: -kv[1])[:5]
    bar_cols = [C["accent"], C["ink"], C["signal"], C["muted"], C["border"]]
    bx, bw_tot = 28, 684
    for i, (k, v) in enumerate(top):
        seg_w = max(4, bw_tot * v / tot)
        b += f'<rect x="{bx:.1f}" y="264" width="{max(2, seg_w - 2):.1f}" height="5" rx="1.5" fill="{bar_cols[i % len(bar_cols)]}"/>'
        bx += seg_w

    lx = 28
    for i, (k, v) in enumerate(top):
        pct = 100 * v / tot
        lbl = f"{k} {pct:.1f}%"
        if lx + len(lbl) * 6.4 + 20 > 714:
            break
        col = bar_cols[i % len(bar_cols)]
        b += f'<rect x="{lx}" y="284" width="7" height="7" rx="1.5" fill="{col}"/>'
        b += f'<text class="mono" x="{lx + 12}" y="291" font-size="10.2" fill="{C["ink"]}">{esc(lbl)}</text>'
        lx += len(lbl) * 6.4 + 24

    return svg_wrap(W, H, b, C)


# ---------- write SVGs ----------
colors_cfg = CFG.get("colors", DEFAULT_COLORS)
for theme in ("light", "dark"):
    C = {**DEFAULT_COLORS[theme], **colors_cfg.get(theme, {})}
    # Clean any old unused SVGs in assets/, assets/light/, assets/dark/
    for folder in (ASSETS, os.path.join(ASSETS, theme)):
        for fn in os.listdir(folder):
            if fn.endswith(".svg"):
                os.remove(os.path.join(folder, fn))

    trace_svg = render_trace_svg(C)
    telemetry_svg = render_telemetry_svg(C)
    ET.fromstring(trace_svg)
    ET.fromstring(telemetry_svg)

    with open(os.path.join(ASSETS, theme, "trace.svg"), "w", encoding="utf-8") as f:
        f.write(trace_svg)
    with open(os.path.join(ASSETS, theme, "telemetry.svg"), "w", encoding="utf-8") as f:
        f.write(telemetry_svg)


# ---------- update ONLY dynamic marker sections in README.md ----------
def replace_marker_block(text, start_tag, end_tag, new_inner):
    pattern = re.compile(rf"({re.escape(start_tag)})(.*?)({re.escape(end_tag)})", re.DOTALL)
    if not pattern.search(text):
        return text
    return pattern.sub(rf"\1\n{new_inner.strip()}\n\3", text, count=1)


ver = str(int(time.time()))
repos = D.get("repos", [])
byname_full = {f"{r['owner']}/{r['name']}".lower(): r for r in repos}
byname = {r["name"].lower(): r for r in repos}

# Build DESTINATIONS technical list from profile.json + live pushed/lang metadata
dest_lines = []
for idx, p in enumerate(CFG.get("projects", []), start=1):
    owner = p.get("owner") or USER
    repo_name = p["repo"]
    r = byname_full.get(f"{owner}/{repo_name}".lower()) or byname.get(repo_name.lower(), {})
    url = f"https://github.com/{owner}/{repo_name}"
    pushed = r.get("pushed_at")
    meta_parts = [p.get("stack", "")]
    if pushed:
        meta_parts.append(f"updated {ago(pushed)}")
    meta = " · ".join(m for m in meta_parts if m)
    desc = p.get("description") or r.get("description") or ""
    dest_lines.append(
        f"**`{idx:02d}` &nbsp; [{p['title']}]({url})**  \n"
        f"{desc}  \n"
        f"<sub><code>{esc(meta)}</code></sub>"
    )
destinations_block = "\n\n".join(dest_lines)

# Build LIVE TELEMETRY block
contrib = D.get("contrib", {})
active_days = sum(1 for v in contrib.values() if v > 0)
repo_count = D.get("user", {}).get("public_repos") or len(repos) or len(CFG["projects"])
commits_count = D.get("total_commits_sampled") or len(D.get("commits", []))
followers = D.get("user", {}).get("followers") or 0
latest_repo = repos[0] if repos else None
latest_str = f"<code>{esc(latest_repo['owner'])}/{esc(latest_repo['name'])}</code> ({ago(latest_repo.get('pushed_at'))})" if latest_repo else "—"
sync_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
alt_summary = f"Live GitHub telemetry: {repo_count} repositories, {commits_count} sampled commits, {active_days} active days, {followers} followers."

telemetry_block = (
    '<p align="center">\n'
    '  <picture>\n'
    f'    <source media="(prefers-color-scheme: dark)" srcset="./assets/dark/telemetry.svg?v={ver}">\n'
    f'    <source media="(prefers-color-scheme: light)" srcset="./assets/light/telemetry.svg?v={ver}">\n'
    f'    <img alt="{esc(alt_summary)}" src="./assets/light/telemetry.svg?v={ver}" width="100%">\n'
    '  </picture>\n'
    '</p>\n\n'
    f'<sub><code>LATEST SIGNAL</code> {latest_str} &nbsp;·&nbsp; <code>LAST SYNC</code> <code>{sync_str}</code></sub>'
)

if os.path.exists(README_PATH):
    readme_txt = open(README_PATH, encoding="utf-8").read()
    # Keep trace.svg cache-busted cleanly inside README if present
    readme_txt = re.sub(r"(\./assets/(?:light|dark)/trace\.svg)\?v=\d+", rf"\1?v={ver}", readme_txt)
    readme_txt = replace_marker_block(readme_txt, "<!-- TRACE_PROJECTS_START -->", "<!-- TRACE_PROJECTS_END -->", destinations_block)
    readme_txt = replace_marker_block(readme_txt, "<!-- TRACE_DYNAMIC_START -->", "<!-- TRACE_DYNAMIC_END -->", telemetry_block)
    with open(README_PATH, "w", encoding="utf-8") as f:
        f.write(readme_txt)

print("built trace.svg & telemetry.svg (light + dark) and updated README markers.")
