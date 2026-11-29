#!/usr/bin/env python3
"""
Build the "COMMAND CENTER" cards for your GitHub README (gaming HUD style SVGs).

  assets/cc-service.svg    SERVICE RECORD  (repos, stars, followers, contributions, streaks)
  assets/cc-weapons.svg    WEAPON USAGE    (languages, clear bars + percentages)
  assets/cc-battlelog.svg  BATTLE LOG      (last-year contribution heatmap)

Usage:   python scripts/make_command_center.py [github_username]
No pip packages needed (standard library only).
In GitHub Actions it runs automatically every 12 hours (see .github/workflows/command-center.yml).
"""
import datetime as dt
import html
import json
import os
import re
import sys
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets"
USER = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("GH_USER", "raihan014")
TOKEN = os.environ.get("GITHUB_TOKEN", "")

# Used ONLY if the GitHub API is unreachable (snapshot of the account's language mix).
FALLBACK_LANG_PCT = {"Jupyter Notebook": 61.22, "PHP": 15.40, "HTML": 7.44,
                     "Blade": 6.84, "CSS": 6.30, "Python": 2.79}
FALLBACK_STARS = 22

RED, AMBER, ORANGE, GREEN, BLUE, VIOLET = "#FF4655", "#F59E0B", "#F97316", "#10B981", "#3B82F6", "#8B5CF6"
ROW_COLORS = [RED, ORANGE, AMBER, GREEN, BLUE, VIOLET]
HEAT = ["#1A2233", "#4C1D2A", "#8F2233", "#D6384A", "#FF7A45"]


def esc(s):
    return html.escape(str(s), quote=True)


def get(url, api=False):
    headers = {"User-Agent": "command-center-svg"}
    if api:
        headers["Accept"] = "application/vnd.github+json"
        if TOKEN:
            headers["Authorization"] = "Bearer " + TOKEN
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
        return r.read().decode("utf-8", "replace")


# ----------------------------------------------------------------- data
def fetch_calendar():
    page = get(f"https://github.com/users/{USER}/contributions")
    tips = {}
    for m in re.finditer(r'<tool-tip[^>]*\sfor="([^"]+)"[^>]*>([^<]*)</tool-tip>', page):
        c = re.search(r"(\d+)\s+contribution", m.group(2))
        tips[m.group(1)] = int(c.group(1)) if c else 0
    cells = []
    for tag in re.findall(r"<td\b[^>]*ContributionCalendar-day[^>]*>", page):
        date = re.search(r'data-date="([\d-]+)"', tag)
        cid = re.search(r'id="(contribution-day-component-(\d+)-(\d+))"', tag)
        lvl = re.search(r'data-level="(\d)"', tag)
        if not (date and cid and lvl):
            continue
        cells.append({"date": dt.date.fromisoformat(date.group(1)), "row": int(cid.group(2)),
                      "col": int(cid.group(3)), "level": int(lvl.group(1)),
                      "count": tips.get(cid.group(1), 0)})
    cells.sort(key=lambda c: c["date"])
    return cells


def streaks(cells):
    longest = run = 0
    for c in cells:
        run = run + 1 if c["count"] > 0 else 0
        longest = max(longest, run)
    cur, i = 0, len(cells) - 1
    if i >= 0 and cells[i]["count"] == 0:
        i -= 1                      # today may not have contributions yet
    while i >= 0 and cells[i]["count"] > 0:
        cur += 1
        i -= 1
    return cur, longest


