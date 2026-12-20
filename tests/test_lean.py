"""Lean setup grants no general execution privileges."""

import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from agent_runtime import lean
from agent_runtime.api import lean as api
from agent_runtime.server import app

SITE = "https://scimigo.com"
ATTEMPT = {"module": 0, "index": 0, "proof": "rfl"}


def test_lean_pairing_is_separate_and_origin_bound(monkeypatch):
    monkeypatch.setattr("agent_runtime.auth.settings.require_pairing", True)
    monkeypatch.setattr(api, "_sessions", {})
    monkeypatch.setattr(api, "_prefix", None)
    monkeypatch.setattr(lean, "install", lambda: Path("/test"))
    monkeypatch.setattr(
        lean, "exercises", lambda m: [{"name": "a", "statement": "theorem a", "prefix": "private"}]
    )
    monkeypatch.setattr(lean, "check", lambda *args: {"passed": True})
    with TestClient(app, headers={"Origin": SITE}) as client:
        assert client.post("/lean/check", json=ATTEMPT).status_code == 401
        with patch.object(api.pairing_manager, "prompt_for_pairing", return_value=False):
            assert client.post("/lean/setup", json={"module": 0}).status_code == 403
        with patch.object(api.pairing_manager, "prompt_for_pairing", return_value=True):
            data = client.post("/lean/setup", json={"module": 0}).json()
        assert data["tasks"] == [{"name": "a", "statement": "theorem a"}]
        client.headers["Authorization"] = "Bearer " + data["token"]
        assert client.post("/lean/check", json=ATTEMPT).json()["passed"]
        assert client.get("/runtime/whoami").status_code == 403
        for module, version in enumerate(
            ["5b898273aa0a589e"] * 3
            + [
                "6fdba10c3903ef43",
                "e877f8b2425d28a5",
                "753249c057395ec3",
                "ca3a133a16f49393",
                "da40dd1ad446ff5e",
                "cdb4079cb74443c0",
                "df7b6c9e9f53c437",
                "72201a96b2e76b98",
                "72201a96b2e76b98",
                "517182ab4ef2bb3d",
                "517182ab4ef2bb3d",
                lean.DIGEST[:16],
                lean.DIGEST[:16],
            ]
        ):
            assert client.post("/lean/setup", json={"module": module}).json()["version"] == version
        for key, value in [("proof", "x" * 4001), ("index", 6), ("module", 16)]:
            assert client.post("/lean/check", json={**ATTEMPT, key: value}).status_code == 422
        client.headers["Origin"] = "https://www.scimigo.com"
        assert client.post("/lean/check", json=ATTEMPT).status_code == 401
        client.headers["Origin"] = "https://example.org"
        assert client.post("/lean/setup", json={"module": 0}).status_code == 403


@pytest.mark.parametrize(
    "proof", ["sorry", "admit", "rfl\n#eval 1", "run_tac x", "axiom h : False"]
)
def test_reject_non_tactics(monkeypatch, proof):
    monkeypatch.setattr(lean, "exercises", lambda m: [{}])
    with patch.object(subprocess, "run") as run:
        assert not lean.check(Path("/test"), 0, 0, proof)["passed"]
        run.assert_not_called()
