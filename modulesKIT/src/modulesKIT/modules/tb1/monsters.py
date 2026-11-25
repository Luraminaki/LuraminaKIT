#!/usr/bin/env python3
"""TB1 monster roster (`!tb1.mon`), loaded from `data/tb1/monsters.json`.

Built the same way as `characters.py`'s roster: filtered from `chrdb_full.json`
(the game's own character database dump), but `kind == 1` (monsters) instead of
`kind == 2 and chr_type == 1` (playable adventurers) -- no further `chr_type`
restriction needed, `kind` alone cleanly separates the two per the wiki's own
framing ("Terra Battle classifies units as either Adventurers or Monsters").
Each entry's wiki link was resolved via the MediaWiki API directly (by title,
following redirects) rather than guessed from the name, since a chrdb name
doesn't always match its wiki page slug exactly. Monsters span the full rarity
scale (D-Z).

@author: Luraminaki
"""

from typing import TYPE_CHECKING

from modulesKIT.modules.tb1._catalog import RarityCatalog, RarityEntry, load_entries

if TYPE_CHECKING:
    import pathlib


def load_monsters(data_dir: "pathlib.Path") -> RarityCatalog:
    """Load the monster roster.

    Args:
        data_dir: The tb1 module's data folder.

    Returns:
        The catalog behind `!tb1.mon`.
    """
    return RarityCatalog(
        load_entries(data_dir / "monsters.json", RarityEntry),
        noun="Monsters",
        command="tb1.mon",
        examples=("C", "Lich"),
    )
