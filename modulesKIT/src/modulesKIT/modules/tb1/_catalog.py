#!/usr/bin/env python3
"""What tb1's catalogs (`characters`/`monsters`/`items`/`buddy`) have in common.

- `normalize`: the lookup key of a name or a user query;
- `render_grid`: a listing as monospaced name grids that fit Discord messages;
- `load_entries`: a `<name>: {fields}` data file as validated entries;
- `AxisIndex`: names grouped by one attribute (rarity, type, category...);
- `NameIndexedCatalog`: name lookup, plus `answer`, the query flow every catalog
  command follows (usage hint / `random` / entry card / listing);
- `RarityCatalog`: a complete catalog of entries graded by rarity (characters and
  monsters are two instances of it).

A catalog whose listing leaves some entries out (buddy's rarity listing excludes
Omicron variants) builds its `AxisIndex` from the filtered entries.

@author: Luraminaki
"""

import json
import random
import re
import unicodedata
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Protocol, override

from pydantic import BaseModel

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Callable, Iterable, Sequence

LAMBDA = "Λ"
OMICRON = "Ο"  # Greek capital omicron (U+039F), not the Latin O
_NON_ALNUM = re.compile(r"[^a-z0-9]")

# Rarity grades, lowest to highest. Playable adventurers only span B-Z in
# practice (D/C are generic recruitable mobs' territory), but the full scale is
# kept here so sorting/rendering doesn't silently break if that ever changes.
RARITY_ORDER: tuple[str, ...] = ("D", "C", "B", "A", "S", "SS", "Z")
# Listings and usage hints show the highest grades first.
RARITY_DESCENDING: tuple[str, ...] = tuple(reversed(RARITY_ORDER))

# Target character width for each tier/category's name grid -- picked to stay
# readable in Discord's mobile code-block view (which doesn't wrap, only
# scrolls) while still fitting 2-4 names per row instead of one unbroken
# comma-separated line.
GRID_WIDTH = 42

# Keeps any single fenced block comfortably under Discord's 2000-character
# message limit even at GRID_WIDTH's widest row -- see `render_grid`.
MAX_ROWS_PER_BLOCK = 40

RANDOM_QUERY = "random"


def normalize(text: str, omicron: str = "omicron") -> str:
    """Fold a name/query down to a bare lowercase alnum key for lookup.

    LuraminaKIT's command dispatcher splits arguments on whitespace and matches
    them positionally, so a user typing a multi-word name (or an awakened `Λ`
    form) would only ever have the first word arrive as a single-word param.
    Stripping every non-alphanumeric character sidesteps that entirely --
    `JadeDragon` and `Jade Dragon` fold to the same key. Before stripping:

    - `Λ` and `Ο` (Greek omicron) are spelled out, so the forms they mark stay
      distinct from the base one (`bahl` vs `bahllambda`, `suoh` vs `suohomicron`);
    - compatibility characters are decomposed (`Ⅱ` -> `II`), so `Suoh ΟⅡ` and
      `Suoh Ο` don't fold to the same key;
    - accents are dropped (`Nakupí` -> `nakupi`), so the name can be typed without them.

    Args:
        text: A stored name/category or a user-typed query.
        omicron: Spelling of `Ο`. Catalogs also index each name with `"o"`, the
            Latin letter users type on a keyboard (see `NameIndexedCatalog`).

    Returns:
        The normalized lookup key.
    """
    folded = unicodedata.normalize("NFKC", text).lower()
    folded = folded.replace(LAMBDA.lower(), "lambda").replace(OMICRON.lower(), omicron)
    without_accents = "".join(
        char for char in unicodedata.normalize("NFKD", folded) if not unicodedata.combining(char)
    )
    return _NON_ALNUM.sub("", without_accents)


