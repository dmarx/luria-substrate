"""Project-local CI timing snapshot projection, no network at publication time."""
from html import escape
import json
from luria_substrate.publication_templates import HTML

def render_ci_latency(data):
    rows = data["rows"]
    run = int(data["run"])
    parts = ['<h1>CI feedback latency</h1><p>Measured pilot snapshot; not live telemetry. Single runs on separate hosted runners. Bars show test execution, excluding setup and queue; job durations include setup, not queue.</p>',
             f'<p><a href="https://github.com/dmarx/luria-substrate/actions/runs/{run}">Source workflow run {run}</a> · {escape(data["date"])} · <a href="ci-latency.json">Measurement data</a></p>']
    scale = max(r["seconds"] for r in rows)
    for env in ("core", "parity"):
        parts.append(f'<h2>{env.title()} environment</h2>')
        for r in sorted((x for x in rows if x["environment"] == env),key=lambda x: ("unittest","pytest","xdist").index(x["runner"])):
            seconds = r["seconds"]
            label = {"unittest":"Unittest","pytest":"Pytest serial","xdist":"Pytest · 2 workers"}[r["runner"]]
            parts.append(f'<details><summary>{label} — {int(seconds)//60}m {int(seconds)%60:02d}s</summary><p>Job duration: {r["job_seconds"]:.0f}s · {escape(r["conclusion"])} · <a href="https://github.com/dmarx/luria-substrate/actions/runs/{run}/job/{int(r["job_id"])}">Job evidence</a></p></details><svg viewBox="0 0 500 18" width="100%" role="img" aria-label="{label}: {seconds:.0f} seconds"><rect width="500" height="12" rx="3" fill="currentColor" opacity=".08"/><rect width="{500*seconds/scale:.2f}" height="12" rx="3" fill="currentColor" opacity=".6"/></svg>')
    parts.append('<h2>Next comparison</h2><p>Four duration-balanced shards per Python version. No measured result yet. Compare workflow wall time, queue/setup and aggregate runner minutes separately; do not equate lower latency with lower compute cost.</p>')
    return HTML("".join(parts))
