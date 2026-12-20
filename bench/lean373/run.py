"""Run from bench/lean373 on the same macOS host as Docker Desktop."""

import json
import subprocess
import time
from pathlib import Path

from bench import stats

cmd = [
    "docker",
    "run",
    "--rm",
    "--network=none",
    "--cpus=4",
    "--memory=2g",
    "--memory-swap=2g",
    "--read-only",
    "--tmpfs=/tmp:size=32m",
    "--cap-drop=ALL",
    "--security-opt=no-new-privileges",
    "--pids-limit=128",
    "-v",
    f"{Path('work/mac.json').resolve()}:/tmp/mac.json:ro",
    "scimigo-lean373",
    "python",
]
for workers in ("1", "2", "4"):
    subprocess.run(cmd + ["bench.py", workers], check=True)
cold = []
for i in range(32):
    start = time.perf_counter()
    subprocess.run(cmd + ["cold.py", str(i * 3)], check=True)
    cold.append(1000 * (time.perf_counter() - start))
print(json.dumps(dict(cold=len(cold), **stats(cold))))
