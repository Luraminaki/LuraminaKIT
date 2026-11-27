"""Fixtures of the modulesKIT tests: the real tb1 module, built once."""

from typing import TYPE_CHECKING

import pytest
from fastapi.testclient import TestClient

from modulesKIT.modules.helpers.generic_app import generic_create_app
from modulesKIT.modules.tb1.api_views import TB1View

if TYPE_CHECKING:
    from modulesKIT.modules.helpers.generic_config import AppConfig


@pytest.fixture(scope="session", name="tb1_view")
def fixture_tb1_view(app_config: "AppConfig") -> TB1View:
    """Load the tb1 module from the shipped data.

    Args:
        app_config: The shipped configuration.

    Returns:
        The module's views, catalogs included.
    """
    return TB1View(module_name="tb1", modules_config=app_config)


@pytest.fixture(scope="session", name="tb1")
def fixture_tb1(app_config: "AppConfig", tb1_view: TB1View) -> TestClient:
    """Serve the tb1 module in process.

    Args:
        app_config: The shipped configuration.
        tb1_view: The module's views.

    Returns:
        A client of the tb1 app.
    """
    return TestClient(generic_create_app(app_config, tb1_view))
