#!/usr/bin/env python3
"""Typo suggestions and `/help` reply rendering.

Kept separate from Discord API glue -- see `LuraminaKIT/HOWTO.md`.
"""

import difflib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from contractsKIT.manifest import CategoryHelp, ParamDescriptor
    from LuraminaKIT.modules.helpers.command_discovery import CommandEntry

# Hard cap on a category's *short* hint (its line in a parent listing) -- a
# safety net, not the primary control: short hints are meant to be
# hand-written short already (see command_help.json's "short" field), but this
# guarantees a tree listing stays bounded even if one isn't. Doesn't apply to
# the full `summary` shown when a category is drilled all the way into.
MAX_CATEGORY_HINT_LENGTH = 80
_TRUNCATION_MARKER = " [...]"


def _format_param(param: "ParamDescriptor") -> str:
    """Render one query param as `<name>`/`[name]`, tagged with its type when non-default.

    `type_` defaults to `'str'` on most params (the common case, e.g. a free-text
    `query`), so only showing it when it differs (`int`/`bool`/...) keeps the
    usual case uncluttered while still surfacing the cases where getting the
    type wrong would actually break the call (e.g. `!tb1.utils.roll`'s `pulls`/`pof`).

    Args:
        param: The param to render.

    Returns:
        `<name>`/`[name]`, or `<name:type>`/`[name:type]` if `type_ != 'str'`.
    """
    label = param.name if param.type_ == "str" else f"{param.name}:{param.type_}"
    return f"<{label}>" if param.required else f"[{label}]"


def _format_usage(command: "CommandEntry", prefix: str) -> str:
    """Render a command's usage line: `prefix name <required> [optional]`, plus its aliases.

    Args:
        command: The command to render.
        prefix: The bot's command prefix (e.g. `"!"`).

    Returns:
        The command's invocation, e.g.
        `` `!tb1.utils.roll <pulls:int> <pof:bool> <base>` (alias: `!tb1.r`) ``.
    """
    tokens = [f"{prefix}{command.name}", *(_format_param(param) for param in command.query_params)]
    usage = f"`{' '.join(tokens)}`"

    if command.aliases:
        usage += " (alias: " + ", ".join(f"`{prefix}{alias}`" for alias in command.aliases) + ")"

    return usage


def _canonical_commands(commands: dict[str, "CommandEntry"]) -> list["CommandEntry"]:
    """Every discovered command once, de-duplicated across its name and aliases.

    `commands` has one dict entry per name *and* per alias, all pointing at the
    same `CommandEntry` -- this keeps only the entry actually keyed by its own
    canonical name.

    Args:
        commands: Currently known commands.

    Returns:
        One `CommandEntry` per real command.
    """
    return [command for name, command in commands.items() if name == command.name]


def suggest_command(
    typed: str, commands: dict[str, "CommandEntry"], limit: int = 3, cutoff: float = 0.6
) -> list[str]:
    """Suggest known command names closest to a mistyped one.

    Only covers `!`-prefixed module commands -- `/help`/`/status`/`/reload` are
    slash commands now, in their own separate namespace Discord itself handles
    autocomplete for, so there's nothing to typo-correct there. Tries canonical
    names first (the form shown in `/help`). Only falls back to also matching
    against aliases if nothing canonical scored well enough -- aliases catch
    more typos, but tend to surface several near-duplicate suggestions for the
    same underlying command, which is worse when a canonical match exists.

    Args:
        typed: The mistyped command name, as the user typed it (already
            lowercased by the caller, matching how `commands` is keyed).
        commands: Currently known commands, keyed by every name/alias (see `build_commands`).
        limit: Max number of suggestions to return.
        cutoff: Minimum `difflib` similarity ratio (0-1) to count as a match --
            see `difflib.get_close_matches`.

    Returns:
        Up to `limit` suggested command names, closest first, or `[]` if
        nothing scored above `cutoff`.
    """
    canonical_names = [command.name for command in _canonical_commands(commands)]
    matches = difflib.get_close_matches(typed, canonical_names, n=limit, cutoff=cutoff)
    if matches:
        return matches

    return difflib.get_close_matches(typed, list(commands.keys()), n=limit, cutoff=cutoff)


def _next_segment(name: str, path: str) -> str:
    """The dot-segment of `name` immediately after `path`.

    Args:
        name: A canonical command name, e.g. `tb1.kino.bahamut`.
        path: The path already drilled into, e.g. `tb1` or `''` for the root.

    Returns:
        The next segment, e.g. `kino` for `name="tb1.kino.bahamut"`, `path="tb1"`.
    """
    remainder = name[len(path) + 1 :] if path else name
    return remainder.split(".", 1)[0]


def _render_leaf(command: "CommandEntry", prefix: str) -> str:
    """Render one command as a single bulleted usage + description line.

    Kept deliberately compact -- full per-parameter detail (hints, types,
    required/optional) lives in `_render_command_card`, one `/help
    path:<command>` away, rather than repeated inline for every command in
    a listing that might show a dozen of them at once.

    Args:
        command: The command to render.
        prefix: The bot's command prefix (e.g. `"!"`).

    Returns:
        A single markdown bullet line.
    """
    usage = _format_usage(command, prefix)
    return f"- {usage} -- {command.description}" if command.description else f"- {usage}"


