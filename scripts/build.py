#!/usr/bin/env python3
"""Regenerates the profile graphics from live GitHub data + profile.json."""
import json, os, sys, time, math, html, urllib.request, urllib.error
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = json.load(open(os.path.join(ROOT, "profile.json"), encoding="utf-8"))
USER = os.environ.get("GH_USER") or CFG["username"]
TOKEN = os.environ.get("GITHUB_TOKEN", "")
ASSETS = os.path.join(ROOT, "assets"); os.makedirs(ASSETS, exist_ok=True)
CACHE = os.path.join(ROOT, "data", "cache.json"); os.makedirs(os.path.dirname(CACHE), exist_ok=True)

# ---------- palette (terminal / blueprint) ----------
BG="#0A0E13"; PANEL="#10161E"; LINE="#1E2935"; TXT="#E6EDF3"; DIM="#7D8B99"
GRN="#3DFFA2"; CYA="#38BDF8"; AMB="#FFB547"; MAG="#FF5C9E"; VIO="#9B7BFF"
MONO="ui-monospace,'SF Mono',SFMono-Regular,Menlo,Consolas,'DejaVu Sans Mono',monospace"
SANS="'Segoe UI',-apple-system,'Helvetica Neue',Arial,sans-serif"
LANGCOL={"Python":"#3572A5","JavaScript":"#F1E05A","TypeScript":"#3178C6","HTML":"#E34C26","CSS":"#8E5BD9",
         "SQL":"#E38C00","Java":"#B07219","C++":"#F34B7D","C":"#8A8A8A","Jupyter Notebook":"#DA5B0B","Shell":"#89E051"}
esc=lambda s: html.escape(str(s), quote=True)

# ---------- data ----------
def gh(path):
    req=urllib.request.Request("https://api.github.com"+path, headers={"Accept":"application/vnd.github+json","User-Agent":"profile-builder",
        **({"Authorization":"Bearer "+TOKEN} if TOKEN else {})})
    with urllib.request.urlopen(req, timeout=25) as r: return json.load(r)

def load_data():
    try:
        user=gh(f"/users/{USER}")
        repos=[r for r in gh(f"/users/{USER}/repos?per_page=100&sort=pushed") if not r["fork"] and r["name"].lower()!=USER.lower()]
        langs={}
        for r in repos[:25]:
            try:
                for k,v in gh(f"/repos/{USER}/{r['name']}/languages").items(): langs[k]=langs.get(k,0)+v
            except Exception: pass
        commits=[]
        try:
            for ev in gh(f"/users/{USER}/events/public?per_page=60"):
                if ev["type"]=="PushEvent":
                    for c in ev["payload"].get("commits",[])[::-1]:
                        commits.append({"repo":ev["repo"]["name"].split("/")[-1],"msg":c["message"].split("\n")[0],"at":ev["created_at"]})
        except Exception: pass
        data={"user":{k:user.get(k) for k in("public_repos","followers","following","created_at")},
              "repos":[{k:r.get(k) for k in("name","description","language","stargazers_count","forks_count","pushed_at","html_url","topics")} for r in repos],
              "langs":langs,"commits":commits[:5],"fetched":datetime.now(timezone.utc).isoformat()}
        json.dump(data,open(CACHE,"w"),indent=1); print("live data ok"); return data
    except Exception as e:
        print("API failed:",e,file=sys.stderr)
        if os.path.exists(CACHE): print("using cache"); return json.load(open(CACHE))
        print("using fallback"); return {"user":{},"repos":[],"langs":{},"commits":[],"fetched":None}

D=load_data()
def ago(iso):
    if not iso: return "—"
    s=(datetime.now(timezone.utc)-datetime.fromisoformat(iso.replace("Z","+00:00"))).total_seconds()
    for n,u in((86400*365,"y"),(86400*30,"mo"),(86400,"d"),(3600,"h"),(60,"m")):
        if s>=n: return f"{int(s//n)}{u} ago"
    return "just now"
def wrap(t,n):
    out,line=[],""
    for w in t.split():
        if len(line)+len(w)+1>n and line: out.append(line); line=w
        else: line=(line+" "+w).strip()
    return out+([line] if line else [])

