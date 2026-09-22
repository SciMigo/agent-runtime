"""Tests for turning kernel outputs into MCP content."""

from agent_runtime.mcp.render import (
    MAX_IMAGE_BYTES,
    MAX_IMAGE_BYTES_TOTAL,
    MAX_IMAGES,
    MAX_TEXT_CHARS,
    render_execution,
    strip_ansi,
)


def png(data: str = "iVBORw0KGgo=") -> dict:
    return {"type": "display_data", "content": {"data": {"image/png": data}}}


class TestText:
    def test_stream_output_becomes_text(self):
        blocks = render_execution(
            {"outputs": [{"type": "stream", "content": {"name": "stdout", "text": "hello\n"}}]}
        )

        assert [b.type for b in blocks] == ["text"]
        assert blocks[0].text == "hello"

    def test_a_result_uses_its_readable_representation(self):
        blocks = render_execution(
            {"outputs": [{"type": "result", "content": {"data": {"text/plain": "42"}}}]}
        )

        assert blocks[0].text == "42"

    def test_the_documented_flat_shape_is_accepted_too(self):
        blocks = render_execution(
            {
                "outputs": [
                    {"output_type": "stream", "name": "stdout", "text": "one\n"},
                    {"output_type": "execute_result", "data": {"text/plain": "two"}},
                ]
            }
        )

        assert blocks[0].text == "one\ntwo"

    def test_a_cell_with_no_output_still_says_something(self):
        blocks = render_execution({"outputs": [], "error": None, "execution_count": 3})

        assert len(blocks) == 1
        assert "no output" in blocks[0].text

    def test_long_output_is_truncated_from_the_middle(self):
        blocks = render_execution(
            {"outputs": [{"type": "stream", "content": {"text": "x" * 40_000}}]}
        )

        text = blocks[0].text
        assert len(text) < 40_000
        assert "characters omitted" in text
        assert text.startswith("x") and text.endswith("x")

    def test_short_output_is_left_alone(self):
        body = "y" * (MAX_TEXT_CHARS - 10)
        blocks = render_execution({"outputs": [{"type": "stream", "content": {"text": body}}]})

        assert blocks[0].text == body


class TestErrors:
    def test_a_traceback_comes_back_as_content_not_a_failure(self):
        blocks = render_execution(
            {
                "outputs": [],
                "success": False,
                "error": {
                    "ename": "ValueError",
                    "evalue": "bad",
                    "traceback": ["Traceback (most recent call last)", "ValueError: bad"],
                },
            }
        )

        assert "ValueError: bad" in blocks[0].text

    def test_terminal_colors_are_stripped(self):
        blocks = render_execution(
            {
                "outputs": [],
                "error": {
                    "ename": "ValueError",
                    "evalue": "bad",
                    "traceback": ["\x1b[0;31mValueError\x1b[0m: bad"],
                },
            }
        )

        assert "\x1b" not in blocks[0].text
        assert blocks[0].text == "ValueError: bad"

    def test_an_error_without_a_traceback_still_reads(self):
        blocks = render_execution({"outputs": [], "error": {"ename": "KeyError", "evalue": "k"}})

        assert blocks[0].text == "KeyError: k"

    def test_strip_ansi_leaves_ordinary_text(self):
        assert strip_ansi("plain text") == "plain text"


class TestImages:
    def test_a_figure_comes_back_as_an_image(self):
        blocks = render_execution({"outputs": [png()]})

        assert [b.type for b in blocks] == ["image"]
        assert blocks[0].mime_type == "image/png"
        assert blocks[0].data == "iVBORw0KGgo="

    def test_wrapped_base64_is_unwrapped(self):
        blocks = render_execution({"outputs": [png("iVBO\nRw0K\nGgo=")]})

        assert blocks[0].data == "iVBORw0KGgo="

    def test_too_many_images_are_capped_and_counted(self):
        blocks = render_execution({"outputs": [png()] * (MAX_IMAGES + 2)})

        assert sum(b.type == "image" for b in blocks) == MAX_IMAGES
        assert "2 further image" in blocks[-1].text


