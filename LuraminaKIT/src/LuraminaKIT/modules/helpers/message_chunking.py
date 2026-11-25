#!/usr/bin/env python3
"""Splits long text into Discord-sized chunks without cutting through markdown structure."""

import re

from langchain_text_splitters import MarkdownTextSplitter

DISCORD_MAX_MESSAGE_LENGTH = 2000

# A code fence opening or closing at the start of a line; group 1 is the language tag.
_FENCE = re.compile(r"^```(\S*)", re.MULTILINE)
# Longest language tag carried over when a code block is reopened in the next chunk.
_MAX_TAG_LENGTH = 20
# Room kept in every chunk for a reopened fence ("```" + tag + "\n") and a closing one
# ("\n```"), so balancing fences never pushes a chunk over the limit.
_FENCE_RESERVE = len("```\n") + _MAX_TAG_LENGTH + len("\n```")


def chunk_message(text: str, max_length: int = DISCORD_MAX_MESSAGE_LENGTH) -> list[str]:
    """Split `text` into chunks Discord will accept, preferring markdown-aware boundaries.

    Uses `langchain_text_splitters.MarkdownTextSplitter` so headers, code fences, and
    lists aren't split blindly mid-token the way a naive `text[:n]` slice would. Any
    piece the splitter still leaves too long (e.g. one unbroken oversized token) is
    hard-sliced as a last resort. A code block cut across chunks is closed at the end
    of one chunk and reopened (same language tag) at the start of the next, so Discord
    renders every chunk's code as code.

    Args:
        text: The text to split.
        max_length: Maximum length of each returned chunk. Defaults to Discord's
            2000-character message limit.

    Returns:
        `[]` for blank text (Discord rejects empty messages), `[text]` unchanged if it
        already fits, otherwise the split chunks in order, each at most `max_length`.
    """
    if not text.strip():
        return []
    if len(text) <= max_length:
        return [text]

    budget = max_length - _FENCE_RESERVE
    splitter = MarkdownTextSplitter(chunk_size=budget, chunk_overlap=0)
    pieces = [
        chunk[i : i + budget]
        for chunk in splitter.split_text(text)
        for i in range(0, len(chunk), budget)
    ]
    return _balance_fences(pieces)


def _balance_fences(pieces: list[str]) -> list[str]:
    """Close code blocks left open at the end of a piece and reopen them in the next.

    Args:
        pieces: Consecutive pieces of one message.

    Returns:
        The pieces, each holding only complete code blocks.
    """
    balanced: list[str] = []
    open_tag: str | None = None  # language tag of the block left open, if any
    for piece in pieces:
        prefix = "" if open_tag is None else f"```{open_tag}\n"
        for fence in _FENCE.finditer(piece):
            open_tag = fence.group(1)[:_MAX_TAG_LENGTH] if open_tag is None else None
        suffix = "" if open_tag is None else "\n```"
        balanced.append(f"{prefix}{piece}{suffix}")
    return balanced