def render_grid(header: str, names: "Sequence[str]") -> str:
    """Render a header plus one or more monospaced name grids.

    A fixed-width grid (column count picked from the longest name in this listing)
    keeps a bucket of a hundred names scannable, and capping each fenced block at
    `MAX_ROWS_PER_BLOCK` rows keeps every block under Discord's 2000-character
    message limit, so a long listing splits between complete blocks.

    Args:
        header: Header line, e.g. `"Z (168)"` or `"Tickets (3)"`.
        names: Entry names, any order.

    Returns:
        A bold header line followed by one or more fenced code block grids.
    """
    ordered = sorted(names, key=str.casefold)
    col_width = max(len(name) for name in ordered) + 2
    num_cols = max(1, GRID_WIDTH // col_width)

    rows = [
        "".join(name.ljust(col_width) for name in ordered[i : i + num_cols]).rstrip()
        for i in range(0, len(ordered), num_cols)
    ]
    blocks = [
        "\n".join(rows[i : i + MAX_ROWS_PER_BLOCK]) for i in range(0, len(rows), MAX_ROWS_PER_BLOCK)
    ]
    fenced = "\n".join(f"```\n{block}\n```" for block in blocks)
    return f"**{header}**\n{fenced}"


def load_entries[ModelT: BaseModel](path: "pathlib.Path", model: type[ModelT]) -> list[ModelT]:
    """Load a `{"<name>": {<fields>}, ...}` data file, in file order.

    Args:
        path: The JSON data file.
        model: The entry model; receives each entry's fields plus `name`.

    Returns:
        The validated entries.
    """
    raw: dict[str, dict[str, object]] = json.loads(path.read_text(encoding="utf-8"))
    return [model.model_validate({"name": name, **fields}) for name, fields in raw.items()]


class AxisIndex:
    """Entry names grouped by one attribute (rarity, type, category...).

    Attributes:
        labels: Every attribute value present, in the given `order`, or in order of
            first appearance (the data files' own order reads better than A-Z).
    """

    def __init__(self, pairs: "Iterable[tuple[str, str]]", order: "Sequence[str] | None" = None):
        """Group the names.

        Args:
            pairs: `(attribute value, entry name)` for each entry to list.
            order: Preferred order of the attribute values; values not in it are dropped.
        """
        self._names: dict[str, list[str]] = {}
        self._labels: dict[str, str] = {}
        for label, name in pairs:
            key = normalize(label)
            self._names.setdefault(key, []).append(name)
            self._labels[key] = label

        present = list(self._labels.values())
        self.labels: list[str] = (
            present if order is None else [label for label in order if label in present]
        )

    def find(self, query: str) -> str | None:
        """Resolve a user-typed attribute value, tolerant of casing/spacing.

        Args:
            query: Value as typed (`ss`, `power-up`, `omicron ii`...).

        Returns:
            The value's canonical label, or `None` if no entry has it.
        """
        label = self._labels.get(normalize(query))
        return label if label in self.labels else None

    def names(self, label: str) -> list[str]:
        """List the entries having one value.

        Args:
            label: A label returned by `find`.

        Returns:
            Their names, in data order.
        """
        return self._names[normalize(label)]

    def render(self, label: str) -> str:
        """Render the entries having one value as a name grid.

        Args:
            label: A label returned by `find`.

        Returns:
            The listing, headed `<label> (<count>)`.
        """
        names = self.names(label)
        return render_grid(f"{label} ({len(names)})", names)

    def usage(self, hidden: "Callable[[str], bool] | None" = None) -> str:
        """List the values present, for a usage hint.

        Args:
            hidden: Tells which labels to leave out (e.g. ones a query can't reach).

        Returns:
            The labels, comma-separated and code-formatted.
        """
        return ", ".join(
            f"`{label}`" for label in self.labels if hidden is None or not hidden(label)
        )


class _Named(Protocol):
    """Structural type for any catalog entry with a `.name` -- see `NameIndexedCatalog`."""

    @property
    def name(self) -> str:
        """Entry name (only read: frozen models and dataclasses qualify)."""
        ...


class NameIndexedCatalog[EntryT: _Named](ABC):
    """Name lookup and the query flow shared by every tb1 catalog.

    Subclasses provide `render_usage`, `render_entry` and, when they list entries
    by some attribute, `render_listing`; `answer` then serves a command's query.

    Attributes:
        entries: Every entry, in data order.
    """

    def __init__(self, entries: list[EntryT]) -> None:
        """Build the name -> entry index.

        Each name is indexed under its exact key and, when it holds a Greek `Ο`, under
        a loose key typed with a Latin `o` (`Suoh OII`). A loose key never shadows an
        exact one, and a loose key shared by two names is left out (ambiguous).

        Args:
            entries: Every entry in this catalog.

        Raises:
            ValueError: If two entries fold to the same exact key: one of them could
                never be looked up.
        """
        self.entries: list[EntryT] = entries
        self._by_key: dict[str, EntryT] = {}
        for entry in entries:
            key = normalize(entry.name)
            if key in self._by_key:
                raise ValueError(
                    f"{entry.name!r} and {self._by_key[key].name!r} share the lookup key {key!r}"
                )
            self._by_key[key] = entry

        loose: dict[str, list[EntryT]] = {}
        for entry in entries:
            loose_key = normalize(entry.name, omicron="o")
            if loose_key not in self._by_key:
                loose.setdefault(loose_key, []).append(entry)
        self._by_key.update({key: found[0] for key, found in loose.items() if len(found) == 1})

    def find(self, query: str) -> EntryT | None:
        """Resolve a user-typed name to its catalog entry.

        Args:
            query: Name as typed by the user, in any casing/spacing (see `normalize`).

        Returns:
            The matching entry, or `None` if `query` doesn't resolve to one.
        """
        return self._by_key.get(normalize(query))

    @abstractmethod
    def render_usage(self) -> str:
        """Render the command's usage hint, shown when no query was given.

        Returns:
            Markdown usage text.
        """

    @abstractmethod
    def render_entry(self, entry: EntryT) -> str:
        """Render one entry's info card.

        Args:
            entry: The entry.

        Returns:
            Markdown card, its wiki link left unmasked so Discord embeds a preview.
        """

    @abstractmethod
    def render_listing(self, query: str) -> str | None:
        """Render the listing a query names (a rarity, a category...), if it names one.

        Args:
            query: The user's query.

        Returns:
            The listing, or `None` if `query` names no listing.
        """

    def answer(self, query: str) -> str | None:
        """Serve a catalog command's query.

        An entry name wins over a listing of the same name: `!tb1.item Species` is the
        Species item's card, so that category's listing is no longer shown.

        Args:
            query: Empty (usage hint), `random`, an entry name, or a listing name.

        Returns:
            The text to send, or `None` if `query` matches nothing.
        """
        if not query.strip():
            return self.render_usage()
        if query.strip().lower() == RANDOM_QUERY:
            return self.render_entry(random.choice(self.entries))
        entry = self.find(query)
        if entry is not None:
            return self.render_entry(entry)
        return self.render_listing(query)


class RarityEntry(BaseModel):
    """An entry graded by rarity: a playable character or a monster.

    Attributes:
        name: Display name, e.g. `"Bahl"` or `"Bahl Λ"` for its awakened form.
        rarity: Rarity grade, one of `RARITY_ORDER`.
        link: Wiki page of the entry.
    """

    name: str
    rarity: str
    link: str


class RarityCatalog(NameIndexedCatalog[RarityEntry]):
    """Entries listed by rarity grade and looked up by name (`!tb1.char`, `!tb1.mon`)."""

    def __init__(
        self, entries: list[RarityEntry], *, noun: str, command: str, examples: tuple[str, str]
    ) -> None:
        """Index the entries.

        Args:
            entries: The entries.
            noun: What an entry is, plural capitalized for the title (`"Characters"`).
            command: The Discord command, without prefix (`"tb1.char"`).
            examples: A rarity and a name to show in the usage hint.
        """
        super().__init__(entries)
        self.noun: str = noun
        self.command: str = command
        self.examples: tuple[str, str] = examples
        self.rarity: AxisIndex = AxisIndex(
            ((entry.rarity, entry.name) for entry in entries), order=RARITY_DESCENDING
        )

    @override
    def render_usage(self) -> str:
        """Render the usage hint: by rarity, by name, at random.

        Returns:
            Markdown usage text listing the grades in use.
        """
        command, (rarity, name) = f"!{self.command}", self.examples
        singular = self.noun.lower().removesuffix("s")
        return "\n".join(
            [
                f"**Terra Battle {self.noun}**",
                f"Specify a rarity grade or a {singular} name:",
                f"- `{command} <rarity>` -- lists that tier, e.g. `{command} {rarity}` "
                + f"(grades in use: {self.rarity.usage()})",
                f"- `{command} <name>` -- looks up a {singular}'s wiki page, "
                + f"e.g. `{command} {name}` (spaces/apostrophes optional)",
                f"- `{command} random` -- looks up a random {singular}",
            ]
        )

    @override
    def render_listing(self, query: str) -> str | None:
        """Render a rarity tier if `query` is a grade in use.

        Args:
            query: The user's query.

        Returns:
            The tier's name grid, or `None`.
        """
        rarity = self.rarity.find(query)
        return None if rarity is None else self.rarity.render(rarity)

    @override
    def render_entry(self, entry: RarityEntry) -> str:
        """Render name, rarity and wiki link.

        Args:
            entry: The entry.

        Returns:
            Markdown card.
        """
        return "\n".join(
            [f"## **{entry.name}**", f"-# Rarity {entry.rarity}", f"- [Wiki Content]({entry.link})"]
        )