class TestOrder:
    def test_an_image_keeps_its_place_before_the_text_that_follows_it(self):
        blocks = render_execution(
            {"outputs": [png(), {"type": "stream", "content": {"text": "plotting\n"}}]}
        )

        assert [b.type for b in blocks] == ["image", "text"]

    def test_explanations_stay_with_their_own_figures(self):
        def says(text: str) -> dict:
            return {"type": "stream", "content": {"text": text}}

        blocks = render_execution(
            {"outputs": [says("first\n"), png("AAAA"), says("second\n"), png("BBBB")]}
        )

        assert [b.type for b in blocks] == ["text", "image", "text", "image"]
        assert [blocks[0].text, blocks[1].data, blocks[2].text, blocks[3].data] == [
            "first",
            "AAAA",
            "second",
            "BBBB",
        ]

    def test_consecutive_text_is_one_block(self):
        blocks = render_execution(
            {
                "outputs": [
                    {"type": "stream", "content": {"text": "one\n"}},
                    {"type": "stream", "content": {"text": "two\n"}},
                    png(),
                ]
            }
        )

        assert [b.type for b in blocks] == ["text", "image"]
        assert blocks[0].text == "one\ntwo"

    def test_a_traceback_after_a_figure_comes_after_it(self):
        blocks = render_execution(
            {
                "outputs": [png()],
                "error": {"ename": "ValueError", "evalue": "bad", "traceback": ["ValueError: bad"]},
            }
        )

        assert [b.type for b in blocks] == ["image", "text"]
        assert blocks[1].text == "ValueError: bad"

    def test_the_text_budget_is_shared_between_runs(self):
        long_run = {"type": "stream", "content": {"text": "x" * 40_000}}
        blocks = render_execution(
            {"outputs": [{"type": "stream", "content": {"text": "keep me\n"}}, png(), long_run]}
        )

        assert [b.type for b in blocks] == ["text", "image", "text"]
        # The runaway loop is truncated; the line that introduced the figure is not.
        assert blocks[0].text == "keep me"
        assert "characters omitted" in blocks[2].text
        assert sum(len(b.text) for b in blocks if b.type == "text") < MAX_TEXT_CHARS * 1.1


class TestImageSize:
    def test_one_huge_figure_is_replaced_by_its_size(self):
        blocks = render_execution({"outputs": [png("A" * (MAX_IMAGE_BYTES + 1))]})

        assert [b.type for b in blocks] == ["text"]
        assert "image/png" in blocks[0].text
        assert "not shown" in blocks[0].text

    def test_the_note_stays_where_the_figure_was(self):
        blocks = render_execution(
            {
                "outputs": [
                    png("A" * (MAX_IMAGE_BYTES + 1)),
                    {"type": "stream", "content": {"text": "after\n"}},
                    png("BBBB"),
                ]
            }
        )

        assert [b.type for b in blocks] == ["text", "image"]
        assert blocks[0].text.index("not shown") < blocks[0].text.index("after")
        assert blocks[1].data == "BBBB"

    def test_images_together_cannot_exceed_the_result_budget(self):
        each = "A" * (MAX_IMAGE_BYTES_TOTAL // 2 - 1)
        blocks = render_execution({"outputs": [png(each), png(each), png(each)]})

        returned = [b for b in blocks if b.type == "image"]
        assert len(returned) == 2
        assert sum(len(b.data) for b in returned) <= MAX_IMAGE_BYTES_TOTAL
        assert "not shown" in blocks[-1].text

    def test_an_ordinary_figure_is_untouched(self):
        payload = "A" * 40_000
        blocks = render_execution({"outputs": [png(payload)]})

        assert [b.type for b in blocks] == ["image"]
        assert blocks[0].data == payload
