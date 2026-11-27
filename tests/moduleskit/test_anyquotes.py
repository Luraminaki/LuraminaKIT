"""Random quotes of the anyquotes module."""

import random
from collections import Counter
from typing import TYPE_CHECKING

import pytest

from modulesKIT.modules.anyquotes import anyquotes
from modulesKIT.modules.anyquotes.anyquotes import AnyQuotes, QuoteFile
from modulesKIT.modules.anyquotes.api_views import QuotesView
from modulesKIT.modules.helpers.generic_config import AppConfig, DirectoriesConfig, ModuleConfig

if TYPE_CHECKING:
    import pathlib

DRAWS = 5_000


def make_quotes(tmp_path: "pathlib.Path", files: dict[str, str]) -> AnyQuotes:
    """Build the module over a set of quote files.

    Args:
        tmp_path: Where to write the data directory.
        files: File name -> content.

    Returns:
        The module.
    """
    data = tmp_path / "data" / "anyquotes"
    data.mkdir(parents=True)
    for name, content in files.items():
        _ = (data / name).write_text(content, encoding="utf-8")
    return AnyQuotes(data, template="<quote>|<source_file>")


def test_every_quote_is_equally_likely_whatever_its_file(
    tmp_path: "pathlib.Path", monkeypatch: pytest.MonkeyPatch
) -> None:
    """A 9-quote file is drawn 9 times as often as a 1-quote file."""
    big = "QUOTE;AUTHOR\n" + "".join(f"big {i};someone\n" for i in range(9))
    quotes = make_quotes(tmp_path, {"Big.csv": big, "Small.csv": "QUOTE;AUTHOR\nsmall;someone\n"})
    monkeypatch.setattr(anyquotes, "random", random.Random(99))  # the global one is left alone

    sources = Counter(quotes.get_random_quote_from_csv().split("|")[1] for _ in range(DRAWS))

    assert sources["Small"] / DRAWS == pytest.approx(0.1, abs=0.01)


def test_literal_quotation_marks_are_kept(tmp_path: "pathlib.Path") -> None:
    """`"` in the text is a quotation mark, not CSV quoting: it survives."""
    quotes = make_quotes(tmp_path, {"Q.csv": 'QUOTE;AUTHOR\n"Selection" is key.;Owl\n'})

    assert quotes.get_random_quote_from_csv() == '"Selection" is key.|Q'


@pytest.mark.parametrize("content", ["", "QUOTE;AUTHOR\n", "QUOTE;AUTHOR\n\n  \n"])
def test_file_without_quotes_is_skipped(tmp_path: "pathlib.Path", content: str) -> None:
    """Empty and header-only files are left out instead of crashing the module."""
    quotes = make_quotes(tmp_path, {"Empty.csv": content, "Q.csv": "QUOTE;AUTHOR\nhi;me\n"})

    assert [file.path.name for file in quotes.files] == ["Q.csv"]
    assert quotes.get_random_quote_from_csv() == "hi|Q"


def test_no_quote_file_gives_no_quote(tmp_path: "pathlib.Path") -> None:
    """With nothing to draw from, the module answers an empty string."""
    assert make_quotes(tmp_path, {}).get_random_quote_from_csv() == ""


def test_index_keeps_offsets_not_text(tmp_path: "pathlib.Path") -> None:
    """Only row offsets are kept in memory; rows are read back on demand."""
    path = tmp_path / "Q.csv"
    _ = path.write_text("QUOTE;AUTHOR\nfirst;a\n\nsecond;b\n", encoding="utf-8")

    index = QuoteFile.index(path)

    assert index is not None
    assert len(index.offsets) == 2
    assert index.read_row(1) == {"quote": "second", "author": "b"}


async def test_quote_route_without_quote_files_is_an_error(tmp_path: "pathlib.Path") -> None:
    """A module with no quote file answers a readable error, not an empty quote."""
    (tmp_path / "anyquotes").mkdir()
    config = AppConfig(
        directories=DirectoriesConfig(data_directory=str(tmp_path)),
        modules={"anyquotes": ModuleConfig(port=8001)},
    )

    response = await QuotesView(module_name="anyquotes", modules_config=config).quote()

    assert (response.status, response.error) == ("ERROR", "No quote file available")
