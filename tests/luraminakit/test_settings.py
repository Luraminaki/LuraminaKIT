"""The bot's configuration: environment as the base, the JSON file on top."""

import json
import logging
import os
import re
from typing import TYPE_CHECKING

import pytest

from LuraminaKIT.modules.helpers.settings import (
    load_config_file,
    load_env_variables,
    load_valid_config,
    merge_configs,
)

if TYPE_CHECKING:
    import pathlib


def unset_restoring(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """Unset an environment variable, and unset it again after the test.

    `delenv` alone restores nothing for a variable that wasn't set, so a value
    `dotenv` writes into `os.environ` would leak into the next tests.

    Args:
        monkeypatch: Restores the environment.
        name: The variable.
    """
    monkeypatch.setenv(name, "")
    monkeypatch.delenv(name)


def test_merge_configs_is_deep_and_pure() -> None:
    """Nested mappings merge key by key, the override winning; no input is changed."""
    base: dict[str, object] = {"a": 1, "nested": {"x": 1, "y": 2}}
    override: dict[str, object] = {"nested": {"y": 3}, "b": 2}

    merged = merge_configs(base, override)

    assert merged == {"a": 1, "nested": {"x": 1, "y": 3}, "b": 2}
    assert base == {"a": 1, "nested": {"x": 1, "y": 2}}
    assert override == {"nested": {"y": 3}, "b": 2}


def test_override_replaces_a_non_mapping_value() -> None:
    """A list or scalar in the override replaces the base value as a whole."""
    assert merge_configs({"list": [1, 2]}, {"list": [3]}) == {"list": [3]}


def test_config_file_overrides_the_environment(
    tmp_path: "pathlib.Path", monkeypatch: pytest.MonkeyPatch
) -> None:
    """The token comes from the environment, the bot settings from the file."""
    monkeypatch.setenv("DISCORD_TOKEN", "secret")
    path = tmp_path / "config.json"
    _ = path.write_text(
        json.dumps({"bot_params": {"cmd_prefix": "??"}, "modules": []}), encoding="utf-8"
    )

    settings = load_valid_config(load_config_file(path))

    assert settings.discord_token == "secret"
    assert settings.bot_params.cmd_prefix == "??"
    assert settings.bot_params.bot_name == ""  # untouched default


def test_missing_config_file_names_the_resolved_path(tmp_path: "pathlib.Path") -> None:
    """The error gives the absolute path that was looked for."""
    with pytest.raises(FileNotFoundError, match=re.escape(str(tmp_path / "nope.json"))):
        _ = load_config_file("nope.json")  # relative: resolved from the working directory


def test_malformed_config_file_is_a_json_error(tmp_path: "pathlib.Path") -> None:
    """A syntax error in the file surfaces as such (the launcher logs and exits)."""
    path = tmp_path / "config.json"
    _ = path.write_text("{oops", encoding="utf-8")

    with pytest.raises(json.JSONDecodeError):
        _ = load_config_file(path)


def test_env_file_never_overrides_the_real_environment(
    tmp_path: "pathlib.Path", monkeypatch: pytest.MonkeyPatch
) -> None:
    """A `.env` value fills in what's missing; a variable already set wins."""
    monkeypatch.setenv("LURAMINA_TEST_SET", "real")
    unset_restoring(monkeypatch, "LURAMINA_TEST_NEW")
    env_file = tmp_path / ".env"
    _ = env_file.write_text("LURAMINA_TEST_SET=file\nLURAMINA_TEST_NEW=file\n", encoding="utf-8")

    load_env_variables(env_file)

    assert os.environ.get("LURAMINA_TEST_NEW") == "file"
    assert os.environ["LURAMINA_TEST_SET"] == "real"


def test_missing_env_file_is_a_warning(
    tmp_path: "pathlib.Path", caplog: pytest.LogCaptureFixture
) -> None:
    """No `.env` file: a warning naming it, and startup goes on."""
    with caplog.at_level(logging.WARNING):
        load_env_variables(tmp_path / ".env")

    assert str(tmp_path / ".env") in caplog.text