# ---------- shared svg shell ----------
STYLE=f"""
text{{font-family:{MONO}}} .sans{{font-family:{SANS}}}
@keyframes blink{{0%,49%{{opacity:1}}50%,100%{{opacity:0}}}}
.cur{{animation:blink 1s steps(1) infinite}}
@keyframes pulse{{0%,100%{{opacity:.25;transform:scale(1)}}50%{{opacity:.9;transform:scale(1.25)}}}}
.pulse{{animation:pulse 2s ease-in-out infinite;transform-box:fill-box;transform-origin:center}}
@keyframes flow{{to{{stroke-dashoffset:-24}}}}
.flow{{animation:flow 1.2s linear infinite}}
"""
def shell(w,h,body,title=None,defs=""):
    chrome=""
    top=0
    if title:
        top=44
        chrome=(f'<rect width="{w}" height="44" fill="#0D131A"/><rect y="43" width="{w}" height="1" fill="{LINE}"/>'
                f'<circle cx="24" cy="22" r="6" fill="#FF5F57"/><circle cx="44" cy="22" r="6" fill="#FEBC2E"/><circle cx="64" cy="22" r="6" fill="#28C840"/>'
                f'<text x="{w/2}" y="27" text-anchor="middle" font-size="13" fill="{DIM}">{esc(title)}</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="100%"><defs><style>{STYLE}</style>'
            f'<clipPath id="r"><rect width="{w}" height="{h}" rx="16"/></clipPath>'
            f'<pattern id="g" width="24" height="24" patternUnits="userSpaceOnUse"><path d="M24 0H0V24" fill="none" stroke="{LINE}" stroke-width=".6" opacity=".55"/></pattern>'
            f'<linearGradient id="hg" x1="0" x2="1"><stop offset="0" stop-color="{GRN}"/><stop offset="1" stop-color="{CYA}"/></linearGradient>{defs}</defs>'
            f'<g clip-path="url(#r)"><rect width="{w}" height="{h}" fill="{BG}"/><rect width="{w}" height="{h}" fill="url(#g)"/>{chrome}{body}</g>'
            f'<rect x=".75" y=".75" width="{w-1.5}" height="{h-1.5}" rx="16" fill="none" stroke="{LINE}" stroke-width="1.5"/></svg>')
def fade(delay,dur=.5):  # reveal animation helper
    return f'<animate attributeName="opacity" from="0" to="1" begin="{delay}s" dur="{dur}s" fill="freeze"/>'
def line(x,y,parts,delay,size=16):
    t="".join(f'<tspan fill="{c}">{esc(s)}</tspan>' for s,c in parts)
    return f'<text x="{x}" y="{y}" font-size="{size}" opacity="0" xml:space="preserve">{t}{fade(delay)}</text>'
def label(x,y,t,c=DIM): return f'<text x="{x}" y="{y}" font-size="12" letter-spacing="2" font-weight="700" fill="{c}">{esc(t)}</text>'
OUT={}

# ---------- 1. HERO ----------
h1,h2=CFG["headline"]
b=f'<text class="sans" x="44" y="140" font-size="68" font-weight="800" fill="{TXT}" letter-spacing="-2">{esc(h1)}</text>'
b+=f'<text class="sans" x="44" y="212" font-size="68" font-weight="800" fill="url(#hg)" letter-spacing="-2">{esc(h2)}</text>'
b+=line(44,278,[("$ ",GRN),("whoami",TXT)],.4)+line(44,304,[("  "+CFG["name"],CYA)],.9)
b+=line(44,340,[("$ ",GRN),("cat focus.txt",TXT)],1.4)+line(44,366,[("  "+CFG["focus"],AMB)],1.9)
b+=(f'<text x="44" y="402" font-size="16" opacity="0" xml:space="preserve"><tspan fill="{GRN}">$ </tspan><tspan fill="{TXT}">./think --mode layers </tspan>'
    f'<tspan class="cur" fill="{GRN}">█</tspan>{fade(2.4)}</text>')
