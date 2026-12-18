#!/usr/bin/env python3
"""Render sessions.json into a standalone index.html (no external deps)."""
import json, html
from collections import Counter, defaultdict
from datetime import datetime, timedelta

rows = json.load(open("sessions.json"))
PALETTE = ["#2f81f7", "#3fb950", "#d29922", "#f778ba", "#a371f7", "#f85149", "#79c0ff"]
agents = [a for a, _ in Counter(r["agent"] for r in rows).most_common()]
color = {a: PALETTE[i % len(PALETTE)] for i, a in enumerate(agents)}
counts = Counter(r["agent"] for r in rows)

def day(s): return datetime.fromisoformat(s.replace("Z", "+00:00")).date()
days = [day(r["created_at"]) for r in rows]
d0, d1 = min(days), max(days)
# weekly buckets
weeks = []
w = d0 - timedelta(days=d0.weekday())
while w <= d1:
    weeks.append(w); w += timedelta(days=7)
wk = defaultdict(Counter)
for r, d in zip(rows, days):
    wk[d - timedelta(days=d.weekday())][r["agent"]] += 1
wmax = max(sum(c.values()) for c in wk.values())

# bar chart
mx = max(counts.values())
bars = "".join(
    f'<div class="row"><span class="lbl">{html.escape(a)}</span>'
    f'<div class="bar"><div style="width:{counts[a]/mx*100:.1f}%;background:{color[a]}"></div></div>'
    f'<span class="n">{counts[a]}</span></div>' for a in agents)

# timeline (stacked weekly columns)
cols = []
for w in weeks:
    c = wk.get(w, Counter()); stack = ""
    for a in agents:
        if c[a]:
            stack += f'<div style="height:{c[a]/wmax*100:.1f}%;background:{color[a]}" title="{html.escape(a)}: {c[a]}"></div>'
    cols.append(f'<div class="col" title="week of {w}">{stack}</div>')
ticks = "".join(f'<span>{w.strftime("%b %d")}</span>' for w in weeks[::max(1, len(weeks)//8)])

legend = "".join(f'<span><i style="background:{color[a]}"></i>{html.escape(a)}</span>' for a in agents)

# per-agent recent sessions
tables = ""
for a in agents:
    rs = [r for r in rows if r["agent"] == a][-15:][::-1]
    trs = "".join(
        f'<tr><td>{r["created_at"][:16].replace("T"," ")}</td><td>{html.escape(r.get("repository") or "—")}</td>'
        f'<td>{html.escape(r.get("summary") or "")}</td><td class="mono">{r["id"][:8]}</td></tr>' for r in rs)
    tables += f'<details><summary><i style="background:{color[a]}"></i>{html.escape(a)} — {counts[a]} sessions</summary><table><tr><th>Created</th><th>Repository</th><th>Summary</th><th>ID</th></tr>{trs}</table></details>'

page = f"""<!doctype html><meta charset=utf-8><title>Copilot Agents</title>
<style>
body{{font:14px/1.4 -apple-system,Segoe UI,sans-serif;background:#0d1117;color:#e6edf3;margin:0;padding:32px;max-width:1100px}}
h1{{font-weight:600;margin:0 0 4px}} .sub{{color:#8b949e;margin-bottom:28px}}
h2{{font-size:16px;margin:32px 0 12px;color:#8b949e;text-transform:uppercase;letter-spacing:.05em}}
.row{{display:flex;align-items:center;gap:12px;margin:8px 0}} .lbl{{width:180px;text-align:right}} .n{{width:40px;color:#8b949e}}
.bar{{flex:1;height:22px;background:#161b22;border-radius:4px;overflow:hidden}} .bar div{{height:100%;border-radius:4px}}
.tl{{display:flex;align-items:flex-end;gap:2px;height:180px;background:#161b22;border-radius:6px;padding:8px}}
.col{{flex:1;height:100%;display:flex;flex-direction:column-reverse}} .col div{{min-height:2px}}
.ticks{{display:flex;justify-content:space-between;color:#8b949e;font-size:11px;margin-top:4px}}
.legend span{{margin-right:18px}} i{{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px}}
details{{background:#161b22;border-radius:6px;padding:10px 14px;margin:8px 0}} summary{{cursor:pointer;font-weight:600}}
table{{width:100%;border-collapse:collapse;margin-top:10px;font-size:13px}} th,td{{text-align:left;padding:6px 8px;border-top:1px solid #30363d}} th{{color:#8b949e}}
.mono{{font-family:ui-monospace,monospace;color:#8b949e}}
</style>
<h1>Copilot Agents</h1>
<div class=sub>{len(rows)} sessions · {len(agents)} agents · {d0} → {d1} · generated {datetime.now():%Y-%m-%d %H:%M}</div>
<h2>Sessions per agent</h2>{bars}
<h2>Timeline (sessions per week)</h2><div class=tl>{"".join(cols)}</div><div class=ticks>{ticks}</div>
<div class=legend style="margin-top:10px">{legend}</div>
<h2>Recent sessions by agent</h2>{tables}
"""
open("dashboard.html", "w").write(page)
print("wrote dashboard.html")
