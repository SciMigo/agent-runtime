"""Offline benchmark for trusted fixtures only. No network listener or learner input."""

import concurrent.futures
import contextlib
import hashlib
import io
import json
import math
import platform
import resource
import runpy
import sys
import time
from pathlib import Path

from agent_runtime import lean

linux = platform.system() == "Linux"
if linux:
    lean.ROOT = Path("/bench")
    lean.install = lambda: Path("/opt/lean")
    lean.command = lambda prefix, lib: [
        str(prefix / "bin/lean"),
        "-j1",
        "-M512",
        "--json",
        "--stdin",
    ]
check = lean.check
cases = []
responses = []
times = []


def record(prefix, module, index, answer):
    start = time.perf_counter()
    if linux and sys.argv[1] != "1":
        # For repeat load sweeps, collect the same fixtures without rerunning serial checks.
        result = reference[len(cases)]
    else:
        result = check(prefix, module, index, answer)
    times.append((time.perf_counter() - start) * 1000)
    cases.append((prefix, module, index, answer))
    responses.append(result)
    return result


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def stats(ms):
    return {f"p{p}_ms": round(sorted(ms)[math.ceil(len(ms) * p / 100) - 1], 1) for p in (50, 95)}


if linux and __name__ == "__main__":
    reference = json.loads(Path("/tmp/mac.json").read_text())


def main():
    lean.check = record
    with contextlib.redirect_stdout(io.StringIO()):
        runpy.run_path("scripts/check-lean.py", run_name="__main__")
    assert len(cases) == 132 and sum(r["passed"] for r in responses) == 96
    if linux:
        assert responses == reference
    else:
        Path("bench/lean373/work/mac.json").write_text(json.dumps(responses))
    if not linux or sys.argv[1] == "1":
        print(
            json.dumps(
                dict(
                    platform=platform.system(),
                    archive=lean.DIGEST,
                    solutions=96,
                    negatives=36,
                    digest=digest(responses),
                    goals=sum("⊢" in r["message"] for r in responses),
                    sequential_correct=stats(times[:96]),
                )
            ),
            flush=True,
        )
    if not linux:
        return

    def measure(i):
        start = time.perf_counter()
        result = check(*cases[i])
        elapsed = (time.perf_counter() - start) * 1000
        assert result == responses[i]
        return elapsed

    n = int(sys.argv[1])
    with concurrent.futures.ThreadPoolExecutor(n) as pool:
        start = time.perf_counter()
        latencies = list(pool.map(measure, range(96)))
        duration = time.perf_counter() - start
    print(
        json.dumps(
            dict(
                workers=n,
                checks=len(latencies),
                **stats(latencies),
                checks_per_s=round(len(latencies) / duration, 2),
                child_peak_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
                cgroup_peak_bytes=int(Path("/sys/fs/cgroup/memory.peak").read_text()),
            )
        )
    )


if __name__ == "__main__":
    main()