def scrape_profile():
    p = get(f"https://github.com/{USER}")
    name = re.search(r'p-name[^>]*>\s*([^<]*?)\s*<', p)
    fol = re.search(r"(\d[\d,]*)\s*</span>\s*followers", p)
    fng = re.search(r"(\d[\d,]*)\s*</span>\s*following", p)
    r = get(f"https://github.com/{USER}?tab=repositories&type=source")
    langs, n = Counter(), 0
    for blk in re.findall(r'<li[^>]*itemprop="owns"[^>]*>(.*?)</li>', r, re.S):
        n += 1
        l = re.search(r'itemprop="programmingLanguage">([^<]*)', blk)
        if l:
            langs[html.unescape(l.group(1)).strip()] += 1
    return {"name": html.unescape(name.group(1)) if name and name.group(1) else USER,
            "followers": int(fol.group(1).replace(",", "")) if fol else 0,
            "following": int(fng.group(1).replace(",", "")) if fng else 0,
            "repos": n, "primary": langs}


def api_data():
    """Better numbers (language bytes + stars). Works in GitHub Actions; may be rate-limited locally."""
    repos = json.loads(get(f"https://api.github.com/users/{USER}/repos?per_page=100&type=owner", True))
    repos = [r for r in repos if not r.get("fork")]
    bytes_by, stars, primary = Counter(), 0, Counter()
    for r in repos:
        stars += r.get("stargazers_count", 0)
        if r.get("language"):
            primary[r["language"]] += 1
        for lang, b in json.loads(get(f"https://api.github.com/repos/{USER}/{r['name']}/languages", True)).items():
            bytes_by[lang] += b
    return {"stars": stars, "bytes": bytes_by, "primary": primary, "repos": len(repos)}


def collect():
    data = scrape_profile()
    data["stars"], data["pct"] = FALLBACK_STARS, dict(FALLBACK_LANG_PCT)
    try:
        a = api_data()
        total = sum(a["bytes"].values()) or 1
        data["pct"] = {k: v * 100 / total for k, v in a["bytes"].most_common()}
        data["stars"], data["repos"] = a["stars"], a["repos"]
        data["primary"] = a["primary"] or data["primary"]
        print("language data: GitHub API")
    except Exception as e:  # rate limit / offline
        print("API unavailable, using snapshot languages:", str(e)[:70])
    cells = fetch_calendar()
    data["cells"] = cells
    data["total"] = sum(c["count"] for c in cells)
    data["active"] = sum(1 for c in cells if c["count"] > 0)
    data["cur"], data["longest"] = streaks(cells)
    best = max(cells, key=lambda c: c["count"]) if cells else None
    data["best"] = best
    return data


# ----------------------------------------------------------------- svg helpers
CSS = """
.mono{font-family:'Segoe UI','Helvetica Neue',Roboto,Arial,sans-serif;font-weight:600;letter-spacing:1px}
.hd{font-weight:700;letter-spacing:2.5px}
.sans{font-family:'Segoe UI','Arial Black',Arial,sans-serif}
.sweep{animation:sweep 6s linear infinite}
@keyframes sweep{0%{transform:translateY(-80px)}100%{transform:translateY(var(--h))}}
.rise{animation:rise .7s ease-out both}
@keyframes rise{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:translateY(0)}}
.grow{transform-box:fill-box;transform-origin:left center;animation:grow 1.1s cubic-bezier(.2,.8,.2,1) both}
@keyframes grow{from{transform:scaleX(0)}to{transform:scaleX(1)}}
.pop{transform-box:fill-box;transform-origin:center;animation:pop .45s ease-out both}
@keyframes pop{from{opacity:0;transform:scale(.3)}to{opacity:1;transform:scale(1)}}
.blink{animation:blink 1.3s steps(1) infinite}
@keyframes blink{50%{opacity:.15}}
.ring{transform-box:fill-box;transform-origin:center;animation:ring 2s ease-out infinite}
@keyframes ring{0%{opacity:.9;transform:scale(.8)}100%{opacity:0;transform:scale(2.2)}}
"""


