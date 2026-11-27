"""Registering a module's routes: names that could never work fail at startup."""

from typing import TYPE_CHECKING

import pytest

from contractsKIT.envelope import StandardResponse
from modulesKIT.modules.helpers.generic_api_views import GenericViews

if TYPE_CHECKING:
    from modulesKIT.modules.helpers.generic_config import AppConfig


async def endpoint() -> StandardResponse[str]:
    """Answer nothing in particular.

    Returns:
        An empty success.
    """
    return StandardResponse[str].ok("")


@pytest.fixture(name="views")
def fixture_views(app_config: "AppConfig") -> GenericViews:
    """Build bare views for the tb1 module.

    Args:
        app_config: The shipped configuration.

    Returns:
        The views, with no route registered yet.
    """
    return GenericViews("tb1", app_config)


@pytest.mark.parametrize(
    ("name", "aliases", "problem"),
    [
        ("tb1.Char", [], "uppercase"),
        ("other.char", [], "dotted"),
        ("tb1.char", ["tb1.c", "tb1.c"], "registered twice"),
        ("tb1.char", ["tb1.char"], "registered twice"),
    ],
)
def test_invalid_names_are_refused(
    views: GenericViews, name: str, aliases: list[str], problem: str
) -> None:
    """Uppercase, foreign namespace, or a name given twice: refused at registration."""
    with pytest.raises(ValueError, match=problem):
        views.add_route("/x", endpoint, ["GET"], name=name, aliases=aliases)


def test_name_taken_by_another_route_is_refused(views: GenericViews) -> None:
    """A second route can't take a name or alias the first one has."""
    views.add_route("/a", endpoint, ["GET"], name="tb1.a", aliases=["tb1.shared"])

    with pytest.raises(ValueError, match="registered twice"):
        views.add_route("/b", endpoint, ["GET"], name="tb1.b", aliases=["tb1.shared"])
