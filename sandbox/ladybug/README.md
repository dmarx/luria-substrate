# LadybugDB experiment #175 — first baseline

Disposable branch, no runtime dependency or journal change. Pin Luria
6a9d8369, Nucleation 8c02008, Ladybug 0.23.0. The inspected Luria exporter
is SQLite-only, so reuse its exact export as the staging source rather than
reparse documents for the graph. Import all scheme documents, bodies,
frontmatter, fields and raw edges; local edges projected generically and
three named relationship tables. Citations and journals remain in the
staging export and are not graph-projected in this milestone. Unresolved
or external edge rows remain addressable as raw nodes. No new native
identity or historical semantics implied.

Four initial consumers: argument pairs, premise witness triples,
undercut witness triples, full agent backlog ordering. Independent oracle
is #125 source scan with published outline/top15 checks. Warm paired SQL
control uses existing export as-is, not tuned indexing. SQL control and
Ladybug read same normalized export, exact comparisons independent of
both. Record all failures, exact input hashes, raw timings, dependency
versions and resource measurements. Graph import timing includes full
parity checks; separate in next round. No claim of streaming from first
row timing. No performance verdict from first run.

Next: verify run, investigate mismatch rather than adjust oracle silently,
add matched indexed SQL control, reopen and edit trace; then native B/D
projection and partial split coverage. Hybrid C conditional on demonstrated
maintenance need. See #175. No deployment/merge intended.
