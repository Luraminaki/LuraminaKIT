"""tb1 commands over HTTP: search, recode IDs, companion filters."""

import re
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from fastapi.testclient import TestClient

    from modulesKIT.modules.tb1.api_views import TB1View

_CELL_GAP = re.compile(r"\s{2,}")


def get(client: "TestClient", route: str, **params: str) -> dict[str, object]:
    """Call a tb1 route.

    Args:
        client: The tb1 app's client.
        route: Route under `/api/tb1/`.
        **params: Query parameters.

    Returns:
        The `StandardResponse`, as JSON.
    """
    response = client.get(f"/api/tb1/{route}", params=params)
    assert response.status_code == 200
    body: dict[str, object] = response.json()
    return body


def ok_text(client: "TestClient", route: str, **params: str) -> str:
    """Call a tb1 route expected to succeed.

    Args:
        client: The tb1 app's client.
        route: Route under `/api/tb1/`.
        **params: Query parameters.

    Returns:
        The reply text.
    """
    body = get(client, route, **params)
    assert body["status"] == "SUCCESS", body
    assert isinstance(body["data"], str)
    return body["data"]


def error_of(client: "TestClient", route: str, **params: str) -> str:
    """Call a tb1 route expected to fail.

    Args:
        client: The tb1 app's client.
        route: Route under `/api/tb1/`.
        **params: Query parameters.

    Returns:
        The error message.
    """
    body = get(client, route, **params)
    assert body["status"] == "ERROR", body
    assert isinstance(body["error"], str)
    return body["error"]


def grid_names(listing: str) -> list[str]:
    """Read the names out of a rendered name grid.

    Args:
        listing: `render_grid` output.

    Returns:
        Every name of the grid's cells.
    """
    rows = [line for line in listing.splitlines()[1:] if line != "```"]
    return [name for row in rows for name in _CELL_GAP.split(row.strip()) if name]


def test_search_returns_every_catalog_hit_labelled(tb1: "TestClient") -> None:
    """A name in two catalogs gives both cards, each labelled by its catalog."""
    text = ok_text(tb1, "search", query="bahamut")

    assert text.startswith("**[Character]**\n## **Bahamut**")
    assert "\n\n**[Companion]**\n## **Bahamut**" in text


def test_search_single_hit_is_the_bare_card(tb1: "TestClient") -> None:
    """One match: its card alone, no label."""
    assert ok_text(tb1, "search", query="Staff of Zeus").startswith("## **Staff of Zeus**")


@pytest.mark.parametrize("query", ["", "   ", "\t"])
def test_blank_search_gets_the_usage_hint(tb1: "TestClient", query: str) -> None:
    """Nothing to search for: say how to use the command, not "no match for '   '"."""
    assert error_of(tb1, "search", query=query) == (
        "Give a name to search for, e.g. `!tb1.search Bahamut`."
    )


def test_search_without_match_names_the_query(tb1: "TestClient") -> None:
    """No catalog knows the name: the error says which name."""
    assert error_of(tb1, "search", query="Nobody") == (
        "No character, monster, item, or companion named 'Nobody'."
    )


@pytest.mark.parametrize("query", ["", "   ", "\t"])
def test_recode_without_id_lists_every_pair(
    tb1: "TestClient", tb1_view: "TB1View", query: str
) -> None:
    """The bare command, or a blank ID, is the numbered list of every pair."""
    text = ok_text(tb1, "recode", query=query)

    assert text.startswith("**TB1 Recode Pairs**")
    assert f"\n{len(tb1_view.recode_catalog.pairs)}: " in text


@pytest.mark.parametrize("position", ["first", "last"])
def test_recode_id_bounds_are_valid(tb1: "TestClient", tb1_view: "TB1View", position: str) -> None:
    """IDs 1 and the pair count both show a pair."""
    pairs = tb1_view.recode_catalog.pairs
    pair_id, pair = (1, pairs[0]) if position == "first" else (len(pairs), pairs[-1])

    assert ok_text(tb1, "recode", query=str(pair_id)).startswith(
        f"## **{pair.base} -> {pair.recoded}**"
    )


