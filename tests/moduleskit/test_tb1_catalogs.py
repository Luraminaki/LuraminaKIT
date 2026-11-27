"""The shipped tb1 catalogs: every name and every listing answers its command."""

import json
import random
from typing import TYPE_CHECKING, Any

import pytest

from modulesKIT.modules.tb1 import _catalog
from modulesKIT.modules.tb1._catalog import normalize
from tests.conftest import REPO_ROOT

if TYPE_CHECKING:
    from modulesKIT.modules.tb1._catalog import AxisIndex, NameIndexedCatalog
    from modulesKIT.modules.tb1.api_views import TB1View

TB1_DATA = REPO_ROOT / "modulesKIT" / "data" / "tb1"
# `TB1View` attribute -> its data file.
CATALOGS = {
    "roster": "characters",
    "monster_roster": "monsters",
    "item_catalog": "items",
    "buddy_catalog": "buddy",
}


def catalog_of(view: "TB1View", attribute: str) -> "NameIndexedCatalog[Any]":
    """Pick one of the module's catalogs.

    Args:
        view: The tb1 module.
        attribute: The catalog's attribute name on it.

    Returns:
        The catalog.
    """
    catalog: NameIndexedCatalog[Any] = getattr(view, attribute)
    return catalog


def shipped_names(data_file: str) -> list[str]:
    """Read the entry names of a shipped data file.

    Args:
        data_file: File name without extension.

    Returns:
        The names, in file order.
    """
    return list(json.loads((TB1_DATA / f"{data_file}.json").read_text(encoding="utf-8")))


def unreachable(catalog: "NameIndexedCatalog[Any]", names: list[str]) -> list[str]:
    """List the names whose command doesn't answer their own card.

    Args:
        catalog: The catalog.
        names: Names to look up.

    Returns:
        The names that don't get `## **<name>**` as the card's first line.
    """
    return [
        name for name in names if (catalog.answer(name) or "").split("\n", 1)[0] != f"## **{name}**"
    ]


def test_every_item_name_reaches_its_card_via_tb1_item(tb1_view: "TB1View") -> None:
    """`!tb1.item Species` is the Species item, not the Species category listing."""
    assert unreachable(tb1_view.item_catalog, shipped_names("items")) == []


@pytest.mark.parametrize(("attribute", "data_file"), CATALOGS.items())
def test_real_catalogs_reach_every_name(
    tb1_view: "TB1View", attribute: str, data_file: str
) -> None:
    """Each shipped name answers its own card, listings and all (no shadowing)."""
    assert unreachable(catalog_of(tb1_view, attribute), shipped_names(data_file)) == []


def listing_axes(view: "TB1View") -> "list[tuple[str, NameIndexedCatalog[Any], AxisIndex]]":
    """List every listing axis of the module's catalogs.

    Args:
        view: The tb1 module.

    Returns:
        `(id, catalog, axis)` for each axis a catalog command lists by.
    """
    buddy = view.buddy_catalog
    return [
        ("char.rarity", view.roster, view.roster.rarity),
        ("mon.rarity", view.monster_roster, view.monster_roster.rarity),
        ("item.category", view.item_catalog, view.item_catalog.category),
        ("buddy.rarity", buddy, buddy.rarity),
        ("buddy.type", buddy, buddy.type_),
        ("buddy.omicron", buddy, buddy.omicron_tier),
    ]


def test_listings_stay_reachable_where_no_entry_shares_the_name(tb1_view: "TB1View") -> None:
    """Every rarity, category, type or tier no entry is named after still lists."""
    missing: list[str] = []
    for axis_id, catalog, axis in listing_axes(tb1_view):
        for label in axis.labels:
            if catalog.find(label) is not None:
                continue  # e.g. the Species item: its card wins
            text = catalog.answer(label) or ""
            # A listing too long for one message asks for a second filter instead.
            if not text.startswith((f"**{label} (", f"**{label}** has ")):
                missing.append(f"{axis_id}:{label}")

    assert missing == []


def test_only_the_known_item_names_shadow_a_category(tb1_view: "TB1View") -> None:
    """The listings an item name hides are known, and the usage hint no longer offers them."""
    catalog = tb1_view.item_catalog
    shadowed = [label for label in catalog.category.labels if catalog.find(label) is not None]

    assert sorted(shadowed) == sorted(
        ["Species", "Weapons", "Attributes", "Z Class", "SS Class", "Recode DNA"]
    )
    usage = catalog.render_usage()
    assert not [label for label in shadowed if f"`{label}`" in usage]
    assert all(f"`{label}`" in usage for label in catalog.category.labels if label not in shadowed)


@pytest.mark.parametrize("attribute", CATALOGS)
@pytest.mark.parametrize("query", ["!!!", "'", "-"])
def test_punctuation_only_query_is_unknown(tb1_view: "TB1View", attribute: str, query: str) -> None:
    """A query folding to an empty key matches nothing, rather than some entry."""
    catalog = catalog_of(tb1_view, attribute)

    assert catalog.answer(query) is None
    assert [entry.name for entry in catalog.entries if not normalize(entry.name)] == []


@pytest.mark.parametrize("attribute", CATALOGS)
def test_random_is_seeded_trimmed_and_case_insensitive(
    tb1_view: "TB1View", attribute: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """` RANDOM ` draws from the catalog's own generator: a seeded one gives a known card."""
    catalog = catalog_of(tb1_view, attribute)
    monkeypatch.setattr(_catalog, "random", random.Random(3))

    expected = catalog.render_entry(random.Random(3).choice(catalog.entries))

    assert catalog.answer(" RANDOM ") == expected
