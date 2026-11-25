"""Single-instance lock of the bot, and the name of its lock file."""

import importlib.util
import os
from typing import TYPE_CHECKING

import pytest

from LuraminaKIT.modules.helpers.singleton_lock import SingleInstanceLock
from tests.conftest import REPO_ROOT

if TYPE_CHECKING:
    import pathlib


def test_second_instance_is_refused_while_the_first_runs(
    tmp_path: "pathlib.Path", caplog: pytest.LogCaptureFixture
) -> None:
    """A second lock on the same file exits, naming the holder's PID."""
    path = tmp_path / "bot.lock"
    with (
        SingleInstanceLock(path),
        pytest.raises(SystemExit) as exit_info,
        SingleInstanceLock(path),
    ):
        pass

    assert exit_info.value.code == 1
    assert str(os.getpid()) in caplog.text


def test_lock_can_be_taken_again_once_released(tmp_path: "pathlib.Path") -> None:
    """Releasing the lock lets the next instance start."""
    path = tmp_path / "bot.lock"
    with SingleInstanceLock(path):
        pass
    with SingleInstanceLock(path):
        assert path.read_text(encoding="utf-8") == str(os.getpid())


def test_leftover_lock_file_does_not_block(tmp_path: "pathlib.Path") -> None:
    """A lock file left by a dead process (any content) is not a held lock."""
    path = tmp_path / "bot.lock"
    _ = path.write_text("999999", encoding="utf-8")

    with SingleInstanceLock(path):
        assert path.read_text(encoding="utf-8") == str(os.getpid())


def test_lock_file_is_named_after_the_package() -> None:
    """The launcher's lock file name comes from the package name, not a retyped string."""
    spec = importlib.util.spec_from_file_location("launcher", REPO_ROOT / "LuraminaKIT" / "main.py")
    assert spec is not None
    assert spec.loader is not None
    launcher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launcher)

    assert launcher.LOCK_FILE_NAME == "luraminakit.lock"
