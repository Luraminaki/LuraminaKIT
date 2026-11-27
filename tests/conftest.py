"""Fixtures shared by the whole test suite."""

import logging
import pathlib
import socket
from typing import TYPE_CHECKING

import pytest

from modulesKIT.modules.helpers.generic_app import load_app_config

if TYPE_CHECKING:
    from collections.abc import Iterator

    from modulesKIT.modules.helpers.generic_config import AppConfig

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
MODULES_CONFIG = REPO_ROOT / "modulesKIT" / "config.json"


@pytest.fixture(autouse=True)
def isolated_working_directory(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> "Iterator[None]":
    """Run every test from its own directory, and drop the log handlers it installed.

    Code under test must never depend on the working directory, nor write into the
    repository.

    Args:
        tmp_path: Temporary directory of the test.
        monkeypatch: Restores the working directory afterwards.

    Yields:
        Control to the test.
    """
    monkeypatch.chdir(tmp_path)
    root = logging.getLogger()
    before = list(root.handlers)
    yield
    for handler in [h for h in root.handlers if h not in before]:
        root.removeHandler(handler)
        handler.close()


@pytest.fixture(scope="session")
def app_config() -> "AppConfig":
    """Load the real modulesKIT configuration, with its data directory.

    Returns:
        The validated configuration.
    """
    return load_app_config(MODULES_CONFIG, version="test")


@pytest.fixture(name="refused_port")
def fixture_refused_port() -> "Iterator[int]":
    """Hold a loopback port that refuses connections for the whole test.

    The socket stays bound but never listens, so nothing else can take the port and a connect
    to it is refused at once (on Linux). Binding, closing and reusing the number instead races
    with whatever the system hands that port to next.

    Yields:
        The port.
    """
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        yield port
