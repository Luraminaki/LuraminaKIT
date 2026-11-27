#!/usr/bin/env python3
"""HTTP routes of the tb1 module (Terra Battle 1 companion).

@author: Luraminaki
"""

import logging
from typing import TYPE_CHECKING, Any

from fastapi.responses import FileResponse

from contractsKIT.envelope import StandardResponse
from contractsKIT.manifest import ParamDescriptor
from modulesKIT.modules.helpers import generic_api_views
from modulesKIT.modules.tb1 import (
    buddy,
    characters,
    daily_quest,
    events,
    items,
    monsters,
    pact_roll,
    recode,
)

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Callable, Coroutine

    from modulesKIT.modules.helpers.generic_config import AppConfig
    from modulesKIT.modules.tb1._catalog import NameIndexedCatalog, RarityCatalog

logger = logging.getLogger(__name__)

_SHOWN_ID_DIGITS = 12  # an absurdly long ID is echoed back cut to this length


def _make_event_handler(
    catalog: events.EventCatalog, key: str
) -> "Callable[[], Coroutine[None, None, StandardResponse[str]]]":
    """Build a route handler for one event.

    A separate `async def <key>(self): ...` method per event doesn't scale to the
    dozens of static event-info commands this module has -- one shared handler
    factory, looped over every entry in `catalog`, keeps this file's size independent
    of how many events exist. The Discord command name (`key`, e.g. `tb1.kino.odin`)
    is passed to `add_route`'s `name=` explicitly rather than set as this function's
    own `__name__`, since it isn't a valid Python identifier.

    Args:
        catalog: The loaded event catalog to render from.
        key: The event's key in `catalog.events`.

    Returns:
        A coroutine function suitable for `GenericViews.add_route`.
    """

    async def handler() -> StandardResponse[str]:
        """Render the event's info card.

        Returns:
            The rendered card.
        """
        return StandardResponse[str].ok(catalog.render(key))

    return handler


def _make_flowchart_handler(
    path: "pathlib.Path",
) -> "Callable[[], Coroutine[None, None, FileResponse]]":
    """Build a route handler serving one local flowchart image as raw bytes.

    Registered directly on `self.api_router`, not via `add_route` -- raw bytes
    don't fit `StandardResponse[T]`. `path` is resolved once at registration time
    (the caller already confirmed it exists via `EventCatalog.flowchart_path`),
    rather than re-checked on every request.

    Args:
        path: The flowchart image file to serve.

    Returns:
        A coroutine function suitable for `self.api_router.add_api_route`.
    """

    async def handler() -> FileResponse:
        """Serve the flowchart image.

        Returns:
            The image file, named after its file on disk.
        """
        return FileResponse(path, filename=path.name)

    return handler


def _answer(catalog: "NameIndexedCatalog[Any]", query: str, unknown: str) -> StandardResponse[str]:
    """Serve a catalog command's query (see `NameIndexedCatalog.answer`).

    Args:
        catalog: The catalog behind the command.
        query: The user's query.
        unknown: What `query` should have named, for the error message.

    Returns:
        The catalog's answer, or an error naming what wasn't found.
    """
    text = catalog.answer(query)
    if text is None:
        return StandardResponse[str].fail(f"Unknown {unknown}: {query!r}")
    return StandardResponse[str].ok(text)


