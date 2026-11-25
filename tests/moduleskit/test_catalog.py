"""Name lookup in the tb1 catalogs (characters, monsters, items, companions)."""

import json
from dataclasses import dataclass

import pytest

from modulesKIT.modules.tb1._catalog import NameIndexedCatalog, normalize
from tests.conftest import REPO_ROOT

TB1_DATA = REPO_ROOT / "modulesKIT" / "data" / "tb1"


@dataclass(frozen=True)
class Entry:
    """Minimal catalog entry.

    Attributes:
        name: Entry name.
    """

    name: str


@pytest.mark.parametrize(
    ("text", "key"),
    [
        ("Jade Dragon", "jadedragon"),
        ("Bahl Λ", "bahllambda"),
        ("Suoh Ο", "suohomicron"),
        ("Suoh ΟⅡ", "suohomicronii"),
        ("Suoh ΟⅢ", "suohomicroniii"),
        ("Nakupí", "nakupi"),
        ("Moggy's Sunglasses", "moggyssunglasses"),
    ],
)
def test_normalize_keeps_what_tells_names_apart(text: str, key: str) -> None:
    """Greek letters are spelled out, numerals decomposed, accents and punctuation dropped."""
    assert normalize(text) == key


def test_omicron_forms_are_distinct_and_typable_with_a_latin_o() -> None:
    """`Ο`, `ΟⅡ` and the base name are three entries, reachable from a keyboard."""
    catalog = NameIndexedCatalog([Entry("Suoh"), Entry("Suoh Ο"), Entry("Suoh ΟⅡ")])

    assert catalog.find("Suoh ΟⅡ") == Entry("Suoh ΟⅡ")
    assert catalog.find("suoh oii") == Entry("Suoh ΟⅡ")
    assert catalog.find("Suoh O") == Entry("Suoh Ο")
    assert catalog.find("suoh") == Entry("Suoh")


def test_latin_o_alias_never_shadows_a_real_name() -> None:
    """When a real name already folds to the alias key, the real name wins."""
    catalog = NameIndexedCatalog([Entry("Kuro"), Entry("Kur Ο")])

    assert catalog.find("Kuro") == Entry("Kuro")
    assert catalog.find("Kur Ο") == Entry("Kur Ο")


def test_names_sharing_a_key_are_refused() -> None:
    """Two names folding to one key would make one unreachable: fail at load time."""
    with pytest.raises(ValueError, match="share the lookup key"):
        _ = NameIndexedCatalog([Entry("Jade Dragon"), Entry("JadeDragon")])


@pytest.mark.parametrize("catalog_file", ["characters", "monsters", "items", "buddy"])
def test_every_shipped_name_is_reachable(catalog_file: str) -> None:
    """Each name of the shipped data finds its own entry."""
    names: list[str] = list(
        json.loads((TB1_DATA / f"{catalog_file}.json").read_text(encoding="utf-8"))
    )
    catalog = NameIndexedCatalog([Entry(name) for name in names])

    assert [name for name in names if catalog.find(name) != Entry(name)] == []


def test_shipped_names_hold_no_html_entities() -> None:
    """Names scraped from the wiki are unescaped (`'`, not `&#39;`)."""
    for catalog_file in ("characters", "monsters", "items", "buddy"):
        names = json.loads((TB1_DATA / f"{catalog_file}.json").read_text(encoding="utf-8"))
        assert [name for name in names if "&#" in name or "&amp;" in name] == []


def test_shipped_data_links_to_the_current_wiki() -> None:
    """The wiki moved from Fandom to wiki.gg: no link may point to the old hosts."""
    old_hosts = ("terrabattle.fandom.com", "terrabattle.wikia.com", "static.wikia.nocookie.net")
    stale = [
        path.name
        for path in TB1_DATA.glob("*.json")
        if any(host in path.read_text(encoding="utf-8") for host in old_hosts)
    ]

    assert stale == []
