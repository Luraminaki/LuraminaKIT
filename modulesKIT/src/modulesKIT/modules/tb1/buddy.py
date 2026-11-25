#!/usr/bin/env python3
"""TB1 companion ("buddy") catalog (`!tb1.buddy`), loaded from `data/tb1/buddy.json`.

Companion rarity/name comes from the game's own `buddydb_full.json` dump (497
entries, 8 of which are unused placeholder rows literally named `"text"` --
dropped at build time). None of that dump carries type/attribute/Omicron
classification, so those three came from the wiki's own category listings
instead: `Category:Companions` (489 members) supplied the ground-truth wiki
title for each companion, cross-referenced by name against the dump; the 7
`Category:*_companion` "type" subcategories (100% coverage, no companion is
untyped) and 11 attribute subcategories (only ~45% coverage -- most companions
have no elemental attribute at all) tagged each entry; `Category:Omicron_companion`
flagged the recoded-tier variants. Only category-listing API calls were made,
never a per-companion page scrape -- 489 individual page visits would have been
needlessly heavy for data three category listings + the local dump already gave.

Three lookup axes exist because none sorts evenly on its own: 7 rarity tiers
span D-Z (mirrors `monsters.py`), 7 wiki types (`Bow`/`Metal`/`Other`/`Shield`/
`Spear`/`Staff`/`Sword`) have 100% coverage, and Omicron (recoded-tier)
companions split cleanly into 3 sub-tiers (`Ο`/`ΟⅡ`/`ΟⅢ` in their own names --
I/II/III). Omicron entries are excluded from the default rarity/type listings
(they overwhelmingly cluster in Z-rarity and the "Other" type -- 129 of 131 are
Z, 126 of 131 are "Other" -- and dominating those buckets is exactly what made
them oversized) and get their own tier listing instead. Even after that split,
"Other" alone still has 202 non-Omicron entries (~2500 characters, over
Discord's 2000-char message limit) -- `resolve_axis`/`render_filtered` let a
second token narrow any listing by a second axis (e.g. `!tb1.buddy Z Sword`),
which keeps every combination comfortably under the limit (worst case: 37).
Attribute is still shown only on a single entry's own info card, not as a
lookup axis, since its ~45% coverage makes it too sparse to browse by.

None of this replaces the bot's own `chunk_message` (still a safety net for
`!tb1.buddy Other` on its own, or anything else that ends up oversized) -- it
just means normal browsing rarely needs to fall back on it.

@author: Luraminaki
"""

from typing import TYPE_CHECKING, Self, override

from pydantic import BaseModel, Field, model_validator

from modulesKIT.modules.tb1._catalog import (
    RARITY_DESCENDING,
    AxisIndex,
    NameIndexedCatalog,
    load_entries,
    render_grid,
)

if TYPE_CHECKING:
    import pathlib

# A single-axis listing rendering past this length asks for a second filter
# instead of falling back on the bot's `chunk_message` -- narrower than
# Discord's real 2000-char limit to leave headroom rather than cut it close.
_SAFE_LENGTH = 1900
OMICRON_TIERS = ("Omicron I", "Omicron II", "Omicron III")


class BuddyEntry(BaseModel):
    """One TB1 companion.

    Attributes:
        name: Display name, e.g. `"Healing Wand"` or `"Metal Minion Λ"` for an
            awakened form.
        rarity: Rarity grade, one of `RARITY_ORDER`.
        link: Wiki page for the companion.
        type_: Wiki type category (`Bow`/`Metal`/`Other`/`Shield`/`Spear`/
            `Staff`/`Sword`) -- every companion has exactly one. Aliased to
            `buddy.json`'s `"type"` key (`type` alone would shadow the builtin).
        attribute: Elemental wiki category, if any -- most companions have none.
        omicron: Whether this is a recoded (Omicron) tier variant.
        omicron_tier: `"Omicron I"`/`"Omicron II"`/`"Omicron III"` if `omicron`
            is set, derived from the name's `Ο`/`ΟⅡ`/`ΟⅢ` suffix; `None` otherwise.
    """

    name: str
    rarity: str
    link: str
    type_: str | None = Field(default=None, alias="type")
    attribute: str | None = None
    omicron: bool = False
    omicron_tier: str | None = None

    @model_validator(mode="after")
    def _derive_omicron_tier(self) -> Self:
        """Derive the Omicron sub-tier from the name's numeral suffix.

        Returns:
            The entry.
        """
        if self.omicron and self.omicron_tier is None:
            numeral = 3 if "Ⅲ" in self.name else 2 if "Ⅱ" in self.name else 1
            self.omicron_tier = OMICRON_TIERS[numeral - 1]
        return self