def _truncate(text: str, max_len: int) -> str:
    """Hard-cap `text` at `max_len` characters, marking it if cut.

    Args:
        text: The text to cap.
        max_len: Maximum length of the returned string, marker included.

    Returns:
        `text` unchanged if it already fits, else cut short with a trailing
        `` [...] `` marker whose own length counts toward `max_len`.
    """
    if len(text) <= max_len:
        return text
    return text[: max_len - len(_TRUNCATION_MARKER)].rstrip() + _TRUNCATION_MARKER


def _render_param_detail(param: "ParamDescriptor") -> str:
    """Render one query param as a bulleted `name (type, required/optional)` line.

    Args:
        param: The param to render.

    Returns:
        A bullet line like `- name (type, required)`, plus ` -- hint` if the
        param has one. `type` is omitted when it's the default `'str'`,
        matching `_format_param`.
    """
    tags = [] if param.type_ == "str" else [param.type_]
    tags.append("required" if param.required else "optional")
    base = f"- `{param.name}` ({', '.join(tags)})"
    return f"{base} -- {param.hint}" if param.hint else base


def _render_command_card(command: "CommandEntry", prefix: str) -> str:
    """Render one command as a full "info card": usage, aliases, description, parameters.

    Used when `/help path:<command>` names an exact command with nothing
    nested under it, i.e. asking about one specific command directly -- as
    opposed to `_render_leaf`'s compact one-liner, used when a command is just
    one entry among several other commands/categories being listed together.

    Args:
        command: The command to render.
        prefix: The bot's command prefix (e.g. `"!"`).

    Returns:
        Markdown text: the usage line as a fenced code block (doubling as the
        card's title -- no separate bold heading), aliases, the description
        (if any), and a `**Parameters**` block (only if the command takes any).
        The usage line is a fenced block rather than inline code specifically
        so Discord's one-click copy button shows on it -- this is the one
        place in `/help` spread out enough for a block-level element not to
        break a compact line (unlike `_render_leaf`'s tree lines).
    """
    usage_tokens = [
        f"{prefix}{command.name}",
        *(_format_param(param) for param in command.query_params),
    ]
    usage_block = [f"```\n{' '.join(usage_tokens)}\n```"]
    if command.aliases:
        usage_block.append("Alias: " + ", ".join(f"`{prefix}{alias}`" for alias in command.aliases))
    blocks = ["\n".join(usage_block)]

    if command.description:
        blocks.append(command.description)

    if command.query_params:
        param_block = [
            "**Parameters**",
            *(_render_param_detail(param) for param in command.query_params),
        ]
        blocks.append("\n".join(param_block))

    return "\n\n".join(blocks)


def _find_category_help(entries: "list[CommandEntry]", category: str) -> "CategoryHelp | None":
    """Find a category's help text, advertised by any of the commands under it.

    Args:
        entries: Commands belonging to the category.
        category: The category's dotted path, e.g. `"tb1.kino"`.

    Returns:
        Its help text from the module's `command_help.json`, or `None`.
    """
    return next(
        (entry.category_help[category] for entry in entries if category in entry.category_help),
        None,
    )


def _render_category_line(category: str, members: "list[CommandEntry]") -> str:
    """Render a collapsed category: name, command count, short hint, drill-down hint.

    Args:
        category: The category's dotted path.
        members: Commands under it.

    Returns:
        One bullet line.
    """
    help_entry = _find_category_help(members, category)
    short_hint = (
        _truncate(help_entry.short or help_entry.summary, MAX_CATEGORY_HINT_LENGTH)
        if help_entry is not None
        else ""
    )
    hint_suffix = f" -- {short_hint}" if short_hint else ""
    return f"- **{category}** ({len(members)}){hint_suffix} (`/help path:{category}`)"


def _render_sections(nested: "list[CommandEntry]", path: str, prefix: str) -> list[str]:
    """Render the next level under `path`: its categories, then its commands.

    Two labeled sections instead of one interleaved list, and a category's short
    hint instead of every child command: both keep a big listing (e.g.
    `/help path:tb1`) under Discord's 2000-character limit.

    Args:
        nested: Commands under `path`.
        path: The path drilled into (`""` for the root).
        prefix: The bot's command prefix.

    Returns:
        Zero to two sections (`**Categories**`, `**Commands**`).
    """
    groups: dict[str, list[CommandEntry]] = {}
    for command in nested:
        groups.setdefault(_next_segment(command.name, path), []).append(command)

    category_lines: list[str] = []
    command_lines: list[str] = []
    for segment in sorted(groups):
        members = groups[segment]
        full_path = f"{path}.{segment}" if path else segment
        if len(members) == 1 and members[0].name == full_path:
            command_lines.append(_render_leaf(members[0], prefix))
        else:
            category_lines.append(_render_category_line(full_path, members))

    sections: list[str] = []
    if category_lines:
        sections.append("\n".join(["**Categories**", *category_lines]))
    if command_lines:
        sections.append("\n".join(["**Commands**", *command_lines]))
    return sections


