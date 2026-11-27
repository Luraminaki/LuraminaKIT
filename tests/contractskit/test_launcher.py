"""Launcher helpers: loading the configuration file, setting up logging."""

import json
import logging
from typing import TYPE_CHECKING

import pytest

from contractsKIT.launcher import load_launcher_config
from contractsKIT.logging_utils import configure_launcher_logging

if TYPE_CHECKING:
    import pathlib


def read_json(path: "pathlib.Path") -> object:
    """Load a JSON document.

    Args:
        path: The file.

    Returns:
        Its content, whatever its type.
    """
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize(("content", "given"), [(None, False), ("{not json", False), ("[]", True)])
def test_unusable_config_exits_with_an_error(
    tmp_path: "pathlib.Path",
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    content: str | None,
    given: bool,
) -> None:
    """A missing, malformed or invalid file stops the launcher with code 1, logged."""
    path = tmp_path / "config.json"
    if content is not None:
        _ = path.write_text(content, encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["main.py", *(["-c", str(path)] if given else [])])

    def validate(file: "pathlib.Path") -> object:
        """Accept any JSON object.

        Args:
            file: The configuration file.

        Returns:
            Its parsed content.

        Raises:
            ValueError: The file holds JSON that is not an object.
        """
        data = read_json(file)
        if not isinstance(data, dict):
            raise ValueError("not an object")
        return data

    with pytest.raises(SystemExit) as exit_info:
        _ = load_launcher_config(path, validate, logging.getLogger("test"))

    assert exit_info.value.code == 1
    assert str(path) in caplog.text


def test_given_config_file_wins(tmp_path: "pathlib.Path", monkeypatch: pytest.MonkeyPatch) -> None:
    """`-c <file>` is loaded instead of the default file."""
    chosen = tmp_path / "chosen.json"
    _ = chosen.write_text('{"name": "chosen"}', encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["main.py", "-c", str(chosen)])

    config = load_launcher_config(tmp_path / "default.json", read_json, logging.getLogger("test"))

    assert config == {"name": "chosen"}


@pytest.mark.parametrize(("variable", "level"), [(None, logging.INFO), ("debug", logging.DEBUG)])
def test_log_level_comes_from_the_environment(
    tmp_path: "pathlib.Path", monkeypatch: pytest.MonkeyPatch, variable: str | None, level: int
) -> None:
    """INFO by default; `LOG_LEVEL` lowers or raises it for every logger."""
    if variable is None:
        monkeypatch.delenv("LOG_LEVEL", raising=False)
    else:
        monkeypatch.setenv("LOG_LEVEL", variable)

    configure_launcher_logging(logging.getLogger("launcher"), str(tmp_path / "app"))

    assert logging.getLogger().level == level


def test_console_logging_can_be_turned_off(
    tmp_path: "pathlib.Path", monkeypatch: pytest.MonkeyPatch
) -> None:
    """`LOG_TO_CONSOLE=0` keeps the file handler only (run.py's modules)."""
    monkeypatch.setenv("LOG_TO_CONSOLE", "0")

    configure_launcher_logging(logging.getLogger("launcher"), str(tmp_path / "app"))

    kinds = [type(handler).__name__ for handler in logging.getLogger().handlers]
    assert kinds == ["RotatingFileHandler"]