def frame(W, H, title, right, body):
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="{esc(title)}">
<defs>
<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0B0F19"/><stop offset="1" stop-color="#151A2B"/></linearGradient>
<linearGradient id="scan" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FF4655" stop-opacity="0"/><stop offset=".5" stop-color="#FF4655" stop-opacity=".22"/><stop offset="1" stop-color="#FF4655" stop-opacity="0"/></linearGradient>
<pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse"><path d="M40 0H0V40" fill="none" stroke="#fff" stroke-opacity=".045"/></pattern>
<clipPath id="f"><rect width="{W}" height="{H}" rx="14"/></clipPath>
</defs>
<style>:root{{--h:{H + 40}px}}{CSS}</style>
<g clip-path="url(#f)">
<rect width="{W}" height="{H}" fill="url(#bg)"/><rect width="{W}" height="{H}" fill="url(#grid)"/>
<rect class="sweep" width="{W}" height="80" fill="url(#scan)"/>
<circle class="blink" cx="34" cy="38" r="5" fill="#22C55E"/>
<text class="mono hd" x="50" y="43" font-size="13" letter-spacing="4" fill="{RED}">// {esc(title)}</text>
<text class="mono hd" x="{W-34}" y="43" font-size="12" letter-spacing="3" fill="#CBD5E1" text-anchor="end">{esc(right)}</text>
<rect x="34" y="56" width="{W-68}" height="1" fill="#fff" fill-opacity=".12"/>
{body}
</g>
<rect x="1" y="1" width="{W-2}" height="{H-2}" rx="13" fill="none" stroke="{RED}" stroke-opacity=".45" stroke-width="2"/>
<g stroke="{RED}" stroke-width="3" fill="none" stroke-linecap="square"><path d="M12 34V12H34"/><path d="M{W-34} 12H{W-12}V34"/><path d="M12 {H-34}V{H-12}H34"/><path d="M{W-12} {H-34}V{H-12}H{W-34}"/></g>
</svg>'''


def stamp():
        return dt.datetime.now(dt.timezone(dt.timedelta(hours=6))).strftime("%Y-%m-%d %I:%M %p BDT")


# ----------------------------------------------------------------- card 1: service record
def best_sub(d):
    b = d["best"]
    return f'ON {b["date"].strftime("%b").upper()} {b["date"].day}' if b and b["count"] else "NO DATA YET"


def service_svg(d):
    W, H = 1000, 340
    name = d["name"].upper()
    fs = max(20, min(38, int(330 / (max(len(name), 1) * 0.66))))
    body = [
        f'<text class="sans rise" x="34" y="125" font-size="{fs}" font-weight="900" fill="#fff">{esc(name)}</text>',
        f'<text class="mono rise" x="34" y="156" font-size="16" letter-spacing="2" fill="{RED}" style="animation-delay:.1s">@{esc(USER)}</text>',
        f'<text class="mono rise" x="34" y="196" font-size="12" letter-spacing="3" fill="#CBD5E1" style="animation-delay:.2s">CLASS</text>',
        '<text class="sans rise" x="34" y="222" font-size="18" font-weight="700" fill="#E5E7EB" style="animation-delay:.25s">Bug Hunter · API Builder</text>',
        f'<text class="mono rise" x="34" y="262" font-size="12" letter-spacing="3" fill="#CBD5E1" style="animation-delay:.3s">FOLLOWING</text>',
        f'<text class="sans rise" x="34" y="290" font-size="26" font-weight="800" fill="#fff" style="animation-delay:.35s">{d["following"]}</text>',
    ]
    tiles = [
        ("REPOSITORIES", d["repos"], "PUBLIC", RED),
        ("STARS EARNED", d["stars"], "ACROSS REPOS", AMBER),
        ("FOLLOWERS", d["followers"], "SQUAD SIZE", BLUE),
        ("CONTRIBUTIONS", d["total"], "LAST 365 DAYS", GREEN),
        ("ACTIVE DAYS", d["active"], "WITH 1+ CONTRIBUTION", VIOLET),
        ("BEST DAY", d["best"]["count"] if d["best"] else 0, best_sub(d), ORANGE),
    ]
    tw, th, gap, x0, y0 = 190, 118, 12, 370, 80
    for i, (lab, val, sub, col) in enumerate(tiles):
        x = x0 + (i % 3) * (tw + gap)
        y = y0 + (i // 3) * (th + gap)
        body.append(f'''<g class="rise" style="animation-delay:{0.15 + i * 0.1:.2f}s">