def _resolve_path(
    commands: dict[str, "CommandEntry"], canonical: "list[CommandEntry]", path: str
) -> "tuple[str, CommandEntry | None, list[CommandEntry]]":
    """Find what a `/help` path names: a command, a category, or both.

    Args:
        commands: Commands keyed by every name and alias.
        canonical: Every command once.
        path: The path asked for; an alias resolves to its command's name.

    Returns:
        `(path, exact, nested)`: the canonical path, the command named exactly
        `path` (if any), and the commands under it (every command at the root).
    """
    if path in commands:
        path = commands[path].name
    if not path:
        return path, None, canonical
    exact = next((command for command in canonical if command.name == path), None)
    nested = [command for command in canonical if command.name.startswith(f"{path}.")]
    return path, exact, nested


def _render_path_header(path: str, related: "list[CommandEntry]") -> str:
    """Render a drilled-into path's title, with its full summary when it has one.

    The line one level up only showed the category's short hint; this is the one
    place with room for the full `summary`.

    Args:
        path: The path drilled into.
        related: The commands at or under `path`.

    Returns:
        The bold title line.
    """
    help_entry = _find_category_help(related, path)
    if help_entry is None or not help_entry.summary:
        return f"**{path}**"
    return f"**{path}** -- {help_entry.summary}"


def _render_root_preamble(canonical: "list[CommandEntry]", prefix: str) -> str:
    """Render the root listing's header: modules, then the slash commands.

    `/help`, `/status` and `/reload` are registered on the bot's own slash command
    tree, not advertised by a module, so they're named here explicitly.

    Args:
        canonical: Every command once.
        prefix: The bot's command prefix.

    Returns:
        The preamble text.
    """
    # Grouped by advertising module, not by first dot-segment: they differ for
    # anyquotes, whose `quote` command doesn't carry the module's name.
    modules_seen: dict[str, str] = {}
    for command in canonical:
        _ = modules_seen.setdefault(command.module_name, command.module_description)
    module_lines = [
        f"- **{name}** -- {description}" if description else f"- **{name}**"
        for name, description in sorted(modules_seen.items())
    ]
    return "\n".join(
        [
            "**Modules**",
            *module_lines,
            "",
            "**Available commands**",
            "`/help [path]`, `/status`, `/reload` -- bot utility commands "
            + "(slash-only; `/reload` is owner-only)",
            f"Module commands below use the `{prefix}` prefix instead (not slash), "
            + f"e.g. `{prefix}tb1.char Z`:",
        ]
    )


def build_help_text(commands: dict[str, "CommandEntry"], prefix: str, path: str = "") -> str:
    """Render discovered commands for the `/help` reply, drilling into `path`.

    Commands are grouped by splitting their dotted name on `.`, not by which
    module advertised them: `/help` alone shows only the first segment of every
    command (e.g. `tb1`, `quote`); `/help path:tb1` shows tb1's own next segment
    (`utils`, `kino`, ...); `/help path:tb1.kino` shows tb1.kino's actual
    commands. A segment with no further children (e.g. `quote`, or
    `tb1.kino.bahamut`) is rendered as a full command line at whatever depth it's
    reached, instead of a collapsed category -- this is what keeps the top-level
    listing from growing forever as more dotted commands are added. Naming one
    specific command exactly (e.g. `/help path:tb1.utils.roll`) instead renders
    that command alone as a full info card (`_render_command_card`) -- title,
    description, usage, and one line per parameter -- rather than the compact
    single-line form used everywhere else.

    `commands` only ever holds module-discovered (`!`-prefixed) commands --
    `/help`/`/status`/`/reload` themselves are registered directly on the bot's
    slash command tree, not via a module's `/url-list`, so they'd otherwise be
    entirely invisible here. The root-level listing calls them out explicitly
    instead, since "the help command doesn't mention its own siblings" is exactly
    the kind of gap that makes a help command less useful than it should be.

    Args:
        commands: Currently known commands.
        prefix: The bot's command prefix (e.g. `"!"`), shown in usage lines.
        path: Dot-separated path already drilled into, e.g. `"tb1.kino"`. Empty
            (the default) means the root listing.

    Returns:
        Markdown text for the requested level, or a "nothing found" message if
        `path` doesn't match any known command or category.
    """
    canonical = _canonical_commands(commands)
    if not canonical:
        return "No commands discovered yet -- is a modulesKIT module running?"

    path, exact, nested = _resolve_path(commands, canonical, path)
    if exact is None and not nested:
        return f"No commands found under `{path}` -- try `/help` with no path."
    if exact is not None and not nested:
        return _render_command_card(exact, prefix)

    # A command that is also a category prefix leads with its own line.
    lines = [_render_leaf(exact, prefix)] if exact is not None else []
    lines += _render_sections(nested, path, prefix)
    if not path:
        return "\n\n".join([_render_root_preamble(canonical, prefix), *lines])

    related = ([exact] if exact is not None else []) + nested
    return "\n\n".join([_render_path_header(path, related), *lines])
