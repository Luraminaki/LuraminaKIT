#!/usr/bin/env python3
"""Random quotes drawn from the module's `;`-separated quote files.

Only the byte offset of each data row is kept in memory (8 bytes per quote); a
request seeks to one row and reads it. Files are picked in proportion to their
number of quotes, so every quote is equally likely whichever file holds it.

@author: Luraminaki
"""

import itertools
import logging
import pathlib
import random
from array import array
from typing import ClassVar, Self

import unidecode
from pydantic import BaseModel, ConfigDict

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# The quote files use `;` as a plain separator: `"` inside a field is a literal
# quotation mark (`"Selection" is important...`), not CSV quoting, so rows are split
# by hand rather than through `csv.reader`, which would strip those marks.
SEPARATOR = ";"

_DEFAULT_QUOTE = {
    "quote": "Nothing wrong with a man taking pleasure in his work.",
    "author": "John Doe",
}


class Quote(BaseModel):
    """A single quote parsed from a quote file row.

    `extra='ignore'` lets this be built straight from a row even when the source
    file has extra columns (e.g. FamousQuotes.csv has a GENRE column).

    Attributes:
        quote: The quote text.
        author: The quote's author.
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="ignore")

    quote: str
    author: str


class QuoteFile(BaseModel):
    """Row index of one quote file: its header and where each data row starts.

    Attributes:
        path: The quote file.
        header: Lowercased column names, in file order.
        offsets: Byte offset of every non-blank data row.
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    path: pathlib.Path
    header: tuple[str, ...]
    offsets: array

    @classmethod
    def index(cls, path: pathlib.Path) -> Self | None:
        """Index the data rows of a quote file.

        Args:
            path: The quote file; first line is the header.

        Returns:
            The index, or `None` if the file has no header or no data row.
        """
        offsets = array("Q")
        with path.open("rb") as file:
            header_line = file.readline()
            position = file.tell()
            for line in file:
                if line.strip():
                    offsets.append(position)
                position += len(line)

        if not header_line.strip() or not offsets:
            logger.warning("Quote file %s has no data row -- skipped", path)
            return None

        header = tuple(
            column.strip().lower()
            for column in header_line.decode("utf-8-sig").rstrip("\r\n").split(SEPARATOR)
        )
        return cls(path=path, header=header, offsets=offsets)

    def read_row(self, row: int) -> dict[str, str]:
        """Read one data row.

        Args:
            row: Index of the data row, in `[0, len(offsets))`.

        Returns:
            Column name -> value; columns missing from the row are absent.
        """
        with self.path.open("rb") as file:
            _ = file.seek(self.offsets[row])
            line = file.readline().decode("utf-8").rstrip("\r\n")
        return dict(zip(self.header, line.split(SEPARATOR), strict=False))


class AnyQuotes:
    """Picks random quotes from the quote files configured for this module."""

    def __init__(self, data_dir: pathlib.Path, template: str) -> None:
        """Index every `*.csv` quote file of the module's data folder.

        Args:
            data_dir: The anyquotes module's data folder.
            template: How to render a quote: `<quote>`, `<author>` and `<source_file>`
                are replaced (the module's `template` setting in config.json).
        """
        self.template: str = template
        self.files: list[QuoteFile] = [
            quote_file
            for path in sorted(data_dir.glob("*.csv", case_sensitive=False))
            if (quote_file := QuoteFile.index(path)) is not None
        ]
        self._cum_weights: list[int] = list(
            itertools.accumulate(len(quote_file.offsets) for quote_file in self.files)
        )

    def pretty_quote(self, source_file: str, data_quote: Quote) -> str:
        """Render `data_quote` through this module's configured template.

        Args:
            source_file: Stem of the quote file the quote came from.
            data_quote: The quote to render.

        Returns:
            The rendered quote string.
        """
        return (
            self.template.replace(
                "<quote>", "\n- ".join(unidecode.unidecode(data_quote.quote).split(" - "))
            )
            .replace("<author>", unidecode.unidecode(data_quote.author))
            .replace("<source_file>", unidecode.unidecode(source_file))
        )

    def get_random_quote_from_csv(self) -> str:
        """Pick a quote uniformly among all quotes of all files, and render it.

        Returns:
            The rendered quote, or `''` if no quote file is available.
        """
        if not self.files:
            logger.warning("Quote file folder is either empty or failed to be loaded")
            return ""

        quote_file = random.choices(self.files, cum_weights=self._cum_weights)[0]
        row = quote_file.read_row(random.randrange(len(quote_file.offsets)))
        quote = Quote.model_validate(
            row if row.get("quote") and row.get("author") else _DEFAULT_QUOTE
        )
        return self.pretty_quote(quote_file.path.stem, quote)
