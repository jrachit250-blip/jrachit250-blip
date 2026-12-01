#!/usr/bin/env python3
"""Fetches live GitHub telemetry for TRACE, renders dual-theme SVGs, and updates only dynamic README markers."""

import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
CONFIG = ROOT / "scripts" / "config.json"
ASSETS = ROOT / "assets"
CACHE = ROOT / "data" / "cache.json"

START = "<!-- TRACE_DYNAMIC_START -->"
END = "<!-- TRACE_DYNAMIC_END -->"

MONO = "ui-monospace,'SF Mono',SFMono-Regular,Menlo,Consolas,'DejaVu Sans Mono',monospace"
SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"

esc = lambda s: html.escape(str(s), quote=True)


# ---------- HTTP / GitHub helpers ----------
def http_get_text(url, accept="application/vnd.github+json", token=None, timeout=25):
    headers = {"Accept": accept, "User-Agent": "trace-telemetry"}
    if token and "api.github.com" in url:
        headers["Authorization"] = f"Bearer {token}"
        headers["X-GitHub-Api-Version"] = "2022-11-28"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def api_get(url, token=None):
    return json.loads(http_get_text(url, accept="application/vnd.github+json", token=token))


def fetch_contributions(username):
    """Fetch public 365-day contribution levels (YYYY-MM-DD -> 0..4) from GitHub."""
    try:
        body = http_get_text(f"https://github.com/users/{username}/contributions", accept="text/html", timeout=15)
        return {d: int(lvl) for d, lvl in re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d)"', body)}
    except Exception as exc:
        print(f"Contribution calendar warning: {exc}", file=sys.stderr)
        return {}


def fetch_commits_atom(username, repo_name, since_dt):
    """Fallback commit fetcher using public Atom feed when unauthenticated REST API is rate-limited."""
    try:
        body = http_get_text(f"https://github.com/{username}/{repo_name}/commits.atom", accept="application/atom+xml", timeout=12)
        root = ET.fromstring(body)
        ns = {"a": "http://www.w3.org/2005/Atom"}
        out = []
        for entry in root.findall("a:entry", ns):
            sha = entry.findtext("a:id", "", ns).split("/")[-1][:7]
            updated = (entry.findtext("a:updated", "", ns) or "").strip()
            if not updated:
                continue
            dt = datetime.fromisoformat(updated.replace("Z", "+00:00"))
            if dt >= since_dt:
                out.append((sha, updated[:10]))
        return out
    except Exception:
        return []


