"""The one-command launcher (`run.py`): which modules start, waiting for them, stopping them."""

import http.server
import json
import socket
import subprocess
import threading
from typing import TYPE_CHECKING, cast, final, override

import pytest

import run

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Iterator


@final
class FakeClock:
    """Stands in for `run.time`: `sleep` advances `monotonic` instantly.

    Attributes:
        now: Current fake time, in seconds.
        sleeps: How many times `sleep` was called.
    """

    def __init__(self) -> None:
        """Start at zero."""
        self.now: float = 0.0
        self.sleeps: int = 0

    def monotonic(self) -> float:
        """Read the clock.

        Returns:
            The fake time.
        """
        return self.now

    def sleep(self, seconds: float) -> None:
        """Advance the clock instead of waiting.

        Args:
            seconds: How long to "sleep".
        """
        self.now += seconds
        self.sleeps += 1


@final
class FakeProcess:
    """A module subprocess.

    Attributes:
        exit_code: What `poll` answers (`None`: still running).
        stubborn: Whether the first `wait` times out.
        calls: `terminate`/`kill`/`wait` calls, in order.
    """

    def __init__(self, exit_code: int | None = None, *, stubborn: bool = False) -> None:
        """Create a process.

        Args:
            exit_code: What `poll` answers (`None`: still running).
            stubborn: Whether the first `wait` times out.
        """
        self.exit_code: int | None = exit_code
        self.stubborn: bool = stubborn
        self.calls: list[str] = []

    def poll(self) -> int | None:
        """Tell whether the process exited.

        Returns:
            Its exit code, or `None` while running.
        """
        return self.exit_code

    def terminate(self) -> None:
        """Record a polite stop."""
        self.calls.append("terminate")

    def kill(self) -> None:
        """Record a forced stop."""
        self.calls.append("kill")
        self.exit_code = -9

    def wait(self, timeout: float | None = None) -> int:
        """Wait for the process to stop.

        Args:
            timeout: Seconds to wait; `None` for as long as needed.

        Returns:
            The exit code.

        Raises:
            subprocess.TimeoutExpired: On a timed wait of a stubborn process.
        """
        self.calls.append("wait")
        if self.stubborn and timeout is not None:
            raise subprocess.TimeoutExpired("main.py", timeout)
        return self.exit_code or 0


def handles(processes: dict[str, FakeProcess]) -> "dict[str, subprocess.Popen[bytes]]":
    """Type fake processes as the real handles `run.py` takes.

    Args:
        processes: Module name -> fake process.

    Returns:
        The same mapping.
    """
    return cast("dict[str, subprocess.Popen[bytes]]", processes)


@pytest.fixture(name="clock")
def fixture_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    """Give `run.py` a clock that never really waits.

    Args:
        monkeypatch: Restores the real `time` module.

    Returns:
        The fake clock.
    """
    clock = FakeClock()
    monkeypatch.setattr(run, "time", clock)
    return clock


def answering_after(monkeypatch: pytest.MonkeyPatch, polls: int) -> list[str]:
    """Make every module answer from its `polls`-th check on.

    Args:
        monkeypatch: Restores the real check.
        polls: Checks that fail before the first success.

    Returns:
        Every URL checked, in order.
    """
    checked: list[str] = []

    def answers(url: str) -> bool:
        """Check a module.

        Args:
            url: Its `/url-list`.

        Returns:
            Whether it answers yet.
        """
        checked.append(url)
        return checked.count(url) > polls

    monkeypatch.setattr(run, "_answers", answers)
    return checked