<rect x="{x}" y="{y}" width="{tw}" height="{th}" rx="8" fill="#fff" fill-opacity=".045" stroke="#fff" stroke-opacity=".12"/>
<rect x="{x}" y="{y + 12}" width="4" height="{th - 24}" rx="2" fill="{col}"/>
<text class="mono" x="{x + 20}" y="{y + 30}" font-size="11" letter-spacing="2" fill="#CBD5E1">{lab}</text>
<text class="sans" x="{x + 20}" y="{y + 78}" font-size="46" font-weight="900" fill="#fff">{val}</text>
<text class="mono" x="{x + 20}" y="{y + 102}" font-size="10" letter-spacing="1.5" fill="{col}">{esc(sub)}</text>
</g>''')
    return frame(W, H, "SERVICE RECORD", f"OPERATOR @{USER}", "\n".join(body))


# ----------------------------------------------------------------- card 2: weapon usage
def weapons_svg(d):
    langs = sorted(d["pct"].items(), key=lambda kv: -kv[1])[:6]
    W = 1000
    rowh, top = 50, 92
    H = top + len(langs) * rowh + 52
    body = [f'<text class="mono" x="34" y="80" font-size="11" letter-spacing="2" fill="#A3ABB9">LANGUAGES BY CODE SIZE · PUBLIC REPOSITORIES</text>']
    tx0, tw = 270, 470
    for i, (lang, pct) in enumerate(langs):
        y = top + i * rowh
        col = ROW_COLORS[i % len(ROW_COLORS)]
        w = max(8.0, tw * pct / 100)
        n = d["primary"].get(lang, 0)
        chip = f"{n} REPO{'S' if n != 1 else ''}" if n else "—"
        body.append(f'''<g class="rise" style="animation-delay:{i * 0.08:.2f}s">
