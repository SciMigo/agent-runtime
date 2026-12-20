#!/bin/sh
set -eu
cd "$(dirname "$0")"
sh build.sh >work/build.log 2>&1 || { tail -15 work/build.log;exit 1; }
PYTHONPATH=../../src python3 run.py