def collect_telemetry(config, token):
    username = config["username"]
    excluded = set(config.get("excluded_repositories", []))
    include_forks = bool(config.get("include_forks", False))
    commits_days = int(config.get("commits_days", 365))
    now = datetime.now(timezone.utc)
    since_dt = now - timedelta(days=commits_days)

    cached = {}
    if CACHE.exists():
        try:
            cached = json.loads(CACHE.read_text(encoding="utf-8"))
        except Exception:
            cached = {}

    contrib = fetch_contributions(username)
    if not contrib and cached.get("contrib"):
        contrib = cached["contrib"]

    try:
        user = api_get(f"https://api.github.com/users/{username}", token)

        repos = []
        page = 1
        while True:
            batch = api_get(
                f"https://api.github.com/users/{username}/repos?per_page=100&page={page}&type=owner",
                token,
            )
            if not batch:
                break
            repos.extend(batch)
            if len(batch) < 100:
                break
            page += 1

        repos = [
            r for r in repos
            if r["name"] not in excluded and (include_forks or not r.get("fork"))
        ]

        stars = sum(r.get("stargazers_count", 0) for r in repos)
        forks = sum(r.get("forks_count", 0) for r in repos)

        language_bytes = Counter()
        for repo in repos[: config.get("max_language_repositories", 30)]:
            try:
                langs = api_get(repo["languages_url"], token)
                language_bytes.update(langs)
            except Exception as exc:
                print(f"Languages warning for {repo['name']}: {exc}", file=sys.stderr)

        commits_12m = 0
        commit_days = set()
        since_iso = since_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        for repo in repos[: config.get("max_commit_repositories", 30)]:
            try:
                c_page = 1
                while c_page <= 5:
                    batch = api_get(
                        f"https://api.github.com/repos/{username}/{repo['name']}/commits"
                        f"?since={since_iso}&per_page=100&page={c_page}",
                        token,
                    )
                    if not batch:
                        break
                    for c in batch:
                        msg = (c.get("commit", {}).get("message") or "").strip()
                        if "[skip ci]" in msg:
                            continue
                        commits_12m += 1
                        d_iso = c.get("commit", {}).get("author", {}).get("date")
                        if d_iso:
                            commit_days.add(d_iso[:10])
                    if len(batch) < 100:
                        break
                    c_page += 1
            except urllib.error.HTTPError as he:
                if he.code == 409:  # empty repository
                    continue
                atom_items = fetch_commits_atom(username, repo["name"], since_dt)
                commits_12m += len(atom_items)
                for _, d_str in atom_items:
                    commit_days.add(d_str)
            except Exception:
                atom_items = fetch_commits_atom(username, repo["name"], since_dt)
                commits_12m += len(atom_items)
                for _, d_str in atom_items:
                    commit_days.add(d_str)

        # Preserve prior language/commit totals if unauthenticated rate limits hit mid-run
        if not language_bytes and cached.get("languages"):
            language_bytes = Counter(cached["languages"])
        if commits_12m == 0 and cached.get("commits_12m", 0) > 0:
            commits_12m = cached["commits_12m"]

        cal_active_days = {d for d, lvl in contrib.items() if lvl > 0}
        active_days = len(cal_active_days | commit_days)
        if active_days == 0 and cached.get("active_days", 0) > 0:
            active_days = cached["active_days"]

        latest_repo = None
        if repos:
            sorted_repos = sorted(repos, key=lambda r: r.get("pushed_at") or "", reverse=True)
            latest_repo = {
                "name": sorted_repos[0]["name"],
                "pushed_at": sorted_repos[0].get("pushed_at"),
            }

        data = {
            "username": username,
            "repositories": len(repos),
            "followers": user.get("followers", 0),
            "stars": stars,
            "forks": forks,
            "commits_12m": commits_12m,
            "active_days": active_days,
            "languages": dict(language_bytes),
            "contrib": dict(sorted(contrib.items())),
            "latest_repo": latest_repo,
            "last_sync": now.strftime("%Y-%m-%d %H:%M UTC"),
        }
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(data, indent=1), encoding="utf-8")
        print(f"Telemetry fetched live ({len(repos)} repos, {commits_12m} commits, {active_days} active days).")
        return data
    except Exception as exc:
        print(f"GitHub API fallback triggered: {exc}", file=sys.stderr)
        if not cached:
            return None
        if contrib:
            cached["contrib"] = dict(sorted(contrib.items()))
            cached["active_days"] = max(
                cached.get("active_days", 0),
                sum(1 for lvl in contrib.values() if lvl > 0),
            )
        cached["last_sync"] = now.strftime("%Y-%m-%d %H:%M UTC")
        CACHE.write_text(json.dumps(cached, indent=1), encoding="utf-8")
        return cached


# ---------- SVG Builders ----------
STYLE = f"""
.sans{{font-family:{SANS}}}
.mono{{font-family:{MONO}}}
@keyframes pulse-ring{{0%,100%{{opacity:.85;transform:scale(1)}}50%{{opacity:.25;transform:scale(1.55)}}}}
.sig-ring{{animation:pulse-ring 3.2s ease-in-out infinite;transform-box:fill-box;transform-origin:center}}
@keyframes blink-soft{{0%,72%{{opacity:1}}86%{{opacity:.3}}100%{{opacity:1}}}}
.sig-blink{{animation:blink-soft 2.8s ease-in-out infinite}}
"""


