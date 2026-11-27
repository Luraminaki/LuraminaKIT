"""The llm module's `/chat`: every completion server failure worded for the user."""

import asyncio
import socket
from typing import TYPE_CHECKING

import pydantic
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from modulesKIT.modules.llm.api_views import LlmView
from modulesKIT.modules.llm.llm_client import LlmClient, LlmSettings

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from modulesKIT.modules.helpers.generic_config import AppConfig

COMPLETIONS = "/v1/chat/completions"
PAYLOADS = web.AppKey("payloads", list[object])


def reply_with(content: str) -> dict[str, object]:
    """Build an OpenAI-style completion body.

    Args:
        content: The assistant's message.

    Returns:
        The body.
    """
    return {"choices": [{"message": {"role": "assistant", "content": content}}]}


async def answer(request: web.Request) -> web.Response:
    """Record the request and answer `  hello  `.

    Args:
        request: The completion request.

    Returns:
        A valid completion.
    """
    request.app[PAYLOADS].append(await request.json())
    return web.json_response(reply_with("  hello  "))


async def server_error(_request: web.Request) -> web.Response:
    """Fail like a crashed server.

    Args:
        _request: Ignored.

    Returns:
        HTTP 500.
    """
    return web.Response(status=500)


async def no_choice(_request: web.Request) -> web.Response:
    """Answer a completion without any choice.

    Args:
        _request: Ignored.

    Returns:
        The body.
    """
    return web.json_response({"choices": []})


async def blank(_request: web.Request) -> web.Response:
    """Answer an empty completion.

    Args:
        _request: Ignored.

    Returns:
        The body.
    """
    return web.json_response(reply_with("  \n "))


async def not_json(_request: web.Request) -> web.Response:
    """Answer something that isn't JSON.

    Args:
        _request: Ignored.

    Returns:
        The body.
    """
    return web.Response(text="<html>proxy error</html>")


async def never(_request: web.Request) -> web.Response:
    """Never answer before the client gives up.

    Args:
        _request: Ignored.

    Returns:
        Nothing in practice: the handler is cancelled when the server stops.
    """
    _ = await asyncio.Event().wait()  # never set: no timing race with the client
    return web.Response()


@pytest.fixture(name="server")
async def fixture_server() -> "AsyncIterator[TestServer]":
    """Serve one fake completion server per behaviour, each under its own prefix.

    Yields:
        The running server.
    """
    app = web.Application()
    app[PAYLOADS] = []
    handlers = {
        "ok": answer,
        "error": server_error,
        "no-choice": no_choice,
        "blank": blank,
        "not-json": not_json,
        "never": never,
    }
    for prefix, handler in handlers.items():
        _ = app.router.add_post(f"/{prefix}{COMPLETIONS}", handler)
    server = TestServer(app)  # typed as such: `async with` would widen it to BaseTestServer
    async with server:
        yield server


@pytest.fixture(name="view")
async def fixture_view(app_config: "AppConfig") -> "AsyncIterator[LlmView]":
    """Build the llm module from the shipped configuration.

    Args:
        app_config: The shipped configuration.

    Yields:
        The views; their HTTP session is closed afterwards.
    """
    view = LlmView(module_name="llm", modules_config=app_config)
    yield view
    await view.aclose()


async def chat_with(view: LlmView, base_url: str, wait: float = 5.0) -> dict[str, object]:
    """Point the module at a completion server and chat once.

    Args:
        view: The llm module.
        base_url: The completion server.
        wait: Seconds the module waits for a reply (its `timeout` setting).

    Returns:
        The `StandardResponse`, as a dict.
    """
    await view.aclose()
    view.client = LlmClient(LlmSettings(base_url=base_url, timeout=wait))
    return (await view.chat("hi")).model_dump()


async def test_reply_is_stripped_and_the_request_well_formed(
    view: LlmView, server: "TestServer"
) -> None:
    """The reply comes back trimmed; the request carries the system prompt and no stream."""
    response = await chat_with(view, str(server.make_url("/ok/")))

    assert response == {"status": "SUCCESS", "data": "hello", "error": ""}
    [payload] = server.app[PAYLOADS]
    assert payload == {
        "model": "local-model",
        "messages": [
            {"role": "system", "content": "You are a helpful assistant."},
            {"role": "user", "content": "hi"},
        ],
        "max_tokens": 512,
        "temperature": 0.7,
        "stream": False,
    }


@pytest.mark.parametrize("prefix", ["no-choice", "blank", "not-json"])
async def test_unusable_reply(view: LlmView, server: "TestServer", prefix: str) -> None:
    """No choice, blank content or a non-JSON body: one plain message."""
    response = await chat_with(view, str(server.make_url(f"/{prefix}")))

    assert response["error"] == "The completion server sent an unusable reply."


async def test_http_error_is_a_request_failure(view: LlmView, server: "TestServer") -> None:
    """A 5xx answer says the request failed, with the status."""
    response = await chat_with(view, str(server.make_url("/error")))

    assert response["status"] == "ERROR"
    assert str(response["error"]).startswith("Completion server request failed: ")
    assert "status=500" in str(response["error"])


async def test_timeout_says_how_long_it_waited(view: LlmView, server: "TestServer") -> None:
    """A server that never answers: the message gives the configured wait."""
    response = await chat_with(view, str(server.make_url("/never")), wait=0.1)

    assert response["error"] == "The completion server gave no reply within 0.1s."


async def test_unreachable_server_asks_whether_it_runs(view: LlmView) -> None:
    """Nothing listening (the usual case: llama-server not started) is said plainly."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
    base_url = f"http://127.0.0.1:{port}"

    response = await chat_with(view, base_url)

    assert response["error"] == f"Can't reach the completion server at {base_url} -- is it running?"


@pytest.mark.parametrize(
    "settings",
    [{"timeout": 115.1}, {"timeout": 0}, {"temperature": 2.1}, {"max_tokens": 0}],
)
def test_out_of_range_settings_are_refused(settings: dict[str, float]) -> None:
    """Timeouts past the bot's 120 s cap, odd temperatures and empty replies fail at startup."""
    with pytest.raises(pydantic.ValidationError):
        _ = LlmSettings.model_validate(settings)


def test_settings_accept_config_strings() -> None:
    """config.json's `data` holds strings only: numbers are converted."""
    settings = LlmSettings.model_validate({"timeout": "115", "max_tokens": "64"})

    assert (settings.timeout, settings.max_tokens) == (115.0, 64)