x=44
for t,c in(("AI",GRN),("NETWORKING",CYA),("SCALABLE SYSTEMS",VIO)):
    w=len(t)*8.6+26; b+=f'<rect x="{x}" y="442" width="{w}" height="28" rx="14" fill="none" stroke="{c}" stroke-width="1.5"/><text x="{x+w/2}" y="461" text-anchor="middle" font-size="11" font-weight="700" letter-spacing="1.5" fill="{c}">{t}</text>'; x+=w+10
layers=[("L7","APPLICATION","ML · APIs",GRN),("L6","PRESENTATION","JSON · TLS",GRN),("L5","SESSION","Auth",CYA),("L4","TRANSPORT","TCP · UDP",CYA),
        ("L3","NETWORK","IP · Routing",VIO),("L2","DATA LINK","Switching",VIO),("L1","PHYSICAL","Cabling",MAG)]
LX,LY=484,92
for i,(n,name,tech,c) in enumerate(layers):
    y=LY+i*50; s=i/8
    b+=(f'<g transform="translate({i*5} 0)"><rect x="{LX+4}" y="{y+4}" width="236" height="38" rx="8" fill="#000" opacity=".5"/>'
        f'<rect x="{LX}" y="{y}" width="236" height="38" rx="8" fill="{PANEL}" stroke="{c}" stroke-width="1.5"/>'
        f'<rect x="{LX}" y="{y}" width="236" height="38" rx="8" fill="{c}" opacity="0"><animate attributeName="opacity" values="0;0;.38;0;0" keyTimes="0;{s:.3f};{s+.06:.3f};{s+.16:.3f};1" dur="7s" repeatCount="indefinite"/></rect>'
        f'<text x="{LX+12}" y="{y+24}" font-size="12" font-weight="700" fill="{c}">{n}</text><text x="{LX+40}" y="{y+24}" font-size="11" letter-spacing="1" fill="{TXT}">{name}</text>'
        f'<text x="{LX+226}" y="{y+24}" text-anchor="end" font-size="10" fill="{DIM}">{esc(tech)}</text></g>')
b+=(f'<circle r="6" fill="{AMB}" cx="{LX-14}" cy="{LY}"><animate attributeName="cy" values="{LY+19};{LY+19+6*50}" dur="7s" repeatCount="indefinite"/>'
    f'<animate attributeName="opacity" values="1;1;0" keyTimes="0;.9;1" dur="7s" repeatCount="indefinite"/></circle>'
    f'<text x="{LX-14}" y="{LY-14}" text-anchor="middle" font-size="10" fill="{AMB}">packet</text>')
OUT["hero"]=shell(800,500,b,f"{USER}@indore: ~/layers")

# ---------- 2. ABOUT ----------
U=D["user"]; repos=D["repos"]
stars=sum(r["stargazers_count"] or 0 for r in repos)
cfgp=CFG["projects"]; shipped=len(cfgp)
def kv(i,k,v,c,comma=True,delay=0):
    y=100+i*30
    return (f'<text x="40" y="{y}" font-size="12" fill="{DIM}" text-anchor="end" opacity="0">{i+1:>2}{fade(delay)}</text>'
            f'<text x="60" y="{y}" font-size="15" opacity="0" xml:space="preserve"><tspan fill="{CYA}">  "{k}"</tspan><tspan fill="{DIM}">: </tspan><tspan fill="{c}">{esc(v)}</tspan><tspan fill="{DIM}">{"," if comma else ""}</tspan>{fade(delay)}</text>')
b=f'<rect y="44" width="800" height="34" fill="#0D131A"/><rect x="0" y="44" width="170" height="34" fill="{BG}"/><rect x="0" y="76" width="170" height="2" fill="{GRN}"/>'
b+=f'<text x="18" y="66" font-size="13" fill="{TXT}">about.json</text><text x="150" y="66" font-size="12" fill="{DIM}">●</text>'
rows=[("{",None,None),("name",f'"{CFG["name"]}"',AMB),("focus",'["AI", "Networking", "Scalable systems"]',GRN),("studying",f'"{CFG["studying"]["name"]} · {CFG["studying"]["note"].split("·")[-1].strip()}"',AMB),
      ("shipped",f'{shipped}',MAG),("based_in",f'"{CFG["location"]}"',AMB),("education",f'"{CFG["education"]["degree"]} @ {CFG["education"]["school"]}"',AMB),("}",None,None)]
