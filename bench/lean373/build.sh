#!/bin/sh
set -eu
cd "$(dirname "$0")"
cp ../../src/agent_runtime/lean.py ../../scripts/check-lean.py bench.py cold.py work/
printf '*\n!ready.tar\n!course.zip\n!*.py\n' >work/.dockerignore
docker build --network=none -t scimigo-lean373 -f Dockerfile work
