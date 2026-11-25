"""Splitting bot replies into Discord-sized messages."""

import re

import pytest

from LuraminaKIT.modules.helpers.message_chunking import chunk_message

LIMIT = 200
_FENCE = re.compile(r"^```", re.MULTILINE)


def _words(text: str) -> list[str]:
    """List the words of a text, ignoring fences and layout.

    Args:
        text: Any text.

    Returns:
        Its words, in order.
    """
    return _FENCE.sub(" ", text).split()


@pytest.mark.parametrize("text", ["", "   ", "\n\t\n"])
def test_blank_text_gives_no_chunk(text: str) -> None:
    """Blank text gives nothing to send: Discord rejects empty messages."""
    assert chunk_message(text, LIMIT) == []


def test_text_that_fits_is_unchanged() -> None:
    """A message under the limit is sent as is."""
    assert chunk_message("hello **world**", LIMIT) == ["hello **world**"]


def test_long_prose_respects_the_limit_and_keeps_every_word() -> None:
    """Every chunk fits, and no word is lost or reordered."""
    text = "\n\n".join(f"Paragraph {i}: " + "lorem ipsum " * 12 for i in range(20))

    chunks = chunk_message(text, LIMIT)

    assert len(chunks) > 1
    assert all(len(chunk) <= LIMIT for chunk in chunks)
    assert _words(" ".join(chunks)) == _words(text)


def test_code_block_cut_across_chunks_is_closed_and_reopened() -> None:
    """Each chunk of a long code block is a complete block, in the original language."""
    code = "\n".join(f"value_{i} = compute({i})" for i in range(60))
    text = f"Result:\n```python\n{code}\n```\nDone."

    chunks = chunk_message(text, LIMIT)

    assert len(chunks) > 2
    for chunk in chunks:
        assert len(chunk) <= LIMIT
        assert len(_FENCE.findall(chunk)) % 2 == 0, chunk
    assert all(chunk.startswith("```python\n") for chunk in chunks[1:-1])
    assert _words(" ".join(chunks)).count("value_59") == 1


def test_unbroken_token_is_hard_sliced() -> None:
    """A single token longer than the limit is still cut to fit."""
    chunks = chunk_message("x" * (LIMIT * 3), LIMIT)

    assert all(len(chunk) <= LIMIT for chunk in chunks)
    assert "".join(chunks) == "x" * (LIMIT * 3)
