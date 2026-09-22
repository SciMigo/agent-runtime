"""Turn a kernel's outputs into content an MCP client can read.

Four conversions decide whether any of this is usable, and all four belong here rather than in
the runtime, which serves a browser (see `docs/mcp.md`):

- **ANSI.** IPython colors its tracebacks, and lab actions run with `FORCE_COLOR=1` because the
  page that started them renders color. A model reads escape codes as noise it pays for.
- **Images.** A figure arrives as base64 `image/png` in a `display_data` output. Passed through
  as image content, a tutor can see the learner's plot.
- **Order.** A cell that alternates explanation and figure is read as a sequence: the line
  above a plot is what says which plot it is. Blocks come back in the order the kernel
  produced them, so that pairing survives the trip.
- **Size.** A tool result is capped - text keeps its head and tail, images are capped in count
  and in bytes - because an accidental `print(range(10**6))`, or one figure of a million
  points, should not fill the client's context.

Kernel outputs come in two shapes: `{"type": ..., "content": {...}}` from `/cell/run`, and the
flatter `{"output_type": ..., "text": ...}` of the streaming endpoint and `docs/protocol.md`.
Both are accepted.
"""

from __future__ import annotations

import re
from typing import Any

from mcp.types import ContentBlock, ImageContent, TextContent

# CSI sequences, which is what colored terminal output and IPython tracebacks contain.
ANSI_PATTERN = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")

MAX_TEXT_CHARS = 12_000
MAX_IMAGES = 4
# Measured on the base64 payload, which is what the client is actually sent: a PNG that encodes
# to a megabyte is roughly 750 KB on disk. A matplotlib figure is tens of kilobytes, so this
# only catches the accidents - a photograph, a poster-sized dpi - which a model cannot read
# anyway. The second limit is what one result may carry in total, however few images that is.
MAX_IMAGE_BYTES = 1_000_000
MAX_IMAGE_BYTES_TOTAL = 2_000_000
IMAGE_MIME_TYPES = ("image/png", "image/jpeg", "image/gif", "image/webp")


def strip_ansi(text: str) -> str:
    """Remove terminal color codes."""
    return ANSI_PATTERN.sub("", text)


def truncate(text: str, limit: int = MAX_TEXT_CHARS) -> str:
    """Keep the head and the tail, which is where the answer usually is."""
    if len(text) <= limit:
        return text
    head = (limit * 2) // 3
    tail = limit - head
    omitted = len(text) - head - tail
    return f"{text[:head]}\n\n[... {omitted:,} characters omitted ...]\n\n{text[-tail:]}"


def render_execution(result: dict[str, Any]) -> list[ContentBlock]:
    """Render a `/cell/run` response.

    A traceback is not a failure of this tool: the learner's code raising is the thing a tutor
    exists to read, so it comes back as ordinary content.
    """
    items: list[str | ImageContent] = []

    for output in result.get("outputs") or []:
        if not isinstance(output, dict):
            continue
        kind = str(output.get("type") or output.get("output_type") or "")
        content = output.get("content")
        body: dict[str, Any] = content if isinstance(content, dict) else output

        if kind == "stream":
            items.append(str(body.get("text", "")))
        elif kind in ("result", "execute_result", "display_data"):
            data = body.get("data")
            if not isinstance(data, dict):
                continue
            image = _image(data)
            items.append(image if image is not None else _plain_text(data))
        elif kind == "error":
            items.append(_error_text(body))

    error = result.get("error")
    if isinstance(error, dict):
        items.append(_error_text(error))

    blocks = _blocks(items)
    if not blocks:
        # Content of some kind, always: an empty result reads like a broken tool.
        count = result.get("execution_count")
        ran = f" (execution count {count})" if count is not None else ""
        blocks.append(TextContent(type="text", text=f"The code ran and produced no output{ran}."))

    return blocks


