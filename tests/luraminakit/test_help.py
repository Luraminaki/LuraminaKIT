"""`/help` rendering and typo suggestions for unknown commands."""

import asyncio
from typing import TYPE_CHECKING

import pytest

from contractsKIT.manifest import CategoryHelp, ParamDescriptor
from LuraminaKIT.modules.helpers.command_discovery import build_commands, merge_module_commands
from LuraminaKIT.modules.helpers.command_help import (
    MAX_CATEGORY_HINT_LENGTH,
    build_help_text,
    suggest_command,
)
from modulesKIT.modules.anyquotes.api_views import QuotesView
from modulesKIT.modules.llm.api_views import LlmView
from modulesKIT.modules.tb1.api_views import TB1View
from tests.luraminakit.fakes import command_entry, command_map

if TYPE_CHECKING:
    from LuraminaKIT.modules.helpers.command_discovery import CommandEntry
    from modulesKIT.modules.helpers.generic_api_views import GenericViews
    from modulesKIT.modules.helpers.generic_config import AppConfig

DISCORD_LIMIT = 2000
ROLL = command_entry(
    "tb1.utils.roll",
    aliases=["tb1.r"],
    description="Simulates pact rolls.",
    params=[
        ParamDescriptor(name="pulls", required=True, type_="int", hint="How many."),
        ParamDescriptor(name="base", required=False),
    ],
)
COMMANDS = command_map(
    ROLL,
    command_entry("tb1.utils.dq"),
    command_entry("tb1.char", description="Looks a character up."),
    command_entry("quote", module_name="anyquotes"),
)


def names(*commands: str) -> "dict[str, CommandEntry]":
    """Build a command map of bare commands.

    Args:
        *commands: Their names.

    Returns:
        Name -> command.
    """
    return command_map(*(command_entry(name) for name in commands))


def test_suggestion_ties_are_stable() -> None:
    """Equally close names come in a fixed order (difflib: reverse string order)."""
    assert suggest_command("tb1.ca", names("tb1.cat", "tb1.car", "tb1.bar")) == [
        "tb1.cat",
        "tb1.car",
        "tb1.bar",
    ]


def test_suggestions_are_capped_at_the_limit() -> None:
    """Five near names give three suggestions: the reply stays short."""
    commands = names("tb1.cha", "tb1.chb", "tb1.chc", "tb1.chd", "tb1.che")

    assert len(suggest_command("tb1.ch", commands)) == 3


def test_canonical_names_win_over_aliases() -> None:
    """A close canonical name hides the aliases; only without one do aliases count."""
    commands = command_map(command_entry("tb1.utils.roll", aliases=["tb1.r"]))

    assert suggest_command("tb1.utils.rol", commands) == ["tb1.utils.roll"]
    assert suggest_command("tb1.rr", commands) == ["tb1.r"]


def test_accented_typo_still_suggests() -> None:
    """`tb1.chár` is close enough to `tb1.char` (no normalization needed)."""
    assert suggest_command("tb1.chár", names("tb1.char")) == ["tb1.char"]


def test_far_name_gets_no_suggestion() -> None:
    """Below the cutoff there is nothing to suggest."""
    assert suggest_command("tb1.xx", names("tb1.char")) == []


def test_help_root_lists_modules_and_slash_commands() -> None:
    """The root names each module, the slash commands, and the first-level entries."""
    text = build_help_text(COMMANDS, "!")

    assert "- **anyquotes** -- anyquotes module" in text
    assert "- **tb1** -- tb1 module" in text
    assert "`/help [path]`, `/status`, `/reload`" in text
    assert "- **tb1** (3) (`/help path:tb1`)" in text
    assert "- `!quote`" in text


def test_help_drills_into_a_category() -> None:
    """`tb1` lists `utils` as a category with its count, and `char` as a command."""
    text = build_help_text(COMMANDS, "!", "tb1")

    assert text.startswith("**tb1**")
    assert "**Categories**\n- **tb1.utils** (2) (`/help path:tb1.utils`)" in text
    assert "**Commands**\n- `!tb1.char` -- Looks a character up." in text