class BuddyCatalog(NameIndexedCatalog[BuddyEntry]):
    """Companions listed by rarity, type or Omicron tier (or two combined), found by name."""

    def __init__(self, data_dir: "pathlib.Path") -> None:
        """Load the companion data file and index its three axes.

        Args:
            data_dir: The tb1 module's data folder.
        """
        super().__init__(load_entries(data_dir / "buddy.json", BuddyEntry))
        # Omicron entries are left out of the rarity/type listings (see the module
        # docstring) and listed by Omicron tier instead.
        regular = [entry for entry in self.entries if not entry.omicron]
        self.rarity: AxisIndex = AxisIndex(
            ((entry.rarity, entry.name) for entry in regular), order=RARITY_DESCENDING
        )
        self.type_: AxisIndex = AxisIndex(
            (entry.type_, entry.name) for entry in regular if entry.type_
        )
        self.omicron_tier: AxisIndex = AxisIndex(
            ((entry.omicron_tier, entry.name) for entry in self.entries if entry.omicron_tier),
            order=OMICRON_TIERS,
        )
        # Axis name (a `render_filtered` keyword) -> index, in resolution order.
        self._axes: dict[str, AxisIndex] = {
            "rarity": self.rarity,
            "type_": self.type_,
            "omicron_tier": self.omicron_tier,
        }

    def resolve_axis(self, query: str) -> tuple[str, str] | None:
        """Resolve a user-typed token against the 3 filterable axes.

        Args:
            query: A single token, tried in turn as a rarity, a wiki type,
                then an Omicron tier.

        Returns:
            `(axis, canonical_value)` where `axis` is one of `"rarity"`,
            `"type_"`, `"omicron_tier"` (matching `render_filtered`'s keyword
            names), or `None` if `query` matched none of the three.
        """
        for axis, index in self._axes.items():
            label = index.find(query)
            if label is not None:
                return axis, label
        return None

    @override
    def render_usage(self) -> str:
        """Render the `!tb1.buddy` usage hint.

        Returns:
            Markdown usage text listing the rarities, types, and Omicron tiers in use.
        """
        command = "!tb1.buddy"
        return "\n".join(
            [
                "**Terra Battle Companions**",
                "Specify a rarity grade, a wiki type, an Omicron tier, or a companion name:",
                f"- `{command} <rarity>` -- lists that tier, e.g. `{command} Z` "
                + f"(grades in use: {self.rarity.usage()})",
                f"- `{command} <type>` -- lists that type, e.g. `{command} Sword` "
                + f"(types in use: {self.type_.usage()})",
                f"- `{command} <tier>` -- lists that Omicron tier, e.g. `{command} OmicronII` "
                + f"(tiers in use: {self.omicron_tier.usage()})",
                f"- `{command} <rarity/type/tier> <rarity/type/tier>` -- combine two of the "
                + f"above to narrow further, e.g. `{command} Z Sword`",
                f"- `{command} <name>` -- looks up a companion's wiki page, "
                + f"e.g. `{command} HealingWand` (spaces optional)",
                f"- `{command} random` -- looks up a random companion",
            ]
        )

    @override
    def render_listing(self, query: str) -> str | None:
        """Render the rarity, type or Omicron tier `query` names, if any.

        A listing too long for one message asks for a second filter instead. That is
        measured on the rendered text, not tied to an axis name: today only "Other"
        (202 non-Omicron entries, ~2500 characters) crosses `_SAFE_LENGTH`.

        Args:
            query: The user's query.

        Returns:
            The name grid or a second-filter prompt, or `None` if `query` names no axis value.
        """
        resolved = self.resolve_axis(query)
        if resolved is None:
            return None
        axis, label = resolved
        names = self._axes[axis].names(label)
        grid = render_grid(f"{label} ({len(names)})", names)
        if len(grid) <= _SAFE_LENGTH:
            return grid
        return "\n".join(
            [
                f"**{label}** has {len(names)} companions -- too many for one message on its own.",
                "Add a second rarity/type/Omicron-tier filter to narrow it down, "
                + f"e.g. `!tb1.buddy {label} <rarity/type/tier>`.",
            ]
        )

    def render_filtered(
        self, rarity: str | None = None, type_: str | None = None, omicron_tier: str | None = None
    ) -> str:
        """Render companions matching every given axis (an AND filter across up to 3).

        Scans the full roster (unlike `render_listing`, which works off the
        Omicron-excluded listings) so an explicit combination like
        `rarity="Z", omicron_tier="Omicron I"` still finds its (small) matches.

        Args:
            rarity: A canonical grade, or `None` to not filter on it.
            type_: A canonical type, or `None` to not filter on it.
            omicron_tier: A canonical Omicron tier, or `None` to not filter on it.

        Returns:
            Markdown-formatted matching-companion grid, or a "no matches" message.
        """
        wanted = {"rarity": rarity, "type_": type_, "omicron_tier": omicron_tier}
        filters = {axis: value for axis, value in wanted.items() if value is not None}
        matches = [
            entry.name
            for entry in self.entries
            if all(getattr(entry, axis) == value for axis, value in filters.items())
        ]
        label = " + ".join(filters.values())
        if not matches:
            return f"No companions match **{label}**."
        return render_grid(f"{label} ({len(matches)})", matches)

    @override
    def render_entry(self, entry: BuddyEntry) -> str:
        """Render name, rarity, type, attribute, Omicron flag and wiki link.

        Args:
            entry: The entry.

        Returns:
            Markdown card.
        """
        tags = [f"Rarity {entry.rarity}"]
        if entry.type_:
            tags.append(f"Type: {entry.type_}")
        if entry.attribute:
            tags.append(f"Attribute: {entry.attribute}")
        if entry.omicron:
            tags.append("Omicron")
        return "\n".join(
            [f"## **{entry.name}**", f"-# {' | '.join(tags)}", f"- [Wiki Content]({entry.link})"]
        )
