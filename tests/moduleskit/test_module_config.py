"""Loading a module's configuration and its optional `command_help.json`."""

import json
import logging
from typing import TYPE_CHECKING

import pytest

from modulesKIT.modules.helpers.command_help import load_command_help
from modulesKIT.modules.helpers.generic_api_views import GenericViews
from modulesKIT.modules.helpers.generic_app import load_app_config

if TYPE_CHECKING:
    import pathlib


def write_config(directory: "pathlib.Path", data_directory: str) -> "pathlib.Path":
    """Write a one-module `config.json`.

    Args:
        directory: Where to write it.
        data_directory: Its `data_directory` value.

    Returns:
        The file.
    """
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "config.json"
    config = {"directories": {"data_directory": data_directory}, "modules": {"demo": {"port": 1}}}
    _ = path.write_text(json.dumps(config), encoding="utf-8")
    return path


def test_relative_data_directory_is_resolved_next_to_the_config(
    tmp_path: "pathlib.Path",
) -> None:
    """`./data/` means next to `config.json`, wherever the launcher is started from."""
    config_file = write_config(tmp_path / "elsewhere", "./data/")

    config = load_app_config(config_file, version="1.2.3")

    assert config.directories.data_directory == str(tmp_path / "elsewhere" / "data")
    assert config.version == "1.2.3"


def test_absolute_data_directory_is_kept(tmp_path: "pathlib.Path") -> None:
    """An absolute directory is used as is."""
    config_file = write_config(tmp_path / "conf", str(tmp_path / "shared"))

    assert load_app_config(config_file, version="").directories.data_directory == str(
        tmp_path / "shared"
    )


@pytest.mark.parametrize("content", ["{oops", '{"demo.x": {"params": "not a dict"}}'])
def test_bad_command_help_gives_no_hints(
    tmp_path: "pathlib.Path", caplog: pytest.LogCaptureFixture, content: str
) -> None:
    """Invalid JSON or shape: no hints, an error naming the file, and the module still builds."""
    (tmp_path / "data" / "demo").mkdir(parents=True)
    help_file = tmp_path / "data" / "demo" / "command_help.json"
    _ = help_file.write_text(content, encoding="utf-8")

    with caplog.at_level(logging.ERROR):
        hints = load_command_help("demo", str(tmp_path / "data"))
        views = GenericViews("demo", load_app_config(write_config(tmp_path, "./data/"), "test"))

    assert hints == {}
    assert views.command_help == {}
    assert str(help_file) in caplog.text


def test_missing_command_help_is_silent(
    tmp_path: "pathlib.Path", caplog: pytest.LogCaptureFixture
) -> None:
    """No file is the normal case for a module: no hint, nothing logged."""
    with caplog.at_level(logging.DEBUG):
        assert load_command_help("demo", str(tmp_path)) == {}

    assert caplog.records == []
