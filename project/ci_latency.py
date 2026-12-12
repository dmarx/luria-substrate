"""Project-local CI timing snapshot projection, no network at publication time."""
from html import escape
import json
from luria_substrate.publication_templates import HTML

def render_ci_latency(data):
    rows = data["rows"]
    run = int(data["run"])
    parts = ['<h1>CI feedback latency</h1><p>Measured pilot snapshot; not live telemetry. Single runs on separate hosted runners. Bars show test execution, excluding setup and queue; job durations include setup, not queue.</p>',
             f'<p><a href="https://github.com/dmarx/luria-substrate/actions/runs/{run}">Source workflow run {run}</a> · {escape(data["date"])} · <a href="ci-latency.json">Measurement data</a></p>']
    history = data.get("history", [])
    if history:
        parts.append('<h2>Main branch feedback latency by measured commit</h2><p>Successful Prototype tests push runs, oldest to newest, equally spaced by observation (not elapsed calendar time). Workflow creation to final update includes queue and orchestration. Failed and canceled runs are excluded; changing suite and runner configurations limit comparability. Select a point for its workflow evidence.</p>')
        maximum = max(240, max(r["seconds"] for r in history))
        top = ((maximum + 59)//60)*60
        def x(i):
            return 48 + 710*i/max(1,len(history)-1)
        def y(seconds):
            return 250 - 220*seconds/top
        svg = ['<svg viewBox="0 0 780 290" width="100%" role="group" aria-label="CI feedback latency trend">']
        for tick in range(0,top+1,60):
            pos=y(tick)
            svg.append(f'<path d="M48 {pos} H758" stroke="currentColor" opacity=".16"/><text x="42" y="{pos+4}" text-anchor="end" font-size="11" fill="currentColor">{tick//60}m</text>')
        svg.append(f'<rect x="48" y="{y(240)}" width="710" height="{y(120)-y(240)}" fill="#258478" opacity=".1"/>')
        svg.append('<polyline fill="none" stroke="#258478" stroke-width="2.5" points="'+ " ".join(f"{x(i)},{y(r['seconds'])}" for i,r in enumerate(history))+'"/>')
        for i,r in enumerate(history):
            label=f"{r['sha'][:7]} · {r['seconds']}s"
            svg.append(f'<a href="https://github.com/dmarx/luria-substrate/actions/runs/{int(r["run"])}" aria-label="{escape(label)}"><circle cx="{x(i)}" cy="{y(r["seconds"])}" r="4" fill="#258478" stroke="currentColor"><title>{escape(label)}</title></circle></a>')
        svg.append('<text x="48" y="277" font-size="11" fill="currentColor">Older measured commits</text><text x="758" y="277" text-anchor="end" font-size="11" fill="currentColor">Latest</text></svg>')
        parts.extend(svg)
        parts.append('<p>Shaded band: 2–4 minute target. Latest observed run: '+str(history[-1]["seconds"])+' seconds.</p><details><summary>Inspect commit-by-commit measurements</summary><table><thead><tr><th>Commit</th><th>Seconds</th><th>Change</th><th>Run</th></tr></thead><tbody>')
        for i,r in enumerate(history):
            sha=escape(r["sha"])
            delta=f'{r["seconds"]-history[i-1]["seconds"]:+.0f}s' if i else "—"
            parts.append(f'<tr><td><a href="https://github.com/dmarx/luria-substrate/commit/{sha}">{sha[:7]}</a></td><td>{r["seconds"]:.0f}</td><td>{delta}</td><td><a href="https://github.com/dmarx/luria-substrate/actions/runs/{int(r["run"])}">{escape(r["created"])}</a></td></tr>')
        parts.append('</tbody></table></details>')
    scale = max(r["seconds"] for r in rows)
    for env in ("core", "parity"):
        parts.append(f'<h2>{env.title()} environment</h2>')
        for r in sorted((x for x in rows if x["environment"] == env),key=lambda x: ("unittest","pytest","xdist").index(x["runner"])):
            seconds = r["seconds"]
            label = {"unittest":"Unittest","pytest":"Pytest serial","xdist":"Pytest · 2 workers"}[r["runner"]]
            parts.append(f'<details><summary>{label} — {int(seconds)//60}m {int(seconds)%60:02d}s</summary><p>Job duration: {r["job_seconds"]:.0f}s · {escape(r["conclusion"])} · <a href="https://github.com/dmarx/luria-substrate/actions/runs/{run}/job/{int(r["job_id"])}">Job evidence</a></p></details><svg viewBox="0 0 500 18" width="100%" role="img" aria-label="{label}: {seconds:.0f} seconds"><rect width="500" height="12" rx="3" fill="currentColor" opacity=".08"/><rect width="{500*seconds/scale:.2f}" height="12" rx="3" fill="currentColor" opacity=".6"/></svg>')
    parts.append('<h2>Next comparison</h2><p>Four duration-balanced shards per Python version. First successful main run recorded in the trend above. Compare workflow wall time, queue/setup and aggregate runner minutes separately; do not equate lower latency with lower compute cost.</p>')
    return HTML("".join(parts))