class TB1View(generic_api_views.GenericViews):
    """Exposes the tb1 commands: rolls, daily quests, catalogs, recodes, one route per event.

    Command names are dotted (`tb1.kino.odin`, `tb1.world.mutohlambda`, ...), not
    valid Python identifiers, so every route here passes `add_route`'s `name=`
    explicitly rather than relying on the endpoint's own `__name__`.
    """

    def __init__(self, module_name: str, modules_config: "AppConfig") -> None:
        """Load the tb1 data and register this module's routes.

        Args:
            module_name: Name of this module in `modules_config`.
            modules_config: Loaded application configuration.
        """
        super().__init__(module_name, modules_config)

        self.roller: pact_roll.PactRoller = pact_roll.PactRoller(self.data_dir)
        self.schedule: daily_quest.DailyQuestSchedule = daily_quest.DailyQuestSchedule()
        self.catalog: events.EventCatalog = events.EventCatalog(self.data_dir)
        self.roster: RarityCatalog = characters.load_characters(self.data_dir)
        self.monster_roster: RarityCatalog = monsters.load_monsters(self.data_dir)
        self.item_catalog: items.ItemCatalog = items.ItemCatalog(self.data_dir)
        self.buddy_catalog: buddy.BuddyCatalog = buddy.BuddyCatalog(self.data_dir)
        self.recode_catalog: recode.RecodeCatalog = recode.RecodeCatalog(
            self.roster, self.monster_roster
        )

        # description= is deliberately omitted below -- every one of these commands
        # has a matching entry in data/tb1/command_help.json, which add_route already
        # prefers over description= when present (see GenericViews.add_route). Keeping
        # a second, always-overridden copy of the same text here would just be a
        # second place to (mis)maintain the same wording.
        self.add_route(
            "/roll",
            self.tb1roll,
            methods=["GET"],
            response_model=StandardResponse[str],
            name="tb1.utils.roll",
            aliases=["tb1.r"],
            params=[
                ParamDescriptor(name="pulls", required=True, type_="int"),
                ParamDescriptor(name="pof", required=True, type_="bool"),
                ParamDescriptor(name="base", required=True),
            ],
        )

        self.add_route(
            "/daily_quest",
            self.tb1dq,
            methods=["GET"],
            response_model=StandardResponse[str],
            name="tb1.utils.dq",
            aliases=["tb1.dq"],
            params=[ParamDescriptor(name="days", required=False, type_="int")],
        )

        self.add_route(
            "/characters",
            self.tb1char,
            methods=["GET"],
            response_model=StandardResponse[str],
            name="tb1.char",
            params=[ParamDescriptor(name="query", required=False)],
        )

        self.add_route(
            "/monsters",
            self.tb1mon,
            methods=["GET"],
            response_model=StandardResponse[str],
            name="tb1.mon",
            params=[ParamDescriptor(name="query", required=False)],
        )

        self.add_route(
            "/items",
            self.tb1item,
            methods=["GET"],
            response_model=StandardResponse[str],
            name="tb1.item",
            params=[ParamDescriptor(name="query", required=False)],
        )

        self.add_route(
            "/buddies",
            self.tb1buddy,
            methods=["GET"],
            response_model=StandardResponse[str],
            name="tb1.buddy",
            params=[
                ParamDescriptor(name="query", required=False),
                ParamDescriptor(name="filter2", required=False),
            ],
        )

        self.add_route(
            "/search",
            self.tb1search,
            methods=["GET"],
            response_model=StandardResponse[str],
            name="tb1.search",
            params=[ParamDescriptor(name="query", required=False)],
        )

        self.add_route(
            "/recode",
            self.tb1recode,
            methods=["GET"],
            response_model=StandardResponse[str],
            name="tb1.recode",
            params=[ParamDescriptor(name="query", required=False)],
        )

        for key, info in self.catalog.events.items():
            flowchart_path = self.catalog.flowchart_path(key)
            attachment_paths: list[str] = []

            if flowchart_path is not None:
                flowchart_route = f"/events/{key}/flowchart"
                attachment_paths.append(flowchart_route)
                self.api_router.add_api_route(
                    flowchart_route, _make_flowchart_handler(flowchart_path), methods=["GET"]
                )

            self.add_route(
                f"/events/{key}",
                _make_event_handler(self.catalog, key),
                methods=["GET"],
                response_model=StandardResponse[str],
                description=info.title,
                name=key,
                aliases=info.aliases,
                attachment_paths=attachment_paths,
            )

    async def tb1roll(self, pulls: int, pof: bool, base: str) -> StandardResponse[str]:
        """Simulate `pulls` TB1 pact rolls.

        Args:
            pulls: Number of rolls to simulate, 1-100.
            pof: Whether Pact of Fellowship has been completed.
            base: Lowest remaining rarity in the player's pool (`B`/`A`/`S`/`SS`/`Z`).

        Returns:
            A `StandardResponse` wrapping the rendered roll results, or an error
            if `pulls`/`base` were invalid.
        """
        problem = self.roller.check(pulls, pof, base)
        if problem is not None:
            return StandardResponse[str].fail(problem)
        return StandardResponse[str].ok(self.roller.render(self.roller.roll(pulls, pof, base)))

    async def tb1char(self, query: str = "") -> StandardResponse[str]:
        """List one rarity tier of playable characters, or look one up by name.

        Args:
            query: A rarity grade (any casing), a character name (spaces/apostrophes/
                casing don't matter), `random`, or empty for a usage hint.

        Returns:
            The tier, the character's card or the usage hint; an error if `query`
            matched neither a rarity in use nor a character.
        """
        return _answer(self.roster, query, "character or rarity")

    async def tb1mon(self, query: str = "") -> StandardResponse[str]:
        """List one rarity tier of monsters, or look one up by name.

        Args:
            query: A rarity grade (any casing), a monster name, `random`, or empty for
                a usage hint.

        Returns:
            The tier, the monster's card or the usage hint; an error if `query`
            matched neither a rarity in use nor a monster.
        """
        return _answer(self.monster_roster, query, "monster or rarity")

    async def tb1item(self, query: str = "") -> StandardResponse[str]:
        """List one item category, or look up one item by name.

        Args:
            query: A category (spaces/hyphens optional, e.g. `Tickets` or `power-up`),
                an item name, `random`, or empty for a usage hint.

        Returns:
            The category, the item's card or the usage hint; an error if `query`
            matched neither a category nor an item.
        """
        return _answer(self.item_catalog, query, "item or category")

    async def tb1buddy(self, query: str = "", filter2: str = "") -> StandardResponse[str]:
        """List TB1 companions by rarity/type/Omicron tier (up to two), or find one by name.

        Args:
            query: A rarity grade, wiki type, or Omicron tier to list, a
                companion name to look it up, or empty for a usage hint.
            filter2: A second rarity/type/Omicron tier to additionally filter
                by (any order relative to `query`), or empty for a single-axis
                listing / name lookup.

        Returns:
            A `StandardResponse` wrapping the rendered listing, companion info
            card, or usage hint -- or an error if nothing matched.
        """
        if not filter2:
            return _answer(self.buddy_catalog, query, "companion, rarity, type, or Omicron tier")

        axes: dict[str, str] = {}
        unresolved: list[str] = []

        for token in (query, filter2):
            resolved = self.buddy_catalog.resolve_axis(token)
            if resolved is None:
                unresolved.append(token)
                continue

            axis, value = resolved
            if axis in axes:
                axis_name = axis.rstrip("_")
                return StandardResponse[str].fail(
                    f"Both {value!r} and {axes[axis]!r} are a {axis_name} -- give one per axis."
                )
            axes[axis] = value

        if unresolved:
            # LuraminaKIT hands every word after the first to the last parameter, so
            # a multi-word name (`Healing Wand`) arrives split across both: it's a name
            # lookup, not two filters.
            entry = self.buddy_catalog.find(f"{query} {filter2}")
            if entry is not None:
                return StandardResponse[str].ok(self.buddy_catalog.render_entry(entry))
            return StandardResponse[str].fail(
                f"Unknown companion, rarity, type, or Omicron tier: {unresolved!r}"
            )

        return StandardResponse[str].ok(self.buddy_catalog.render_filtered(**axes))

    async def tb1search(self, query: str = "") -> StandardResponse[str]:
        """Search characters, monsters, items, and companions at once for a name.

        Saves having to already know which of the four catalogs a name belongs
        to -- useful since a few names exist in more than one (e.g. "Bahamut" is
        both a playable character and a companion), in which case every match
        is returned, labeled by which catalog it came from.

        Args:
            query: Name to search for, in any casing/spacing (see `_catalog.normalize`).

        Returns:
            A `StandardResponse` wrapping the matching info card(s), or an error
            if `query` was empty or matched nothing.
        """
        if not query.strip():
            return StandardResponse[str].fail(
                "Give a name to search for, e.g. `!tb1.search Bahamut`."
            )

        hits: list[tuple[str, str]] = []

        character = self.roster.find(query)
        if character is not None:
            hits.append(("Character", self.roster.render_entry(character)))

        monster = self.monster_roster.find(query)
        if monster is not None:
            hits.append(("Monster", self.monster_roster.render_entry(monster)))

        item = self.item_catalog.find(query)
        if item is not None:
            hits.append(("Item", self.item_catalog.render_entry(item)))

        companion = self.buddy_catalog.find(query)
        if companion is not None:
            hits.append(("Companion", self.buddy_catalog.render_entry(companion)))

        if not hits:
            return StandardResponse[str].fail(
                f"No character, monster, item, or companion named {query!r}."
            )

        if len(hits) == 1:
            return StandardResponse[str].ok(hits[0][1])

        return StandardResponse[str].ok(
            "\n\n".join(f"**[{label}]**\n{card}" for label, card in hits)
        )

    async def tb1recode(self, query: str = "") -> StandardResponse[str]:
        """List every recode pair, or show one pair's wiki links by ID.

        Args:
            query: A 1-based pair ID (per the list's own numbering) to show that
                pair's wiki links, or empty for the full numbered list.

        Returns:
            A `StandardResponse` wrapping the rendered list or pair card, or an
            error if `query` was given but wasn't a valid pair ID.
        """
        digits = query.strip()
        if not digits:
            return StandardResponse[str].ok(self.recode_catalog.render_list())
        # ASCII only: `isdecimal` also accepts other scripts' digits, whose zeros
        # `lstrip("0")` below would not strip.
        if not (digits.isascii() and digits.isdecimal()):
            return StandardResponse[str].fail(
                f"Expected a numeric ID, got {query!r}. Use `!tb1.recode` to see the list."
            )

        count = len(self.recode_catalog.pairs)
        significant = digits.lstrip("0") or "0"
        # More digits than the last ID is out of range anyway; `int` also refuses numbers
        # past 4300 digits (an HTTP 500 instead of this answer).
        rendered = (
            self.recode_catalog.render_pair(int(significant))
            if len(significant) <= len(str(count))
            else None
        )
        if rendered is None:
            shown = (
                significant
                if len(significant) <= _SHOWN_ID_DIGITS
                else f"{significant[:_SHOWN_ID_DIGITS]}..."
            )
            return StandardResponse[str].fail(
                f"No recode pair with ID {shown} (valid range: 1-{count})."
            )

        return StandardResponse[str].ok(rendered)

    async def tb1dq(self, days: int = 3) -> StandardResponse[str]:
        """Forecast the daily quest rotation for the next `days` days.

        Args:
            days: Number of days to forecast, 1-7. Defaults to 3.

        Returns:
            A `StandardResponse` wrapping the rendered forecast, or an error if
            `days` was out of range.
        """
        problem = daily_quest.check_days(days)
        if problem is not None:
            return StandardResponse[str].fail(problem)
        return StandardResponse[str].ok(self.schedule.render(self.schedule.forecast(days)))
