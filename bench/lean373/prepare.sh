#!/bin/sh
# Run from the repository root on the benchmark Mac.
set -eu
mkdir -p bench/lean373/work
(
    cd bench/lean373/work
    curl -fLsS --retry 2 https://pub-ae0e951cb13d4628913ced2bc423d839.r2.dev/abstract-algebra-lean4/lean4-4559bdffaddad43e.zip -o course.zip
    curl -fLsS --retry 2 https://github.com/leanprover/lean4/releases/download/v4.16.0/lean-4.16.0-linux_aarch64.tar.zst -o linux.tar.zst
    shasum -a 256 -c - <<'SHA'
4559bdffaddad43ee9ccb68d503ceb764bb96e7f4630edf6246696c7be4caa39  course.zip
0d2fb0488e8a5d679d383d1c846aff5a6d57b27b0ec9d5d9b1396226f2311f87  linux.tar.zst
SHA
    zstd -dc linux.tar.zst >ready.tar
)
PYTHONPATH=src python3 bench/lean373/bench.py
