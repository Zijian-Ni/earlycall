"""Turn the public SWE-bench Verified results into one compact file.

    git clone --depth 1 https://github.com/SWE-bench/experiments
    python studies/swebench/build.py path/to/experiments

Each submission becomes a hex bitmap over the 500 tasks: bit i is set when task i was resolved.
Only facts are kept (submission folder, display name, date, which tasks were resolved).
"""

import json
import re
import subprocess
import sys
from pathlib import Path

root = Path(sys.argv[1])
out = Path(__file__).resolve().parents[2] / "docs" / "data" / "swebench-verified.json"
N = 500

subs = {}
for f in sorted((root / "evaluation" / "verified").glob("*/results/results.json")):
    folder = f.parts[-3]
    meta = (f.parents[1] / "metadata.yaml").read_text(encoding="utf-8") if (f.parents[1] / "metadata.yaml").exists() else ""
    m = re.search(r"^\s*name:\s*(.+?)\s*$", meta, re.M)
    name = m.group(1).strip("\"'") if m else folder[9:]
    subs[folder] = (name, folder[:8], set(json.loads(f.read_text())["resolved"]))

solved = sorted(set().union(*(s for _, _, s in subs.values())))
assert len(solved) <= N
rows = []
for folder, (name, date, got) in subs.items():
    bits = sum(1 << i for i, t in enumerate(solved) if t in got)
    rows.append({"id": folder, "name": name, "date": f"{date[:4]}-{date[4:6]}-{date[6:]}", "solved": len(got), "bits": f"{bits:x}"})
rows.sort(key=lambda r: (-r["solved"], r["id"]))
commit = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(
    json.dumps({"source": "https://github.com/SWE-bench/experiments", "commit": commit, "n": N, "everSolved": len(solved), "submissions": rows}, ensure_ascii=False, separators=(",", ":"))
    + "\n",
    encoding="utf-8",
)
print(f"{len(rows)} submissions, {len(solved)} tasks solved at least once, {out.stat().st_size / 1024:.0f} KB")
