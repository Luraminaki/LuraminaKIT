#!/usr/bin/env python3
"""TB1 item catalog (`!tb1.item`), loaded from `data/tb1/items.json`.

Built by parsing the wiki's own "Items" hub page (terrabattle.wiki.gg/wiki/Items)
directly -- that page already lists every item as a real wiki link grouped under
16 category headings (Tickets, Power-up items, Candy items, ..., Event items), so
no per-item page visits were needed, just extracting that page's own link
structure per section. The "Eidolon items" section was dropped entirely -- Eidolons
were removed from the game, so there's nothing there worth cataloguing.

The "Event items"/"Unique items" sections turned out to mix true items with
character/monster recruit-reward links (e.g. "Bahamut Descended" drops either the
item "Blazing Wand" OR the character "Bahamut" -- the wiki page lists both under
the same heading). Those were filtered out by cross-referencing against the
already-built `characters.json`/`monsters.json` rosters at build time, not at
runtime -- see the build script's own comment for the exact list removed.

@author: Luraminaki
"""

from typing import TYPE_CHECKING, override

from pydantic import BaseModel

from modulesKIT.modules.tb1._catalog import AxisIndex, NameIndexedCatalog, load_entries

if TYPE_CHECKING:
    import pathlib


class ItemEntry(BaseModel):
    """One TB1 item.

    Attributes:
        name: Display name, e.g. `"Metal Ticket"`.
        category: Category heading it was listed under on the wiki.
        link: Wiki page for the item.
    """

    name: str
    category: str
    link: str


class ItemCatalog(NameIndexedCatalog[ItemEntry]):
    """Items listed by wiki category and looked up by name."""

    def __init__(self, data_dir: "pathlib.Path") -> None:
        """Load the item data file.

        Args:
            data_dir: The tb1 module's data folder.
        """
        super().__init__(load_entries(data_dir / "items.json", ItemEntry))
        self.category: AxisIndex = AxisIndex((entry.category, entry.name) for entry in self.entries)

    @override
    def render_usage(self) -> str:
        """Render the `!tb1.item` usage hint.

        Returns:
            Markdown usage text listing the categories a query can reach: a category
            named like an item (`Species`) is left out, the item's card winning.
        """
        categories = self.category.usage(hidden=lambda label: self.find(label) is not None)
        return "\n".join(
            [
                "**Terra Battle Items**",
                "Specify a category or an item name:",
                "- `!tb1.item <category>` -- lists that category, e.g. `!tb1.item Tickets` "
                + f"(categories: {categories})",
                "- `!tb1.item <name>` -- looks up an item's wiki page, "
                + "e.g. `!tb1.item MetalTicket` (spaces optional)",
                "- `!tb1.item random` -- looks up a random item",
            ]
        )

    @override
    def render_listing(self, query: str) -> str | None:
        """Render a category if `query` names one (spaces/hyphens optional).

        Args:
            query: The user's query.

        Returns:
            The category's name grid, or `None`.
        """
        category = self.category.find(query)
        return None if category is None else self.category.render(category)

    @override
    def render_entry(self, entry: ItemEntry) -> str:
        """Render name, category and wiki link.

        Args:
            entry: The entry.

        Returns:
            Markdown card.
        """
        return "\n".join(
            [f"## **{entry.name}**", f"-# {entry.category}", f"- [Wiki Content]({entry.link})"]
        )
