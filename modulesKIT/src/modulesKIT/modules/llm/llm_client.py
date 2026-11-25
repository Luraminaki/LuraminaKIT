#!/usr/bin/env python3
"""Client for a locally-running OpenAI-compatible completion server.

Deliberately doesn't embed an inference engine (e.g. `llama-cpp-python`) in
this process -- this module is a thin HTTP client to whatever's already
serving an OpenAI-compatible `/v1/chat/completions` endpoint (llama.cpp's own
`llama-server`, matching this module's intended use, but also Ollama/LM
Studio/vLLM without any code change here). Swapping the model being served is
entirely that server's own concern (e.g. restarting `llama-server` with a
different `-m` path) -- this client never needs to know or care which model
answered.

@author: Luraminaki
"""

import logging

import aiohttp
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# The bot waits this much longer than the module does, so the module's own timeout
# error (clear message) reaches the user rather than the bot's generic one.
BOT_TIMEOUT_MARGIN_SECONDS = 5.0
# `contractsKIT.RouteDescriptor.timeout` is at most 120 s, margin included.
MAX_TIMEOUT_SECONDS = 120.0 - BOT_TIMEOUT_MARGIN_SECONDS


class LlmSettings(BaseModel):
    """The llm module's settings (`data` of its config.json entry; numbers may be strings).

    Attributes:
        base_url: Root URL of the OpenAI-compatible server.
        model: Model name sent with each request.
        system_prompt: System message prepended to each conversation.
        max_tokens: Maximum length of a reply, in tokens.
        temperature: Sampling temperature.
        timeout: Seconds to wait for the server's reply.
    """

    base_url: str = "http://127.0.0.1:8080"
    model: str = "local-model"
    system_prompt: str = "You are a helpful assistant."
    max_tokens: int = Field(default=512, gt=0)
    temperature: float = Field(default=0.7, ge=0, le=2)
    timeout: float = Field(default=60.0, gt=0, le=MAX_TIMEOUT_SECONDS)


class _ChatMessage(BaseModel):
    """One message in an OpenAI-style chat completion response."""

    role: str = ""
    content: str = ""


class _ChatChoice(BaseModel):
    """One completion choice in an OpenAI-style chat completion response."""

    message: _ChatMessage = _ChatMessage()


class _ChatCompletionResponse(BaseModel):
    """The subset of an OpenAI-style `/v1/chat/completions` response this client needs."""

    choices: list[_ChatChoice] = []


class LlmClient:
    """Sends chat completions to a configured OpenAI-compatible server."""

    def __init__(self, settings: LlmSettings) -> None:
        """Keep the connection settings; the HTTP session opens on first use.

        Args:
            settings: The module's validated settings.
        """
        self.base_url: str = settings.base_url.rstrip("/")
        self.model: str = settings.model
        self.system_prompt: str = settings.system_prompt
        self.max_tokens: int = settings.max_tokens
        self.temperature: float = settings.temperature
        self.timeout: float = settings.timeout

        self._session: aiohttp.ClientSession | None = None

    async def _get_session(self) -> aiohttp.ClientSession:
        """Return the shared session, opening it on first use.

        Not opened in `__init__` -- that runs before uvicorn starts the event
        loop, and `aiohttp.ClientSession` needs one already running.

        Returns:
            The shared, reused-across-calls session.
        """
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    async def aclose(self) -> None:
        """Close the shared session, if it was ever opened."""
        if self._session is not None and not self._session.closed:
            await self._session.close()
        self._session = None

    async def complete(self, prompt: str) -> str:
        """Send `prompt` as a single-turn chat completion request.

        Args:
            prompt: The user's message.

        Returns:
            The model's reply, stripped of leading/trailing whitespace.

        Raises:
            aiohttp.ClientError: On a connection failure or non-2xx response
                (e.g. the completion server isn't running).
            ValueError: If the response parsed but carried no usable content.
        """
        session = await self._get_session()
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": prompt},
            ],
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "stream": False,
        }

        async with session.post(
            f"{self.base_url}/v1/chat/completions",
            json=payload,
            timeout=aiohttp.ClientTimeout(self.timeout),
        ) as response:
            response.raise_for_status()
            raw_body = await response.text()

        parsed = _ChatCompletionResponse.model_validate_json(raw_body)
        content = parsed.choices[0].message.content.strip() if parsed.choices else ""

        if not content:
            raise ValueError(f"Completion response carried no usable content: {raw_body!r}")

        return content
