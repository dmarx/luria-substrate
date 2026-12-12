"""Verify installed successor prefix against the frozen archive and manifest."""
import json
import subprocess
import sys
from pathlib import Path
from luria_substrate.journal import entries, _hash

manifest = json.loads(Path("reports/history-migration-manifest.json").read_text())
root = Path(sys.argv[1])
chain = entries(root)
assert len(chain) >= manifest["source_head"] == 89
chain = chain[:manifest["source_head"]]
for e, item in zip(chain, manifest["entries"]):
    assert e.digest == item["migrated_digest"]
    assert e.transaction_id == item["id"]
    old = subprocess.check_output(["git", "show", manifest["source_commit"] + ":record/transactions/" + e.path.name])
    assert _hash(old) == item["original_digest"]
    data = json.loads(old)
    assert all(data[k] == e.data[k] for k in ("actor", "reason", "expected_head", "commands"))
    assert data.get("recorded_at") == e.data["recorded_at"]
assert chain[-1].digest == manifest["successor_digest"]
print(json.dumps({"verified_prefix": len(chain), "digest": chain[-1].digest}))
