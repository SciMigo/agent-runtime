FROM python:3.11-slim-bookworm@sha256:4ea6e306c0e9dc7a91aacd5d5fe8036676201b72130f0c0f5dfb81570b08c0ed
ADD ready.tar /opt/
RUN mv /opt/lean-4.16.0-linux_aarch64 /opt/lean && /opt/lean/bin/lean --version | grep 'version 4.16.0'
ENV PATH="/opt/lean/bin:${PATH}" PYTHONPATH=/bench PYTHONDONTWRITEBYTECODE=1
WORKDIR /bench
COPY course.zip .
RUN python -m zipfile -e course.zip . && cd Lean4 && lake build Powers IsomorphismTheorems Sylow Ideals Domains
COPY lean.py agent_runtime/lean.py
COPY check-lean.py scripts/check-lean.py
COPY bench.py cold.py ./
USER 65534