for i,(k,v,c) in enumerate(rows):
    if v is None: b+=f'<text x="40" y="{100+i*30}" font-size="12" fill="{DIM}" text-anchor="end">{i+1:>2}</text><text x="60" y="{100+i*30}" font-size="15" fill="{DIM}">{k}</text>'
    else: b+=kv(i,k,v,c,comma=(i<6),delay=.3+i*.25)
b+=f'<text x="60" y="360" font-size="13" fill="{DIM}">// {esc(CFG["bio"])}</text>'
# live stat cards
cards=[("REPOS",str(U.get("public_repos") or len(repos) or shipped),GRN),("STARS",str(stars),AMB),("FOLLOWERS",str(U.get("followers") or 0),CYA)]
for i,(l,v,c) in enumerate(cards):
    x=585; y=102+i*78
    b+=(f'<rect x="{x}" y="{y}" width="185" height="64" rx="10" fill="{PANEL}" stroke="{LINE}"/><rect x="{x}" y="{y}" width="4" height="64" rx="2" fill="{c}"/>'
        f'<text x="{x+22}" y="{y+26}" font-size="10" letter-spacing="2" fill="{DIM}">{l}</text><text class="sans" x="{x+22}" y="{y+54}" font-size="30" font-weight="800" fill="{c}">{v}</text>')
    b+=f'<circle cx="{x+166}" cy="{y+18}" r="4" fill="{c}" class="pulse"/>'
b+=f'<text x="585" y="344" font-size="10" fill="{DIM}">● live from GitHub</text>'
OUT["about"]=shell(800,400,b,"~/profile — about.json")

# ---------- 3. LANGUAGES (computed) ----------
L=D["langs"] or CFG["fallback_languages"]
tot=sum(L.values()) or 1
top=sorted(L.items(), key=lambda kv:-kv[1])[:6]
b=label(40,84,"$ git stats --languages",GRN)
b+=f'<text class="sans" x="40" y="136" font-size="40" font-weight="800" fill="{TXT}" letter-spacing="-1">Daily <tspan fill="url(#hg)">drivers.</tspan></text>'
x=40; W=720
for i,(k,v) in enumerate(top):
    w=max(4,W*v/tot); c=LANGCOL.get(k,[GRN,CYA,VIO,AMB,MAG][i%5])
    b+=f'<rect x="{x:.1f}" y="160" width="{w-3:.1f}" height="14" rx="4" fill="{c}" opacity="0"><animate attributeName="opacity" from="0" to="1" begin="{i*.15}s" dur=".4s" fill="freeze"/></rect>'; x+=w
for i,(k,v) in enumerate(top):
    c=LANGCOL.get(k,[GRN,CYA,VIO,AMB,MAG][i%5]); y=212+i*42; pct=100*v/tot
    b+=f'<circle cx="48" cy="{y-5}" r="6" fill="{c}"/><text x="66" y="{y}" font-size="16" font-weight="700" fill="{TXT}">{esc(k)}</text>'
    b+=f'<rect x="230" y="{y-14}" width="420" height="14" rx="7" fill="{PANEL}" stroke="{LINE}"/>'
    b+=f'<rect x="230" y="{y-14}" width="{max(14,420*pct/100):.0f}" height="14" rx="7" fill="{c}"><animate attributeName="width" from="14" to="{max(14,420*pct/100):.0f}" dur="1.1s" begin="{i*.12}s" calcMode="spline" keyTimes="0;1" keySplines=".2 .8 .2 1"/></rect>'
    b+=f'<text x="760" y="{y}" text-anchor="end" font-size="15" fill="{c}">{pct:.1f}%</text>'
b+=f'<text x="40" y="{212+len(top)*42+4}" font-size="11" fill="{DIM}">bytes of code across your public repos · refreshed automatically</text>'
OUT["languages"]=shell(800,212+len(top)*42+34,b,"~/stats — languages")

