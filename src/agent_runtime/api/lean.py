"""Transient Lean-only browser sessions, independent of Python and lab tokens."""

import asyncio
import secrets
import subprocess
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from agent_runtime import lean
from agent_runtime.auth import pairing_manager, terminal_prompt_lock

router = APIRouter()
_sessions: dict[str, str] = {}
_prefix: Path | None = None
_setup = asyncio.Lock()
_checker = asyncio.Semaphore(2)
# Keep existing draft keys while the corresponding worksheets remain unchanged.
_draft_versions = {
    0: "5b898273aa0a589e",
    1: "5b898273aa0a589e",
    2: "5b898273aa0a589e",
    3: "6fdba10c3903ef43",
    4: "e877f8b2425d28a5",
    5: "753249c057395ec3",
    6: "ca3a133a16f49393",
    7: "da40dd1ad446ff5e",
    8: "cdb4079cb74443c0",
    9: "df7b6c9e9f53c437",
    10: "72201a96b2e76b98",
    11: "72201a96b2e76b98",
    12: "517182ab4ef2bb3d",
    13: "517182ab4ef2bb3d",
}


class Worksheet(BaseModel):
    module: int = Field(ge=0, lt=len(lean.STEMS))


class Attempt(Worksheet):
    index: int = Field(ge=0, le=5)
    proof: str = Field(max_length=4000)


def origin(request: Request) -> str:
    site = request.headers.get("origin", "")
    if site not in {
        "https://scimigo.com",
        "https://www.scimigo.com",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    }:
        raise HTTPException(403, "Open the Lean course on SciMigo.")
    return site


def paired(request: Request) -> bool:
    token = _sessions.get(origin(request))
    return bool(
        token
        and secrets.compare_digest(
            request.headers.get("authorization", "").encode(), f"Bearer {token}".encode()
        )
    )


@router.post("/setup")
async def setup(request: Request, body: Worksheet) -> dict[str, object]:
    global _prefix
    site = origin(request)
    if not paired(request):
        if request.headers.get("authorization"):
            raise HTTPException(401, "Reconnect to the runtime.")
        async with terminal_prompt_lock:
            if not await run_in_threadpool(
                pairing_manager.prompt_for_pairing, site, secrets.token_hex(3), "lean"
            ):
                raise HTTPException(403, "Connection declined. Choose setup to try again.")
            _sessions[site] = secrets.token_urlsafe(32)
    token = _sessions[site]
    async with _setup:
        if _prefix is None:
            try:
                _prefix = await run_in_threadpool(lean.install)
            except (OSError, subprocess.SubprocessError, ValueError) as exc:
                print("Lean setup:", exc)
                raise HTTPException(
                    503, "Setup failed. Check the runtime terminal and retry."
                ) from exc
    return {
        "token": token,
        "version": _draft_versions.get(body.module, lean.DIGEST[:16]),
        "tasks": [
            {"name": task["name"], "statement": task["statement"]}
            for task in lean.exercises(body.module)
        ],
    }


@router.post("/check")
async def check(request: Request, body: Attempt) -> dict[str, object]:
    if not paired(request) or _prefix is None:
        raise HTTPException(401, "Reconnect to Lean with setup.")
    if _checker.locked():
        raise HTTPException(429, "Lean is busy. Check again in a moment.")
    async with _checker:
        try:
            return await run_in_threadpool(lean.check, _prefix, body.module, body.index, body.proof)
        except subprocess.TimeoutExpired as exc:
            raise HTTPException(408, "Check timed out. Try a shorter proof.") from exc
        except (ValueError, OSError) as exc:
            raise HTTPException(422, "Check failed. Try a smaller step or restart Lean.") from exc
