#!/usr/bin/env python3
"""TB1 playable character roster (`!tb1.char`), loaded from `data/tb1/characters.json`.

`characters.json` was built by cross-referencing `chrdb_full.json` (the game's own
character database dump -- filtered to `kind == 2 and chr_type == 1`, the actual
playable adventurers, excluding generic recruitable mobs like "Mage" and named
monster/boss entries that share the same `infos` table) against the Terra Battle
Wiki's `Category:Characters` via its MediaWiki API (the wiki's own HTML is behind
a Cloudflare challenge, but `api.php` isn't). One wiki page not filed under that
category (`Xaepha`) was still found via the API's page-title resolution. Two
`chrdb_full.json` entries share the display name "Lucia" (chr_id 718, the real
one, and 769, a story decoy with the same localized name) and collapse to a
single roster entry, since both point at the same wiki page.

`chrdb_full.json`'s numeric `rarity` (2-8 among playable adventurers) was
converted to the game's own letter grades -- D, C, B, A, S, SS, Z, matching
`pact.json`/`pact_roll.py`'s own `B`/`A`/`S`/`SS`/`Z` tier vocabulary for
this same module -- rather than kept as a bare number.

@author: Luraminaki
"""

from typing import TYPE_CHECKING

from modulesKIT.modules.tb1._catalog import RarityCatalog, RarityEntry, load_entries

if TYPE_CHECKING:
    import pathlib


def load_characters(data_dir: "pathlib.Path") -> RarityCatalog:
    """Load the playable character roster.

    Args:
        data_dir: The tb1 module's data folder.

    Returns:
        The catalog behind `!tb1.char`.
    """
    return RarityCatalog(
        load_entries(data_dir / "characters.json", RarityEntry),
        noun="Characters",
        command="tb1.char",
        examples=("Z", "JadeDragon"),
    )
