"""An HTTP client for a runtime that is already serving on loopback.

The MCP adapter owns no kernels, environments or runs; it asks the runtime process that does.
That is the point: a second process importing `kernel_manager` would get its own kernels, so a
tutor would not see the cell the learner just ran in the browser (see `docs/mcp.md`).

This client is not a browser. It sends no `Origin` header, which is exactly how the runtime
tells it apart from a page: it authenticates with a local client token instead of a paired
origin's (see `agent_runtime.local_tokens`).

Waiting is the subtle part. `/cell/run` answers only once the cell is finished, so the read
timeout here is a bound on the learner's code, not on the network, and running out of it means
something quite different from a runtime that is not there: the kernel is still working. The
two come back as different exceptions, because the tool has to say different things about them.
"""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx

from agent_runtime.config import settings

logger = logging.getLogger(__name__)

# A cell can legitimately take minutes: a fit, an install, a download. Ten of them is long
# enough that hitting this limit is worth reporting, and short enough that a client is not left
# holding a call no one will ever answer. `AGENT_RUNTIME_MCP_TIMEOUT` raises it for a lab whose
# work is slower than that.
DEFAULT_TIMEOUT = 600.0

# Connecting to loopback either happens at once or is not going to happen, so this stays short:
# it is how quickly "no runtime is listening" can be said.
CONNECT_TIMEOUT = 5.0

# For calls that ask the runtime about itself. They must not queue behind a running cell.
QUICK_TIMEOUT = 10.0


class RuntimeUnavailableError(Exception):
    """No runtime is listening."""


class RuntimeTimeoutError(Exception):
    """A runtime is there and has not answered yet, which for `/cell/run` means still running."""

    def __init__(self, seconds: float, detail: str = "") -> None:
        super().__init__(detail or f"No answer within {seconds:.0f} seconds.")
        self.seconds = seconds


class RuntimeRejectedError(Exception):
    """The runtime answered, and said no."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


def default_base_url() -> str:
    """Where the runtime is expected to be listening."""
    from_env = os.environ.get("AGENT_RUNTIME_URL")
    if from_env:
        return from_env.rstrip("/")
    return f"http://{settings.host}:{settings.port}"


def default_timeout() -> float:
    """How long to wait for the runtime, which is mostly how long a cell may run."""
    from_env = os.environ.get("AGENT_RUNTIME_MCP_TIMEOUT")
    if not from_env:
        return DEFAULT_TIMEOUT
    try:
        seconds = float(from_env)
    except ValueError:
        seconds = 0.0
    if seconds <= 0:
        logger.warning(
            "Ignoring AGENT_RUNTIME_MCP_TIMEOUT=%r: it must be a number of seconds.", from_env
        )
        return DEFAULT_TIMEOUT
    return seconds


class RuntimeClient:
    """Calls the localhost protocol on behalf of an MCP client."""

    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        timeout: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = (base_url or default_base_url()).rstrip("/")
        self._token = token
        self._timeout = default_timeout() if timeout is None else timeout
        self._transport = transport
        self._client: httpx.AsyncClient | None = None

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            headers = {"Accept": "application/json"}
            if self._token:
                headers["Authorization"] = f"Bearer {self._token}"
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers=headers,
                timeout=httpx.Timeout(self._timeout, connect=CONNECT_TIMEOUT),
                transport=self._transport,
            )
        return self._client

    async def request(
        self,
        method: str,
        path: str,
        json: Any = None,
        timeout: float | None = None,
    ) -> Any:
        """Call the runtime, or raise one of the three errors above."""
        waited = self._timeout if timeout is None else timeout
        per_call: Any = (
            httpx.USE_CLIENT_DEFAULT
            if timeout is None
            else httpx.Timeout(timeout, connect=CONNECT_TIMEOUT)
        )
        try:
            response = await self._http().request(method, path, json=json, timeout=per_call)
        except httpx.ConnectTimeout as error:
            # Loopback that does not accept is not a runtime that is thinking.
            raise RuntimeUnavailableError(str(error)) from error
        except httpx.TimeoutException as error:
            raise RuntimeTimeoutError(waited, str(error)) from error
        except httpx.RequestError as error:
            raise RuntimeUnavailableError(str(error)) from error

        if response.status_code >= 400:
            raise RuntimeRejectedError(response.status_code, _detail(response))

        if not response.content:
            return None
        try:
            return response.json()
        except ValueError:
            return response.text

    async def get(self, path: str) -> Any:
        return await self.request("GET", path)

    async def post(self, path: str, json: Any = None) -> Any:
        return await self.request("POST", path, json=json)

    async def whoami(self) -> dict[str, str] | None:
        """The principal and scope this client holds, or None if the runtime cannot say."""
        try:
            identity = await self.request("GET", "/runtime/whoami", timeout=QUICK_TIMEOUT)
        except (RuntimeUnavailableError, RuntimeTimeoutError, RuntimeRejectedError):
            return None
        return identity if isinstance(identity, dict) else None

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None


def _detail(response: httpx.Response) -> str:
    """The runtime's own error message, which is worth more than the status code alone."""
    try:
        body = response.json()
    except ValueError:
        return response.text.strip() or f"HTTP {response.status_code}"
    if isinstance(body, dict) and body.get("detail"):
        return str(body["detail"])
    return response.text.strip() or f"HTTP {response.status_code}"