@pytest.mark.parametrize("query", ["0005", " 5 ", "5"])
def test_recode_leading_zeros_and_spaces_still_resolve(tb1: "TestClient", query: str) -> None:
    """`0005` is pair 5."""
    assert ok_text(tb1, "recode", query=query) == ok_text(tb1, "recode", query="5")


@pytest.mark.parametrize("offset", [0, 1])
def test_recode_out_of_range_names_the_range(
    tb1: "TestClient", tb1_view: "TB1View", offset: int
) -> None:
    """0 and count + 1 are refused, with the valid range."""
    count = len(tb1_view.recode_catalog.pairs)
    pair_id = 0 if offset == 0 else count + offset

    assert error_of(tb1, "recode", query=str(pair_id)) == (
        f"No recode pair with ID {pair_id} (valid range: 1-{count})."
    )


def test_recode_zeros_only_is_id_zero(tb1: "TestClient", tb1_view: "TB1View") -> None:
    """`000` is ID 0, out of range (not an empty ID)."""
    count = len(tb1_view.recode_catalog.pairs)

    assert error_of(tb1, "recode", query="000") == (
        f"No recode pair with ID 0 (valid range: 1-{count})."
    )


@pytest.mark.parametrize("query", ["-1", "abc", "1.5", "²", "\u0660\u0665"])
def test_recode_non_numeric_id_is_refused(tb1: "TestClient", query: str) -> None:
    """Signs, decimals, letters, superscripts and non-ASCII digits (Arabic-Indic 05) are not IDs."""
    assert error_of(tb1, "recode", query=query).startswith(f"Expected a numeric ID, got {query!r}.")


def test_recode_huge_id_is_an_error_not_a_500(tb1: "TestClient", tb1_view: "TB1View") -> None:
    """5000 digits (past `int`'s 4300-digit limit) is out of range, echoed cut short."""
    count = len(tb1_view.recode_catalog.pairs)

    assert error_of(tb1, "recode", query="9" * 5000) == (
        f"No recode pair with ID 999999999999... (valid range: 1-{count})."
    )


@pytest.mark.parametrize(
    ("query", "shown"),
    [("1234567890123", "123456789012..."), ("123456789012", "123456789012")],
)
def test_recode_echoed_id_is_cut_to_12_digits(
    tb1: "TestClient", tb1_view: "TB1View", query: str, shown: str
) -> None:
    """An ID longer than 12 digits is echoed as its first 12 and `...`."""
    count = len(tb1_view.recode_catalog.pairs)

    assert error_of(tb1, "recode", query=query) == (
        f"No recode pair with ID {shown} (valid range: 1-{count})."
    )


def test_buddy_same_axis_twice_is_refused(tb1: "TestClient") -> None:
    """Two rarities can't both apply: say so instead of listing nothing."""
    assert error_of(tb1, "buddies", query="Z", filter2="ss") == (
        "Both 'SS' and 'Z' are a rarity -- give one per axis."
    )


def test_buddy_three_word_name_split_across_params(tb1: "TestClient") -> None:
    """`!tb1.buddy Staff of Zeus` arrives as `Staff` + `of Zeus`: still the companion."""
    text = ok_text(tb1, "buddies", query="Staff", filter2="of Zeus")

    assert text.startswith("## **Staff of Zeus**\n-# Rarity SS | Type: Staff")


def test_buddy_filter_combo_lists_exactly_the_matches(
    tb1: "TestClient", tb1_view: "TB1View"
) -> None:
    """`Z Staff` lists every Z Staff companion, and nothing else."""
    expected = sorted(
        entry.name
        for entry in tb1_view.buddy_catalog.entries
        if entry.rarity == "Z" and entry.type_ == "Staff"
    )

    listing = ok_text(tb1, "buddies", query="staff", filter2="z")

    assert listing.startswith(f"**Z + Staff ({len(expected)})**")  # axis order, not typed order
    assert sorted(grid_names(listing)) == expected