<text class="mono" x="34" y="{y + 20}" font-size="13" fill="#A3ABB9">{i + 1:02d}</text>
<text class="sans" x="70" y="{y + 22}" font-size="19" font-weight="700" fill="#fff">{esc(lang)}</text>
<rect x="{tx0}" y="{y + 6}" width="{tw}" height="16" rx="8" fill="#fff" fill-opacity=".07"/>
<rect class="grow" style="animation-delay:{0.2 + i * 0.12:.2f}s" x="{tx0}" y="{y + 6}" width="{w:.1f}" height="16" rx="8" fill="{col}"/>
<text class="sans" x="{tx0 + tw + 82}" y="{y + 22}" font-size="19" font-weight="800" fill="{col}" text-anchor="end">{pct:.1f}%</text>
<text class="mono" x="{W - 34}" y="{y + 21}" font-size="12" letter-spacing="2" fill="#CBD5E1" text-anchor="end">{chip}</text>
</g>''')
    body.append(f'<text class="mono" x="34" y="{H - 22}" font-size="10" letter-spacing="2" fill="#A3ABB9">UPDATED {stamp()} · "N REPOS" = REPOS WHERE THIS IS THE MAIN LANGUAGE</text>')
    return frame(W, H, "WEAPON USAGE", "TOP LANGUAGES", "\n".join(body))


# ----------------------------------------------------------------- card 3: battle log
def battlelog_svg(d):
    cells = d["cells"]
    W = 1000
    step, cs = 17, 13
    ncols = max(c["col"] for c in cells) + 1
    x0, y0 = 62, 104
    H = 340
    body = []
    # month labels
    seen = None
    for c in cells:
        if c["row"] == 0:
            m = c["date"].strftime("%b").upper()
            if m != seen and c["date"].day <= 14 or (seen is None):
                if m != seen:
                    body.append(f'<text class="mono" x="{x0 + c["col"] * step}" y="{y0 - 10}" font-size="10" letter-spacing="1.5" fill="#A3ABB9">{m}</text>')
                    seen = m
    for r, lab in ((1, "MON"), (3, "WED"), (5, "FRI")):
        body.append(f'<text class="mono" x="{x0 - 8}" y="{y0 + r * step + 10}" font-size="9" letter-spacing="1" fill="#A3ABB9" text-anchor="end">{lab}</text>')
    for c in cells:
        x, y = x0 + c["col"] * step, y0 + c["row"] * step
        n = c["count"]
        tip = f'{n} contribution{"s" if n != 1 else ""} on {c["date"].strftime("%b")} {c["date"].day}, {c["date"].year}'
        body.append(f'<rect class="pop" style="animation-delay:{c["col"] * 0.03:.2f}s" x="{x}" y="{y}" width="{cs}" height="{cs}" rx="3" fill="{HEAT[c["level"]]}"><title>{esc(tip)}</title></rect>')
    last = cells[-1]
    lx, ly = x0 + last["col"] * step + cs / 2, y0 + last["row"] * step + cs / 2
    body.append(f'<circle class="ring" cx="{lx}" cy="{ly}" r="9" fill="none" stroke="{RED}" stroke-width="2"/>')
    # summary row
    by = y0 + 7 * step + 38
    best = d["best"]
    months = len({(c["date"].year, c["date"].month) for c in cells if c["count"] > 0})
    stats = [("TOTAL", d["total"], GREEN), ("ACTIVE DAYS", d["active"], VIOLET),
             ("ACTIVE MONTHS", months, AMBER), ("MOST IN A DAY", best["count"] if best else 0, ORANGE)]
    for i, (lab, val, col) in enumerate(stats):
        x = 62 + i * 160
        body.append(f'<text class="mono" x="{x}" y="{by}" font-size="10" letter-spacing="2" fill="#CBD5E1">{lab}</text>')
        body.append(f'<text class="sans" x="{x}" y="{by + 30}" font-size="28" font-weight="900" fill="{col}">{val}</text>')
    # legend
    lgx = W - 34 - 5 * 17 - 80
    body.append(f'<text class="mono" x="{lgx}" y="{by + 28}" font-size="10" letter-spacing="2" fill="#A3ABB9" text-anchor="end">LESS</text>')
    for i, colr in enumerate(HEAT):
        body.append(f'<rect x="{lgx + 10 + i * 17}" y="{by + 17}" width="13" height="13" rx="3" fill="{colr}"/>')
    body.append(f'<text class="mono" x="{lgx + 10 + 5 * 17 + 6}" y="{by + 28}" font-size="10" letter-spacing="2" fill="#A3ABB9">MORE</text>')
    body.append(f'<text class="mono" x="34" y="{H - 18}" font-size="10" letter-spacing="2" fill="#A3ABB9">UPDATED {stamp()}</text>')
    return frame(W, H, "BATTLE LOG", f"{d['total']} CONTRIBUTIONS · LAST 365 DAYS", "\n".join(body))


def main():
    d = collect()
    OUT.mkdir(exist_ok=True)
    (OUT / "cc-service.svg").write_text(service_svg(d), encoding="utf-8")
    (OUT / "cc-weapons.svg").write_text(weapons_svg(d), encoding="utf-8")
    (OUT / "cc-battlelog.svg").write_text(battlelog_svg(d), encoding="utf-8")
    print(f"@{USER}: repos={d['repos']} stars={d['stars']} followers={d['followers']} "
          f"contribs={d['total']} active_days={d['active']}")
    print("Wrote assets/cc-service.svg, cc-weapons.svg, cc-battlelog.svg")


if __name__ == "__main__":
    main()