def svg_shell(w, h, body, C, label):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="{esc(label)}">'
        f'<defs><style>{STYLE}</style>'
        f'<clipPath id="clip"><rect width="{w}" height="{h}" rx="8"/></clipPath></defs>'
        f'<g clip-path="url(#clip)"><rect width="{w}" height="{h}" fill="{C["bg"]}"/>{body}</g>'
        f'<rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="8" fill="none" stroke="{C["border"]}" stroke-width="1"/>'
        f'</svg>'
    )


def render_trace_svg(config, C):
    nodes = config.get("trace_nodes", [])[:5]
    destinations = config.get("destinations", [])[:4]
    W, H = 740, 426

    b = (
        f'<text class="mono" x="28" y="34" font-size="11" font-weight="700" letter-spacing="2" fill="{C["ink"]}">ENGINEERING TRACE</text>'
        f'<circle cx="546" cy="30" r="3" fill="{C["signal"]}" class="sig-blink"/>'
        f'<text class="mono" x="712" y="34" text-anchor="end" font-size="10.5" letter-spacing="1.4" fill="{C["muted"]}">TRACE 001  ·  5 HOPS  ·  ACTIVE</text>'
        f'<line x1="28" y1="48" x2="712" y2="48" stroke="{C["border"]}" stroke-width="1"/>'
    )
    for tx in (28, 256, 484, 712):
        b += f'<line x1="{tx}" y1="48" x2="{tx}" y2="53" stroke="{C["border"]}" stroke-width="1"/>'

    coords = [(68, 144), (298, 144), (528, 144), (298, 260), (528, 260)]
    route_path = (
        "M 68 144 L 548 144 Q 562 144 562 158 "
        "L 562 186 Q 562 200 548 200 "
        "L 312 200 Q 298 200 298 214 "
        "L 298 260 L 528 260"
    )
    b += f'<path d="{route_path}" fill="none" stroke="{C["border"]}" stroke-width="1.5"/>'
    b += f'<path d="M 68 144 L 528 144" fill="none" stroke="{C["accent"]}" stroke-width="1.5" opacity=".45"/>'
    b += f'<path d="M 298 260 L 528 260" fill="none" stroke="{C["accent"]}" stroke-width="1.5" opacity=".45"/>'
    b += f'<circle r="3.5" fill="{C["signal"]}"><animateMotion dur="7s" repeatCount="indefinite" path="{route_path}"/></circle>'

    n_dest = len(destinations)
    for idx_d, dname in enumerate(destinations):
        dy = 260 + (idx_d - (n_dest - 1) / 2) * 24
        b += f'<path d="M 528 260 C 564 260, 566 {dy:.1f}, 596 {dy:.1f}" fill="none" stroke="{C["border"]}" stroke-width="1.1"/>'
        b += f'<circle cx="596" cy="{dy:.1f}" r="2.2" fill="{C["accent"]}"/>'
        b += f'<text class="mono" x="605" y="{dy + 3.5:.1f}" font-size="10.5" fill="{C["ink"]}">{esc(dname)}</text>'

    b += (
        f'<text class="mono" x="28" y="252" font-size="9.5" letter-spacing="1.4" fill="{C["muted"]}">PATH METADATA</text>'
        f'<line x1="28" y1="260" x2="210" y2="260" stroke="{C["border"]}" stroke-width="1"/>'
        f'<text class="mono" x="28" y="278" font-size="10.5" fill="{C["muted"]}">ORIGIN    <tspan fill="{C["ink"]}">INDORE, IN</tspan></text>'
        f'<text class="mono" x="28" y="296" font-size="10.5" fill="{C["muted"]}">DOMAIN    <tspan fill="{C["ink"]}">AI × NET × SYS</tspan></text>'
        f'<text class="mono" x="28" y="314" font-size="10.5" fill="{C["muted"]}">TARGET    <tspan fill="{C["accent"]}">IMPACT</tspan></text>'
    )

    for i, node in enumerate(nodes):
        nx, ny = coords[i]
        is_dest = node.get("status") == "destination"
        ncol = C["signal"] if is_dest else C["accent"]
        if is_dest:
            b += f'<circle cx="{nx}" cy="{ny}" r="11" fill="none" stroke="{ncol}" stroke-width="1" class="sig-ring"/>'
        b += f'<circle cx="{nx}" cy="{ny}" r="6" fill="{C["surface"]}" stroke="{ncol}" stroke-width="2"/>'
        b += f'<circle cx="{nx}" cy="{ny}" r="2.2" fill="{ncol}"/>'

        lx = nx - 40
        if i < 3:
            b += f'<text class="mono" x="{lx}" y="76" font-size="9.5" letter-spacing="1.4" fill="{ncol}">NODE {esc(node["id"])}</text>'
            b += f'<text class="sans" x="{lx}" y="95" font-size="14.5" font-weight="700" fill="{C["ink"]}">{esc(node["name"])}</text>'
            b += f'<text class="mono" x="{lx}" y="112" font-size="10" fill="{C["muted"]}">{esc(node["stack"])}</text>'
            b += f'<text class="sans" x="{lx}" y="128" font-size="11" fill="{C["muted"]}">{esc(node["note"])}</text>'
        else:
            b += f'<text class="mono" x="{lx}" y="290" font-size="9.5" letter-spacing="1.4" fill="{ncol}">NODE {esc(node["id"])}</text>'
            b += f'<text class="sans" x="{lx}" y="309" font-size="14.5" font-weight="700" fill="{C["ink"]}">{esc(node["name"])}</text>'
            b += f'<text class="mono" x="{lx}" y="326" font-size="10" fill="{C["muted"]}">{esc(node["stack"])}</text>'
            b += f'<text class="sans" x="{lx}" y="342" font-size="11" fill="{C["muted"]}">{esc(node["note"])}</text>'

    b += (
        f'<line x1="28" y1="378" x2="712" y2="378" stroke="{C["border"]}" stroke-width="1"/>'
        f'<text class="mono" x="28" y="400" font-size="10" fill="{C["muted"]}">1  systems.local   2  networks.ccna   3  apps.stack   4  intelligence.ai   5  impact.prod</text>'
        f'<text class="mono" x="712" y="400" text-anchor="end" font-size="10" fill="{C["accent"]}">0% LOSS</text>'
    )
    return svg_shell(W, H, b, C, "Engineering Trace diagram connecting Systems, Networks, Applications, Intelligence, and Impact.")


