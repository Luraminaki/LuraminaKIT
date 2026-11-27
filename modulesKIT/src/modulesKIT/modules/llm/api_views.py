#!/usr/bin/env python3
"""HTTP routes of the llm module.

@author: Luraminaki
"""

import logging
from typing import TYPE_CHECKING, override

import aiohttp

from contractsKIT.envelope import StandardResponse
from contractsKIT.manifest import ParamDescriptor
from modulesKIT.modules.helpers import generic_api_views
from modulesKIT.modules.llm import llm_client

if TYPE_CHECKING:
    from modulesKIT.modules.helpers.generic_config import AppConfig

logger = logging.getLogger(__name__)


class LlmView(generic_api_views.GenericViews):
    """Exposes the `/chat` route backed by `llm_client.LlmClient`."""

    def __init__(self, module_name: str, modules_config: "AppConfig") -> None:
        """Validate the completion-server settings and register `/chat`.

        Args:
            module_name: Name of this module in `modules_config`.
            modules_config: Loaded application configuration.
        """
        super().__init__(module_name, modules_config)
        settings = llm_client.LlmSettings.model_validate(self.module_data)
        self.client: llm_client.LlmClient = llm_client.LlmClient(settings)
        self.add_route(
            "/chat",
            self.chat,
            methods=["GET"],
            response_model=StandardResponse[str],
            name="llm.chat",
            params=[ParamDescriptor(name="prompt", required=True)],
            timeout=self.client.timeout + llm_client.BOT_TIMEOUT_MARGIN_SECONDS,
        )

    @override
    async def aclose(self) -> None:
        """Close the completion server's HTTP session."""
        await self.client.aclose()

    async def chat(self, prompt: str) -> StandardResponse[str]:
        """Send `prompt` to the configured completion server.

        Args:
            prompt: The user's message.

        Returns:
            A `StandardResponse` wrapping the model's reply, or an error if the
            completion server is unreachable or returned something unusable.
        """
        try:
            reply = await self.client.complete(prompt)
        except aiohttp.ClientConnectorError as err:
            # By far the most likely failure for this module specifically -- the
            # completion server (e.g. llama-server) just isn't running. The raw
            # exception repr is full of socket/proxy internals that mean nothing
            # to a Discord user; a clean, actionable message is worth the special case.
            logger.error("Completion server unreachable at %s -- %r", self.client.base_url, err)
            return StandardResponse[str].fail(
                f"Can't reach the completion server at {self.client.base_url} "
                + "-- is it running?"
            )
        except aiohttp.ClientError as err:
            logger.error("Completion server request failed -- %r", err)
            return StandardResponse[str].fail(f"Completion server request failed: {err!r}")
        except TimeoutError:
            logger.error("Completion server gave no reply within %ss", self.client.timeout)
            return StandardResponse[str].fail(
                f"The completion server gave no reply within {self.client.timeout:g}s."
            )
        except ValueError as err:  # unparsable reply, or one without content
            logger.error("Unusable completion reply -- %s", err)
            return StandardResponse[str].fail("The completion server sent an unusable reply.")

        return StandardResponse[str].ok(reply)