def _blocks(items: list[str | ImageContent]) -> list[ContentBlock]:
    """Apply the limits to outputs that are already in the kernel's order, and keep them in it."""
    kept: list[str | ImageContent] = []
    remaining_bytes = MAX_IMAGE_BYTES_TOTAL
    shown = 0
    withheld = 0

    for item in items:
        if isinstance(item, str):
            _add_text(kept, item)
        elif (reason := _too_large(item, remaining_bytes)) is not None:
            # In place, not at the end: the text around it is what says which figure this was.
            _add_text(kept, f"\n[{reason}]\n")
        elif shown >= MAX_IMAGES:
            withheld += 1
        else:
            kept.append(item)
            shown += 1
            remaining_bytes -= len(item.data)

    runs = [strip_ansi(item).strip() if isinstance(item, str) else item for item in kept]
    texts = [run for run in runs if isinstance(run, str) and run]
    shares = iter(_shares([len(text) for text in texts], MAX_TEXT_CHARS))

    blocks: list[ContentBlock] = []
    for run in runs:
        if not isinstance(run, str):
            blocks.append(run)
        elif run:
            blocks.append(TextContent(type="text", text=truncate(run, next(shares))))

    if withheld:
        blocks.append(TextContent(type="text", text=f"[{withheld} further image(s) not shown]"))

    return blocks


def _shares(lengths: list[int], budget: int) -> list[int]:
    """Divide the text budget between runs, so a runaway loop cannot swallow the line before it.

    Shortest first, each taking an equal share of what is left: a run that needs less than its
    share is kept whole and hands the rest back, so only the runs that are actually long are
    truncated. One run gets the whole budget, which is the common case.
    """
    shares = [0] * len(lengths)
    remaining = budget
    left = len(lengths)
    for index in sorted(range(len(lengths)), key=lambda i: lengths[i]):
        shares[index] = min(lengths[index], remaining // left)
        remaining -= shares[index]
        left -= 1
    return shares


def _too_large(image: ImageContent, remaining_bytes: int) -> str | None:
    """Why this image cannot be returned, in words a model can pass on, or None if it can."""
    size = len(image.data)
    if size > MAX_IMAGE_BYTES:
        return (
            f"{image.mime_type} image of {_mb(size)} not shown: one image may be "
            f"{_mb(MAX_IMAGE_BYTES)}. A smaller figure size or dpi returns it"
        )
    if size > remaining_bytes:
        return (
            f"{image.mime_type} image of {_mb(size)} not shown: a result may carry "
            f"{_mb(MAX_IMAGE_BYTES_TOTAL)} of images, and the earlier ones used it"
        )
    return None


def _mb(size: int) -> str:
    return f"{size / 1_000_000:.1f} MB"


def _add_text(kept: list[str | ImageContent], text: str) -> None:
    """Join text to the text before it: consecutive output is one block, not one block a line."""
    if kept and isinstance(kept[-1], str):
        kept[-1] += text
    else:
        kept.append(text)


def _image(data: dict[str, Any]) -> ImageContent | None:
    for mime in IMAGE_MIME_TYPES:
        payload = data.get(mime)
        if isinstance(payload, str) and payload.strip():
            # Jupyter wraps base64 payloads; a client wants them unwrapped.
            return ImageContent(
                type="image",
                data="".join(payload.split()),
                mime_type=mime,
            )
    return None


def _plain_text(data: dict[str, Any]) -> str:
    """The text of a result, preferring the representation meant for reading."""
    for mime in ("text/plain", "text/markdown"):
        value = data.get(mime)
        if isinstance(value, str):
            return value if value.endswith("\n") else value + "\n"
    for mime, value in data.items():
        if isinstance(value, str) and mime.startswith("text/"):
            return value if value.endswith("\n") else value + "\n"
    return ""


def _error_text(error: dict[str, Any]) -> str:
    """A traceback if the kernel sent one, else the exception line."""
    traceback = error.get("traceback")
    if isinstance(traceback, list) and traceback:
        return "\n".join(str(line) for line in traceback) + "\n"
    ename = str(error.get("ename", "Error"))
    evalue = str(error.get("evalue", ""))
    return f"{ename}: {evalue}\n" if evalue else f"{ename}\n"