def test_wait_until_ready_returns_once_every_module_answers(
    clock: FakeClock, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Each module is polled at its own `/url-list` until it answers, then reported ready."""
    checked = answering_after(monkeypatch, polls=2)

    run.wait_until_ready(handles({"tb1": FakeProcess()}), {"tb1": 8002})

    assert checked == ["http://127.0.0.1:8002/api/tb1/url-list"] * 3
    assert clock.sleeps == 3
    assert capsys.readouterr().out == "  tb1 ready\n"


def test_exited_module_is_reported_not_waited_on(
    clock: FakeClock, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A module that crashed is named with its log files, without waiting for the timeout."""
    checked = answering_after(monkeypatch, polls=0)

    run.wait_until_ready(handles({"llm": FakeProcess(exit_code=1)}), {"llm": 8003})

    assert checked == []
    assert clock.sleeps == 1
    assert capsys.readouterr().out == (
        "  WARNING: module 'llm' exited -- see "
        + "modulesKIT/logs/main_llm.log and main_llm.stderr.log\n"
    )


def test_timeout_names_the_modules_still_pending(
    clock: FakeClock, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Past the startup timeout, the bot starts anyway and the silent module is named."""
    _ = answering_after(monkeypatch, polls=10**6)

    run.wait_until_ready(handles({"tb1": FakeProcess()}), {"tb1": 8002})

    assert clock.now >= run.MODULE_STARTUP_TIMEOUT_SECONDS
    assert "WARNING: module 'tb1' not answering yet" in capsys.readouterr().out


def test_shutdown_terminates_running_modules_and_kills_stragglers(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Running modules get a polite stop; one that ignores it is killed; exited ones are left."""
    polite, stubborn, exited = FakeProcess(), FakeProcess(stubborn=True), FakeProcess(exit_code=0)

    run.shutdown_modules(handles({"a": polite, "b": stubborn, "c": exited}))

    assert polite.calls == ["terminate", "wait"]
    assert stubborn.calls == ["terminate", "wait", "kill", "wait"]
    assert exited.calls == ["wait"]
    assert capsys.readouterr().out == "  b didn't stop in time -- killing it\n"


def test_discover_honours_auto_start(
    tmp_path: "pathlib.Path", monkeypatch: pytest.MonkeyPatch
) -> None:
    """Modules with `auto_start` unset or true are started; `false` ones aren't."""
    config = {
        "directories": {"data_directory": "./data/"},
        "modules": {
            "a": {"port": 1},
            "b": {"port": 2, "auto_start": False},
            "c": {"port": 3, "auto_start": True},
        },
    }
    path = tmp_path / "config.json"
    _ = path.write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.setattr(run, "MODULES_CONFIG_FILE", path)

    assert run.discover_auto_start_modules() == {"a": 1, "c": 3}


@final
class NotFoundHandler(http.server.BaseHTTPRequestHandler):
    """Answers 404 to everything, quietly."""

    def do_GET(self) -> None:  # pylint: disable=invalid-name  # name imposed by http.server
        """Answer 404."""
        self.send_error(404)

    @override
    def log_message(self, format: str, *args: object) -> None:  # pylint: disable=redefined-builtin  # signature imposed by http.server
        """Log nothing.

        Args:
            format: Ignored.
            *args: Ignored.
        """
        del format, args


@pytest.fixture(name="not_found_port")
def fixture_not_found_port() -> "Iterator[int]":
    """Serve 404s on a free loopback port, from a thread.

    Yields:
        The port.
    """
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), NotFoundHandler) as server:
        # A short poll interval: `shutdown` waits up to one interval.
        thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        thread.start()
        yield server.server_address[1]
        server.shutdown()
        thread.join()


def test_an_http_error_still_counts_as_answering(not_found_port: int) -> None:
    """Any HTTP answer, even a 404, means the module listens."""
    assert run._answers(f"http://127.0.0.1:{not_found_port}/x")  # pyright: ignore[reportPrivateUsage]  # pylint: disable=protected-access


def test_nothing_listening_is_not_answering() -> None:
    """A refused connection means the module isn't up yet."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]

    assert not run._answers(f"http://127.0.0.1:{port}/x")  # pyright: ignore[reportPrivateUsage]  # pylint: disable=protected-access