# ---------- 4. PROJECTS (live stats + your copy) ----------
byname={r["name"].lower():r for r in repos}
proj_files=[]
for i,p in enumerate(cfgp):
    r=byname.get(p["repo"].lower(),{}); lang=r.get("language") or "—"; lc=LANGCOL.get(lang,GRN)
    pushed=r.get("pushed_at"); fresh=bool(pushed) and (datetime.now(timezone.utc)-datetime.fromisoformat(pushed.replace("Z","+00:00"))).days<30
    cc=GRN if fresh else AMB
    b=f'<rect x="0" y="44" width="150" height="186" fill="{PANEL}"/><rect x="150" y="44" width="1" height="186" fill="{LINE}"/>'
    # hex node
    cx,cy=75,138; pts=" ".join(f"{cx+42*math.cos(math.pi/3*k+math.pi/6):.1f},{cy+42*math.sin(math.pi/3*k+math.pi/6):.1f}" for k in range(6))
    b+=f'<polygon points="{pts}" fill="none" stroke="{lc}" stroke-width="2.5"/><polygon points="{pts}" fill="{lc}" opacity=".12" class="pulse"/>'
    b+=f'<text class="sans" x="{cx}" y="{cy+11}" text-anchor="middle" font-size="30" font-weight="800" fill="{TXT}">{i+1:02d}</text>'
    b+=f'<text x="75" y="205" text-anchor="middle" font-size="10" letter-spacing="2" fill="{DIM}">NODE</text>'
    b+=f'<text x="176" y="82" font-size="12" letter-spacing="1" fill="{CYA}">{esc(p.get("stack",""))}</text>'
    b+=f'<text class="sans" x="176" y="128" font-size="40" font-weight="800" fill="{TXT}" letter-spacing="-1">{esc(p["title"])}</text>'
    for j,ln in enumerate(wrap(p.get("tagline") or r.get("description") or "",46)[:2]): b+=f'<text x="176" y="{154+j*21}" font-size="14" fill="{DIM}">{esc(ln)}</text>'
    # live chips
    chips=[(f"● {lang}",lc),(f"★ {r.get('stargazers_count',0)}",AMB),(f"⑂ {r.get('forks_count',0)}",VIO),(f"{'●' if fresh else '○'} pushed {ago(pushed)}",cc)]
    x=176
    for t,c in chips:
        w=len(t)*7.4+18; b+=f'<rect x="{x}" y="196" width="{w:.0f}" height="22" rx="11" fill="none" stroke="{c}" stroke-width="1.2" opacity=".85"/><text x="{x+w/2:.0f}" y="211" text-anchor="middle" font-size="11" fill="{c}">{esc(t)}</text>'; x+=w+8
    b+=f'<text x="760" y="82" text-anchor="end" font-size="12" fill="{GRN}">git clone →</text>'
    fn=f"project-{i+1}.svg"; OUT[f"project-{i+1}"]=shell(800,240,b,f"~/projects/{p['repo']}"); proj_files.append((fn,p))

# ---------- 5. ACTIVITY (live git log) ----------
if D["commits"]:
    b=label(40,84,"$ git log --oneline --all",GRN)
    for i,c in enumerate(D["commits"]):
        y=124+i*34; h=format(abs(hash(c["msg"]+c["at"]))%0xfffffff,"07x")
        b+=(f'<text x="40" y="{y}" font-size="14" opacity="0" xml:space="preserve"><tspan fill="{AMB}">{h}</tspan><tspan fill="{TXT}"> {esc(c["msg"][:52])}</tspan>'
            f'<tspan fill="{DIM}">  ({esc(c["repo"])}, {ago(c["at"])})</tspan>{fade(.3+i*.3)}</text>')
    OUT["activity"]=shell(800,150+len(D["commits"])*34,b,f"~/git — recent commits")

# ---------- 6. ROADMAP (network topology) ----------
R=CFG["roadmap"]; n=len(R); xs=[110+i*(580/(n-1)) for i in range(n)]
b=label(40,84,"$ traceroute future.dev",GRN)+f'<text class="sans" x="40" y="136" font-size="40" font-weight="800" fill="{TXT}" letter-spacing="-1">Up <tspan fill="url(#hg)">next.</tspan></text>'
ys=[230,290,230,290][:n]
for i in range(n-1):
    b+=(f'<line x1="{xs[i]}" y1="{ys[i]}" x2="{xs[i+1]}" y2="{ys[i+1]}" stroke="{LINE}" stroke-width="3"/>'
        f'<line class="flow" x1="{xs[i]}" y1="{ys[i]}" x2="{xs[i+1]}" y2="{ys[i+1]}" stroke="{CYA}" stroke-width="2" stroke-dasharray="6 18" opacity=".8"/>'
        f'<text x="{(xs[i]+xs[i+1])/2}" y="{(ys[i]+ys[i+1])/2-12}" text-anchor="middle" font-size="10" fill="{DIM}">hop {i+1}</text>')