def render_telemetry_svg(data, config, C):
    W, H = 740, 316
    b = (
        f'<text class="mono" x="28" y="34" font-size="11" font-weight="700" letter-spacing="2" fill="{C["ink"]}">LIVE TELEMETRY</text>'
        f'<circle cx="520" cy="30" r="2.8" fill="{C["accent"]}" class="sig-blink"/>'
        f'<text class="mono" x="712" y="34" text-anchor="end" font-size="10" letter-spacing="1" fill="{C["muted"]}">SYNCED {esc(data["last_sync"])}</text>'
        f'<line x1="28" y1="48" x2="712" y2="48" stroke="{C["border"]}" stroke-width="1"/>'
    )

    metrics = [
        ("REPOSITORIES", f"{data['repositories']:02d}"),
        ("COMMITS (12M)", f"{data['commits_12m']:02d}"),
        ("ACTIVE DAYS", f"{data['active_days']:02d}"),
        ("FOLLOWERS", f"{data['followers']:02d}"),
        ("STARS / FORKS", f"{data['stars']} / {data['forks']}"),
    ]
    for i, (lbl, val) in enumerate(metrics):
        mx = 28 + i * 140
        if i > 0:
            b += f'<line x1="{mx - 12}" y1="68" x2="{mx - 12}" y2="114" stroke="{C["border"]}" stroke-width="1"/>'
        b += f'<text class="mono" x="{mx}" y="80" font-size="9" letter-spacing="1.2" fill="{C["muted"]}">{esc(lbl)}</text>'
        b += f'<text class="mono" x="{mx}" y="110" font-size="21" font-weight="700" fill="{C["ink"]}">{esc(val)}</text>'

    b += f'<line x1="28" y1="132" x2="712" y2="132" stroke="{C["border"]}" stroke-width="1"/>'

    # Activity signal waveform across configured weeks
    weeks = int(config.get("activity_weeks", 32))
    contrib = data.get("contrib", {})
    b += f'<text class="mono" x="28" y="154" font-size="9.5" letter-spacing="1.6" fill="{C["muted"]}">ACTIVITY SIGNAL  ·  {weeks} WEEKS</text>'
    dates = sorted(contrib.keys())
    if dates:
        last_dt = datetime.strptime(dates[-1], "%Y-%m-%d").date()
        start_dt = last_dt - timedelta(days=weeks * 7 - 1)
        MONTHS = ["", "JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
        b += f'<text class="mono" x="712" y="154" text-anchor="end" font-size="9.5" letter-spacing="1.2" fill="{C["muted"]}">{MONTHS[start_dt.month]} ───────── {MONTHS[last_dt.month]}</text>'
        weekly = []
        for wi in range(weeks):
            w_sum = sum(contrib.get((start_dt + timedelta(days=wi * 7 + di)).isoformat(), 0) for di in range(7))
            weekly.append(w_sum)
        w_max = max(weekly) or 1
        base_y = 212
        b += f'<line x1="28" y1="{base_y}" x2="712" y2="{base_y}" stroke="{C["border"]}" stroke-width="1"/>'
        step_x = (712 - 28) / max(1, weeks - 1)
        for wi, val in enumerate(weekly):
            sx = 28 + wi * step_x
            h_bar = 4 if val == 0 else max(8, 44 * (val / w_max))
            col = C["border"] if val == 0 else (C["signal"] if val >= w_max * 0.7 else C["accent"])
            b += f'<line x1="{sx:.1f}" y1="{base_y}" x2="{sx:.1f}" y2="{base_y - h_bar:.1f}" stroke="{col}" stroke-width="3" stroke-linecap="round"/>'
            if val > 0:
                b += f'<circle cx="{sx:.1f}" cy="{base_y - h_bar:.1f}" r="2.2" fill="{col}"/>'

    # Language spectrum
    b += f'<line x1="28" y1="232" x2="712" y2="232" stroke="{C["border"]}" stroke-width="1"/>'
    b += f'<text class="mono" x="28" y="252" font-size="9.5" letter-spacing="1.6" fill="{C["muted"]}">TOP LANGUAGES (BYTES)</text>'
    langs = data.get("languages", {})
    tot = sum(langs.values()) or 1
    top = sorted(langs.items(), key=lambda kv: -kv[1])[:5]
    bar_cols = [C["accent"], C["ink"], C["signal"], C["muted"], C["border"]]
    bx, bw_tot = 28, 684
    for i, (_, v) in enumerate(top):
        seg_w = max(4, bw_tot * v / tot)
        b += f'<rect x="{bx:.1f}" y="264" width="{max(2, seg_w - 2):.1f}" height="5" rx="1.5" fill="{bar_cols[i % len(bar_cols)]}"/>'
        bx += seg_w

    lx = 28
    for i, (k, v) in enumerate(top):
        lbl = f"{k} {100 * v / tot:.1f}%"
        if lx + len(lbl) * 6.4 + 20 > 714:
            break
        col = bar_cols[i % len(bar_cols)]
        b += f'<rect x="{lx}" y="284" width="7" height="7" rx="1.5" fill="{col}"/>'
        b += f'<text class="mono" x="{lx + 12}" y="291" font-size="10.2" fill="{C["ink"]}">{esc(lbl)}</text>'
        lx += len(lbl) * 6.4 + 24

    return svg_shell(
        W,
        H,
        b,
        C,
        f"Live GitHub telemetry for {data['username']}: {data['repositories']} repositories, {data['commits_12m']} commits, {data['active_days']} active days.",
    )


def main():
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    token = os.environ.get("GITHUB_TOKEN") or None
    data = collect_telemetry(config, token)

    if data is None:
        print("No live data or cache available; leaving existing README and assets untouched.", file=sys.stderr)
        return

    ASSETS.mkdir(parents=True, exist_ok=True)
    themes = config.get("themes", {})
    trace_light = render_trace_svg(config, themes["light"])
    trace_dark = render_trace_svg(config, themes["dark"])
    telemetry_light = render_telemetry_svg(data, config, themes["light"])
    telemetry_dark = render_telemetry_svg(data, config, themes["dark"])

    # Validate XML well-formedness before writing
    for svg_str in (trace_light, trace_dark, telemetry_light, telemetry_dark):
        ET.fromstring(svg_str)

    (ASSETS / "trace.svg").write_text(trace_light, encoding="utf-8")
    (ASSETS / "trace-dark.svg").write_text(trace_dark, encoding="utf-8")
    (ASSETS / "telemetry.svg").write_text(telemetry_light, encoding="utf-8")
    (ASSETS / "telemetry-dark.svg").write_text(telemetry_dark, encoding="utf-8")

    # Format accessible Markdown telemetry summary inside dynamic markers only
    langs = data.get("languages", {})
    tot_b = sum(langs.values()) or 1
    top_langs = ", ".join(f"{k} ({100 * v / tot_b:.1f}%)" for k, v in sorted(langs.items(), key=lambda kv: -kv[1])[:5]) or "N/A"
    latest = data.get("latest_repo")
    latest_str = f"<code>{esc(latest['name'])}</code>" if latest else "—"
    alt_text = (
        f"Live telemetry: {data['repositories']} repositories, {data['followers']} followers, "
        f"{data['stars']} stars, {data['forks']} forks, {data['commits_12m']} commits (12m), "
        f"{data['active_days']} active days."
    )

    dynamic_block = (
        '<p align="center">\n'
        '  <picture>\n'
        '    <source media="(prefers-color-scheme: dark)" srcset="./assets/telemetry-dark.svg">\n'
        '    <source media="(prefers-color-scheme: light)" srcset="./assets/telemetry.svg">\n'
        f'    <img alt="{esc(alt_text)}" src="./assets/telemetry.svg" width="100%">\n'
        '  </picture>\n'
        '</p>\n\n'
        f'<sub><code>REPOSITORIES</code> {data["repositories"]} &nbsp;·&nbsp; '
        f'<code>FOLLOWERS</code> {data["followers"]} &nbsp;·&nbsp; '
        f'<code>STARS</code> {data["stars"]} &nbsp;·&nbsp; '
        f'<code>FORKS</code> {data["forks"]} &nbsp;·&nbsp; '
        f'<code>COMMITS (12M)</code> {data["commits_12m"]} &nbsp;·&nbsp; '
        f'<code>ACTIVE DAYS</code> {data["active_days"]}</sub>  \n'
        f'<sub><code>TOP LANGUAGES</code> {esc(top_langs)} &nbsp;·&nbsp; '
        f'<code>LATEST REPO</code> {latest_str} &nbsp;·&nbsp; '
        f'<code>LAST SYNC</code> <code>{esc(data["last_sync"])}</code></sub>'
    )

    readme = README.read_text(encoding="utf-8")
    pattern = re.escape(START) + r".*?" + re.escape(END)
    if not re.search(pattern, readme, flags=re.S):
        raise RuntimeError("TRACE_DYNAMIC markers not found in README.md")

    updated = re.sub(pattern, f"{START}\n{dynamic_block}\n{END}", readme, count=1, flags=re.S)
    if updated == readme:
        print("No README telemetry changes.")
    else:
        README.write_text(updated, encoding="utf-8")
        print("README dynamic telemetry updated.")


if __name__ == "__main__":
    main()
