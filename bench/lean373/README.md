# Offline Linux checker study · SciMigo/scimigo-learn#373

The fixture runner uses the same trusted prefix, tactic filter, Lean invocation flags,
axiom checks and diagnostics as the Mac checker at agent-runtime 4b6e047.
The Linux shim changes the installation directory and the platform command only.
Use only the bundled fixtures. There is no endpoint or service here. The Docker
limits are experimental controls. Public execution still requires #374.

## Reproduce

From this commit on an Apple Silicon Mac with native Lean 4.16.0 or the existing
Mac runtime toolchain setup, Docker Desktop (ARM64), Python 3.11+, zstd and curl:

```sh
sh bench/lean373/prepare.sh
sh bench/lean373/test.sh
```

The first command verifies the archived course and compiler bytes, then runs all
132 cases through the existing Mac sandbox. The second builds a pinned Debian
image without network access during build steps, then runs locally. Both commands
use bench/lean373/work for temporary artifacts. Docker may fetch the base image.
The Linux compiler digest pins the observed official release download.

## Proposed hosted contract v1

POST /api/v1/lean/check with JSON. Example request for the third proof in
Module 00, paused after one tactic:

```json
{"archive":"4559bdffaddad43ee9ccb68d503ceb764bb96e7f4630edf6246696c7be4caa39","module":0,"index":2,"proof":"intro hp"}
```

The archive SHA-256 and zero-based (module 0–15, index 0–5) identify the
exercise. Resolve imports, declaration and checker policy on the server. Accept
only a string of at most 4,000 characters, including empty text to see the
initial goal. Reject extra keys. No client-supplied preamble or file paths.
Return 200 for a graded attempt. Reuse the editor fields:

- `passed` is true only on verification.
- `message` is the existing human-readable verification, first diagnostic,
  outstanding proof state (including ⊢), or policy message. Display as text.
- Optional `line` is one-based relative to the submitted tactics.

For transport or infrastructure failures use an error object with string
`code`, displayable `message`, and boolean `retryable`. Use 409 version_mismatch
(refresh course), 422 invalid_request, 429 busy with Retry-After, 408 timeout
(8-second compiler limit, simplify the input) and 503 unavailable. Never count
these as incorrect work. Drop superseded replies in the editor. Keep proofs
and diagnostics out of request logging. This describes the future integration,
not a deployed API.

## Measurement boundaries

Apple M2 Max, macOS 26.6.2, Docker Desktop Engine 29.8.0, ARM64 Linux, Debian
12 with four virtual CPU equivalents, 2 GiB cgroup memory limit and no swap.
Each job starts a new Lean process with one thread. All data comes from the
pinned release and the repository's negative fixtures. A single serial Linux
pass compares every result object to macOS, including diagnostic text, goal
states and line numbers. Only aggregate results and a digest are committed.
The reference file in ignored work/mac.json contains fixture diagnostics.
No telemetry, student submissions, login or production infrastructure is used.

The warm sweep checks all 96 correct answers in order once per concurrency
level. Service time runs from a thread starting a job through checking the
response, excluding executor wait. Throughput includes scheduling. The 2 and
4 worker runs use the same case collector with stored Mac results during
enumeration only, then recheck every timed proof on Linux. The 1 worker run
includes an untimed parity pass before its sweep. Memory is the cgroup v2
high-water mark including file cache and interpreter for the container's
lifetime, plus the maximum individual compiler RSS from getrusage. Cold
samples launch 32 fresh containers, exercises 1 and 4 per module. They include
Docker CLI startup, Python, Lean and container removal. The local image and
host page cache are warm. Quantiles use nearest rank. Neither sweep includes
network transit, browser debounce or queue delays. Repeat on the intended
host before sizing a production pool.

## Fallback

No runtime default, browser behavior or public deployment changes here.
If hosted checking fails, allow retry or explicit selection of the Mac runtime
or downloaded project. Preserve drafts. Disable the hosted feature flag and
drain its workers if parity, isolation or reliability regresses. Never silently
route local drafts to a hosted checker.

## Results

All 96 reference solutions passed and all 36 rejection fixtures matched.
The response lists matched exactly, including 15 unfinished goal states.
See [aggregate output](results.jsonl) for the canonicalized response digest.

These are local feasibility measurements. Browser WebAssembly work was running
on the same Mac during the study and may have contended for CPU or memory.
The retained sweep ran one Linux benchmark container at a time. Linux records
resident shared compiler mappings in each process's RSS, while the cgroup
accounts charges to that group. Cached pages can have been charged to another
group. A smaller cgroup peak than a compiler RSS is possible. Do not size a
worker from the cgroup number alone.

| Workload | p50 ms | p95 ms | checks/s | peak compiler MiB | cgroup peak MiB |
|---|---:|---:|---:|---:|---:|
| Fresh container, 32 jobs | 449.5 | 703.1 | — | — | — |
| Warm, 1 worker | 122.0 | 333.1 | 6.03 | 217.5 | 72.4 |
| Warm, 2 workers | 122.8 | 431.2 | 12.98 | 216.3 | 124.2 |
| Warm, 4 workers | 119.5 | 218.9 | 25.54 | 216.7 | 193.7 |

The Mac serial correctness pass measured 131.3/338.2 ms p50/p95 for
solutions, versus 122.2/232.3 ms on Linux. The four-worker tail beating two
workers in one sweep is insufficient evidence of a general latency improvement.

Start a private pilot with two slots and four CPU equivalents, cap sustained
arrival at six checks/s (under half measured throughput), and bound queue
length to two pending requests. Budget at least 2 GiB for this pilot and
measure the worst approved workload again under isolation. Keep fresh Lean
processes and prebuilt imports. Defer persistent sessions until #376 measures
actual end-to-end latency. The current data supports proceeding to #374,
not unrestricted public submission.
