"""The real modules, built from the shipped configuration and data."""

from typing import TYPE_CHECKING

import pytest
from fastapi.testclient import TestClient

from modulesKIT.modules.anyquotes.api_views import QuotesView
from modulesKIT.modules.helpers.generic_app import generic_create_app
from modulesKIT.modules.llm.api_views import LlmView
from modulesKIT.modules.tb1.api_views import TB1View

if TYPE_CHECKING:
    from modulesKIT.modules.helpers.generic_api_views import GenericViews
    from modulesKIT.modules.helpers.generic_config import AppConfig

# Module, its views, and some of its commands -> (aliases, bot-side timeout).
MODULES: list[tuple[str, "type[GenericViews]", dict[str, tuple[list[str], float]]]] = [
    ("anyquotes", QuotesView, {"quote": ([], 5.0)}),
    (
        "tb1",
        TB1View,
        {"tb1.utils.roll": (["tb1.r"], 5.0), "tb1.char": ([], 5.0), "tb1.search": ([], 5.0)},
    ),
    # The shipped 60 s completion timeout, plus the bot's margin.
    ("llm", LlmView, {"llm.chat": ([], 65.0)}),
]


@pytest.mark.parametrize(("name", "view_class", "expected"), MODULES)
def test_module_builds_and_advertises_its_routes(
    app_config: "AppConfig",
    name: str,
    view_class: "type[GenericViews]",
    expected: dict[str, tuple[list[str], float]],
) -> None:
    """Each module starts from the shipped config and lists its commands at `/url-list`."""
    app = generic_create_app(app_config, view_class(module_name=name, modules_config=app_config))
    _ = app.openapi()  # resolves every route annotation, as FastAPI does at runtime

    response = TestClient(app).get(f"/api/{name}/url-list")

    assert response.status_code == 200
    routes = {route["name"]: route for route in response.json()["data"]["routes"]}
    for command, (aliases, timeout) in expected.items():
        assert (routes[command]["aliases"], routes[command]["timeout"]) == (aliases, timeout)


def test_llm_session_is_closed_on_shutdown(app_config: "AppConfig") -> None:
    """The completion server's HTTP session is closed when the app stops."""
    view = LlmView(module_name="llm", modules_config=app_config)
    with TestClient(generic_create_app(app_config, view)) as client:
        session = client.portal.call(view.client._get_session)  # pyright: ignore[reportPrivateUsage, reportOptionalMemberAccess]  # pylint: disable=protected-access

    assert session.closed


@pytest.mark.parametrize("query", ["Healing Wand", "healing wand", "HealingWand"])
def test_multi_word_companion_name_is_found(tb1: TestClient, query: str) -> None:
    """`!tb1.buddy Healing Wand` reaches the route as two words: still a name lookup."""
    first, _, rest = query.partition(" ")

    response = tb1.get("/api/tb1/buddies", params={"query": first, "filter2": rest})

    assert response.json()["status"] == "SUCCESS"
    assert "Healing Wand" in response.json()["data"]


def test_two_filters_still_combine(tb1: TestClient) -> None:
    """Two real filters (rarity + type) still give a filtered listing."""
    listing = tb1.get("/api/tb1/buddies", params={"query": "Z", "filter2": "Staff"}).json()
    bogus = tb1.get("/api/tb1/buddies", params={"query": "Z", "filter2": "Nonsense"}).json()

    assert listing["status"] == "SUCCESS"
    assert listing["data"].startswith("**Z + Staff (")
    assert bogus == {
        "status": "ERROR",
        "data": None,
        "error": "Unknown companion, rarity, type, or Omicron tier: ['Nonsense']",
    }


def test_event_card_embeds_the_banner_not_the_wiki_preview(tb1: TestClient) -> None:
    """The banner link embeds (the picture shows); the wiki link's preview is suppressed."""
    card = tb1.get("/api/tb1/events/tb1.special.vengefulheart").json()["data"]

    assert "- [Banner](https://" in card
    assert "- [Wiki Content](<https://" in card


@pytest.mark.parametrize(
    ("route", "params", "error"),
    [
        ("roll", {"pulls": 0, "pof": False, "base": "B"}, "pulls must be between 1 and 100, got 0"),
        ("roll", {"pulls": 5, "pof": False, "base": "Q"}, "Unknown base rarity: 'Q'"),
        ("recode", {"query": "abc"}, "Expected a numeric ID, got 'abc'"),
        ("daily_quest", {"days": 9}, "days must be between 1 and 7, got 9"),
    ],
)
def test_invalid_requests_get_a_readable_error(
    tb1: TestClient, route: str, params: dict[str, str | int], error: str
) -> None:
    """Bad input is checked up front and answered in plain words (not an exception repr)."""
    response = tb1.get(f"/api/tb1/{route}", params=params).json()

    assert response["status"] == "ERROR"
    assert response["error"].startswith(error)