SC={"done":GRN,"active":AMB,"next":DIM}
for i,s in enumerate(R):
    c=SC.get(s["status"],DIM); x,y=xs[i],ys[i]
    if s["status"]=="active": b+=f'<circle cx="{x}" cy="{y}" r="30" fill="{c}" class="pulse"/>'
    b+=f'<circle cx="{x}" cy="{y}" r="24" fill="{PANEL}" stroke="{c}" stroke-width="3"/><text class="sans" x="{x}" y="{y+6}" text-anchor="middle" font-size="16" font-weight="800" fill="{c}">{"✓" if s["status"]=="done" else i+1}</text>'
    b+=f'<text x="{x}" y="{y+52}" text-anchor="middle" font-size="15" font-weight="700" fill="{TXT}">{esc(s["name"])}</text><text x="{x}" y="{y+70}" text-anchor="middle" font-size="11" fill="{DIM}">{esc(s["note"])}</text>'
    b+=f'<text x="{x}" y="{y-38}" text-anchor="middle" font-size="9" letter-spacing="2" fill="{c}">{s["status"].upper()}</text>'
OUT["roadmap"]=shell(800,390,b,"~/network — roadmap.topology")

# ---------- 7. FOOTER (status bar) ----------
now=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
b=f'<rect y="0" width="800" height="150" fill="{BG}"/>'
b+=f'<text class="sans" x="40" y="62" font-size="34" font-weight="800" fill="{TXT}" letter-spacing="-1">Designed in <tspan fill="url(#hg)">Indore.</tspan></text>'
b+=f'<text x="40" y="92" font-size="14" fill="{DIM}">Every layer matters.</text>'
b+=f'<rect y="112" width="800" height="38" fill="{PANEL}"/><rect y="112" width="800" height="1" fill="{LINE}"/>'
b+=f'<rect y="112" width="96" height="38" fill="{GRN}"/><text x="48" y="136" text-anchor="middle" font-size="12" font-weight="800" fill="#06110B" letter-spacing="2">NORMAL</text>'
b+=f'<text x="112" y="136" font-size="12" fill="{TXT}">main</text><text x="160" y="136" font-size="12" fill="{DIM}">·  {esc(USER)}</text>'
b+=f'<circle cx="498" cy="131" r="4" fill="{GRN}" class="pulse"/><text x="760" y="136" text-anchor="end" font-size="12" fill="{DIM}">auto-updated {now}</text>'
OUT["footer"]=shell(800,150,b)

# ---------- write files + README ----------
for old in os.listdir(ASSETS):
    if old.endswith(".svg"): os.remove(os.path.join(ASSETS,old))
for k,v in OUT.items(): open(os.path.join(ASSETS,k+".svg"),"w",encoding="utf-8").write(v)
v=str(int(time.time()))
def img(name,alt,href=None):
    t=f'<img src="./assets/{name}.svg?v={v}" alt="{esc(alt)}" width="100%"/>'
    return f'<p align="center">{f"<a href={chr(34)}{href}{chr(34)}>{t}</a>" if href else t}</p>'
md=[img("hero",f"{CFG['name']}: {' '.join(CFG['headline'])}"),f'<p align="center"><a href="{CFG["website"]}"><b>{CFG["website"].replace("https://","")} →</b></a></p>',
    img("about","About"),img("languages","Languages")]
for i,(fn,p) in enumerate(proj_files): md.append(img(f"project-{i+1}",p["title"],f"https://github.com/{USER}/{p['repo']}"))
if "activity" in OUT: md.append(img("activity","Recent commits"))
md+= [img("roadmap","Roadmap"),img("footer","Designed in Indore")]
open(os.path.join(ROOT,"README.md"),"w",encoding="utf-8").write("\n".join(md)+"\n")
print("built:",", ".join(OUT))
