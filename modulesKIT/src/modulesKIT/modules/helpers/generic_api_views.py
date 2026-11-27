#!/usr/bin/env python3
"""Base class of every module's views: router, route registration and manifest.

Created on Mon Apr 21 13:47:01 2025

@author: Luraminaki
"""

import logging
import pathlib
from typing import TYPE_CHECKING

import pydantic
from fastapi import APIRouter

from contractsKIT.envelope import StandardResponse
from contractsKIT.manifest import CategoryHelp, ModuleManifest, RouteDescriptor
from modulesKIT.modules.helpers import command_help

if TYPE_CHECKING:
    from collections.abc import Callable

    from pydantic import BaseModel

    from contractsKIT.manifest import ParamDescriptor
    from modulesKIT.modules.helpers.generic_config import AppConfig

logger = logging.getLogger(__name__)


class GenericViews:
    """Base class for a module's FastAPI views: owns its router and route manifest."""

    def __init__(self, module_name: str, modules_config: "AppConfig") -> None:
        """Initialize the router and register the `/url-list` manifest route.

        Args:
            module_name: Name of the module: its key in `modules_config.modules`, the
                router's URL prefix and its data folder's name.
            modules_config: Loaded application configuration.
        """
        module_config = modules_config.modules[module_name]
        self.module_name: str = module_name
        self.tokens: dict[str, str] = modules_config.tokens
        self.module_description: str = module_config.description
        # The module's own settings (`data` in config.json) and data folder.
        self.module_data: dict[str, str] = module_config.data
        self.data_dir: pathlib.Path = (
            pathlib.Path(modules_config.directories.data_directory) / module_name
        )
        self.command_help: dict[str, command_help.CommandHelpEntry] = (
            command_help.load_command_help(module_name, modules_config.directories.data_directory)
        )
        self._routes: list[RouteDescriptor] = []
        self._claimed: set[str] = set()  # every command name and alias registered so far

        self.api_router: APIRouter = APIRouter(prefix=f"/api/{module_name}", tags=["API"])
        self.api_router.add_api_route("/url-list", self.get_all_urls, methods=["GET"])

    def add_route(  # pylint: disable=too-many-arguments  # declarative, keyword-only options
        self,
        path: str,
        endpoint: "Callable[..., object]",
        methods: list[str],
        *,
        description: str = "",
        response_model: type["BaseModel"] | None = None,
        params: list["ParamDescriptor"] | None = None,
        aliases: list[str] | None = None,
        name: str | None = None,
        attachment_paths: list[str] | None = None,
        timeout: float = 5.0,
    ) -> None:
        """Register a route on the module's router and record it for `/url-list` advertisement.

        Kept as an explicit declaration (rather than introspecting FastAPI's route/dependant
        internals) so the advertised manifest doesn't depend on FastAPI's private attributes.

        Args:
            path: Route path, relative to the module's `/api/<module_name>` prefix.
            endpoint: Coroutine function handling the route.
            methods: HTTP methods the route accepts.
            description: Human-readable description of what the route does.
            response_model: Pydantic model FastAPI should validate the response against.
            params: Query parameters the route accepts, for advertisement purposes.
                Each one's `hint` may be overridden by a matching entry in this
                module's `command_help.json`, if it has one -- see
                `modules.helpers.command_help`.
            aliases: Extra command names LuraminaKIT should dispatch to this route,
                alongside the endpoint's own name.
            name: Command name LuraminaKIT should dispatch to this route. Defaults to
                the endpoint's own `__name__`; pass this explicitly when the desired
                command name (e.g. one containing dots) isn't a valid Python identifier
                and so can't be the endpoint's real function name.
            attachment_paths: Paths (relative to this module's own `/api/<module_name>`
                prefix) where this command's companion files can each be fetched as
                raw bytes, if it has any. This method doesn't register those routes
                itself (raw bytes don't fit `StandardResponse[T]`) -- register them
                separately on `self.api_router` and pass their paths here so
                LuraminaKIT knows to fetch and attach them.
            timeout: Seconds LuraminaKIT should wait for this route to respond
                before giving up. Defaults to a fast 5s; raise it for a route
                that's genuinely slow by nature (e.g. an LLM completion) rather
                than making every other, normally-fast command wait as long.

        Raises:
            ValueError: If a command name/alias is invalid -- see `_claim_names`.
        """
        resolved_name = name or getattr(endpoint, "__name__", path)
        self._claim_names(resolved_name, aliases or [])
        final_description, final_params = self._apply_help(resolved_name, description, params or [])

        self.api_router.add_api_route(
            path,
            endpoint,
            methods=methods,
            description=final_description,
            response_model=response_model,
        )

        self._routes.append(
            RouteDescriptor(
                path=f"/api/{self.module_name}{path}",
                name=resolved_name,
                description=final_description,
                methods=methods,
                query_params=final_params,
                response_model=response_model.__name__ if response_model else None,
                aliases=aliases or [],
                attachment_paths=attachment_paths or [],
                timeout=timeout,
            )
        )

    def _claim_names(self, name: str, aliases: list[str]) -> None:
        """Check a route's command name and aliases, then reserve them.

        Each mistake fails here, at registration, rather than downstream in
        LuraminaKIT (as a skipped collision, or a command nobody can call).

        Args:
            name: The route's command name.
            aliases: Its aliases.

        Raises:
            ValueError: If a name/alias holds an uppercase letter (LuraminaKIT
                lowercases what users type, so it could never be called), is dotted
                without starting with this module's own name (`/help` groups commands
                by dot segments, so it would be filed under another module), repeats
                another name of the same route, or is already taken on this view.
        """
        names = [name, *aliases]
        for command_name in names:
            problem = None
            if command_name != command_name.lower():
                problem = "has uppercase letters, but users' input is lowercased"
            elif "." in command_name and not command_name.startswith(f"{self.module_name}."):
                problem = f"is dotted but doesn't start with '{self.module_name}.'"
            elif command_name in self._claimed or names.count(command_name) > 1:
                problem = "is registered twice"
            if problem is not None:
                raise ValueError(
                    f"{type(self).__name__}: command name/alias {command_name!r} {problem}"
                )
        self._claimed.update(names)

    def _apply_help(
        self, name: str, description: str, params: "list[ParamDescriptor]"
    ) -> "tuple[str, list[ParamDescriptor]]":
        """Prefer the module's `command_help.json` wording over the code's, when present.

        Args:
            name: The route's command name.
            description: Description given in code.
            params: Parameters given in code.

        Returns:
            The description and parameters to advertise.
        """
        help_entry = self.command_help.get(name)
        if help_entry is None:
            return description, params
        unknown = set(help_entry.params) - {param.name for param in params}
        if unknown:
            logger.warning("command_help.json: %s has hints for unknown params %s", name, unknown)
        hinted = [
            param.model_copy(update={"hint": help_entry.params.get(param.name, param.hint)})
            for param in params
        ]
        return help_entry.summary or description, hinted

    async def aclose(self) -> None:
        """Release the module's resources (HTTP sessions...) when the app shuts down.

        Called from the app's lifespan (see `generic_create_app`). Nothing to release
        by default; modules holding resources override it.
        """

    async def get_all_urls(self) -> StandardResponse[ModuleManifest]:
        """Advertise every route registered via `add_route`.

        Returns:
            A `StandardResponse` wrapping this module's `ModuleManifest`.
        """
        try:
            # command_help.json entries whose key isn't an actual route/alias name
            # aren't a command at all -- they're a category-prefix explanation
            # (e.g. "tb1.special"), advertised separately from the per-route hints
            # `add_route` already merged in.
            category_help = {
                key: CategoryHelp(summary=entry.summary, short=entry.short)
                for key, entry in self.command_help.items()
                if key not in self._claimed and (entry.summary or entry.short)
            }

            manifest = ModuleManifest(
                module_name=self.module_name,
                description=self.module_description,
                routes=self._routes,
                category_help=category_help,
            )
        except pydantic.ValidationError as err:
            logger.error("Invalid manifest -- %s", err)
            return StandardResponse[ModuleManifest].fail(f"invalid manifest: {err}")

        return StandardResponse[ModuleManifest].ok(manifest)