def test_help_exact_command_renders_its_card() -> None:
    """A command's own path shows its usage block, alias, description and parameters."""
    card = build_help_text(COMMANDS, "!", "tb1.utils.roll")

    assert card.startswith("```\n!tb1.utils.roll <pulls:int> [base]\n```\nAlias: `!tb1.r`")
    assert "Simulates pact rolls." in card
    assert "**Parameters**\n- `pulls` (int, required) -- How many.\n- `base` (optional)" in card


def test_help_alias_resolves_to_its_command() -> None:
    """`/help path:tb1.r` is the card of `tb1.utils.roll`."""
    assert build_help_text(COMMANDS, "!", "tb1.r") == build_help_text(
        COMMANDS, "!", "tb1.utils.roll"
    )


def test_help_unknown_path() -> None:
    """A path matching nothing points back to the root."""
    assert build_help_text(COMMANDS, "!", "nope") == (
        "No commands found under `nope` -- try `/help` with no path."
    )


def test_help_before_any_discovery() -> None:
    """With no command known, `/help` says the modules may not be running."""
    assert build_help_text({}, "!") == (
        "No commands discovered yet -- is a modulesKIT module running?"
    )


def test_category_hint_is_truncated() -> None:
    """A long short-hint is cut with ` [...]` and never exceeds the cap."""
    hint = "word " * 40
    help_ = {"tb1.utils": CategoryHelp(summary="Full text.", short=hint)}
    commands = command_map(
        command_entry("tb1.utils.a", category_help=help_), command_entry("tb1.b")
    )

    line = next(
        line for line in build_help_text(commands, "!", "tb1").splitlines() if "tb1.utils" in line
    )
    shown = line.split(" -- ", 1)[1].removesuffix(" (`/help path:tb1.utils`)")

    assert shown.endswith(" [...]")
    assert len(shown) <= MAX_CATEGORY_HINT_LENGTH


def test_drilled_category_shows_its_full_summary() -> None:
    """The category's own page has room for its full summary."""
    help_ = {"tb1.utils": CategoryHelp(summary="Full text.", short="Short.")}
    commands = command_map(command_entry("tb1.utils.a", category_help=help_))

    assert build_help_text(commands, "!", "tb1.utils").startswith("**tb1.utils** -- Full text.")


@pytest.fixture(scope="module", name="shipped_commands")
def fixture_shipped_commands(app_config: "AppConfig") -> "dict[str, CommandEntry]":
    """Discover the commands of the three shipped modules, as the bot would.

    Args:
        app_config: The shipped configuration.

    Returns:
        Name/alias -> command.
    """
    views: list[tuple[str, type[GenericViews]]] = [
        ("anyquotes", QuotesView),
        ("tb1", TB1View),
        ("llm", LlmView),
    ]
    maps: list[dict[str, CommandEntry]] = []
    for port, (name, view_class) in enumerate(views, start=8001):
        manifest = asyncio.run(
            view_class(module_name=name, modules_config=app_config).get_all_urls()
        )
        assert manifest.data is not None
        maps.append(build_commands(port, manifest.data))
    return merge_module_commands(maps)


def test_every_help_page_fits_one_discord_message(
    shipped_commands: "dict[str, CommandEntry]",
) -> None:
    """Every `/help` level of the shipped modules fits in one 2000-character message."""
    paths = {""} | {
        ".".join(command.name.split(".")[:depth])
        for command in shipped_commands.values()
        for depth in range(1, command.name.count(".") + 2)
    }

    too_long = {
        path: len(text)
        for path in sorted(paths)
        if len(text := build_help_text(shipped_commands, "!", path)) > DISCORD_LIMIT
    }

    assert too_long == {}
