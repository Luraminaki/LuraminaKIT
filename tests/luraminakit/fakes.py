"""Stand-ins for the Discord objects the bot touches, recording what it sends."""

import contextlib
from typing import TYPE_CHECKING, final

from LuraminaKIT.modules.helpers.command_discovery import CommandEntry

if TYPE_CHECKING:
    import aiohttp
    import discord

    from contractsKIT.manifest import CategoryHelp, ParamDescriptor

BOT_USER_ID = 1
AUTHOR_ID = 2


@final
class FakeChannel:
    """Records what the bot sends instead of calling Discord.

    Attributes:
        sent: `(content, files)` of each message sent, in order.
    """

    def __init__(self) -> None:
        """Start with nothing sent."""
        self.sent: list[tuple[str | None, list[discord.File] | None]] = []

    async def send(
        self, content: str | None = None, *, files: "list[discord.File] | None" = None
    ) -> None:
        """Record one message.

        Args:
            content: Message text.
            files: Attachments.
        """
        self.sent.append((content, files))

    def typing(self) -> "contextlib.nullcontext[None]":
        """Stand in for the typing indicator.

        Returns:
            An async context manager doing nothing.
        """
        return contextlib.nullcontext()


@final
class FakeUser:
    """A Discord user: a message author, or the bot itself.

    Attributes:
        id: User ID.
        bot: Whether the user is a bot.
        mention: How to mention them.
        name: Display name.
    """

    def __init__(self, *, bot: bool, user_id: int = AUTHOR_ID) -> None:
        """Create a user.

        Args:
            bot: Whether the user is a bot.
            user_id: Their ID (the bot's own user is `BOT_USER_ID`).
        """
        self.id: int = user_id
        self.bot: bool = bot
        self.mention: str = f"<@{user_id}>"
        self.name: str = "someone"


@final
class FakeMessage:
    """An incoming message, sent to a `FakeChannel`.

    Attributes:
        content: Message text.
        author: Who wrote it.
        channel: Where it was written.
        guild: Always `None` (a direct message).
        attachments: Always empty.
    """

    def __init__(self, content: str, *, from_bot: bool = False) -> None:
        """Create a message.

        Args:
            content: Message text.
            from_bot: Whether a bot wrote it.
        """
        self.content: str = content
        self.author: FakeUser = FakeUser(bot=from_bot)
        self.channel: FakeChannel = FakeChannel()
        self.guild: None = None
        self.attachments: list[object] = []


@final
class FakeInteractionResponse:
    """`interaction.response`: records the first reply and whether it was deferred.

    Attributes:
        messages: `(content, ephemeral)` of each reply.
        deferred: Whether `defer` was called.
    """

    def __init__(self) -> None:
        """Start with no reply."""
        self.messages: list[tuple[str | None, bool]] = []
        self.deferred: bool = False

    async def send_message(self, content: str | None = None, *, ephemeral: bool = False) -> None:
        """Record a reply.

        Args:
            content: Reply text.
            ephemeral: Whether only the caller sees it.
        """
        self.messages.append((content, ephemeral))

    async def defer(self, *, thinking: bool = False) -> None:
        """Record the acknowledgement.

        Args:
            thinking: Whether Discord shows "thinking..." (ignored).
        """
        del thinking
        self.deferred = True


@final
class FakeFollowup:
    """`interaction.followup`: records the follow-up messages.

    Attributes:
        sent: Each follow-up's text.
    """

    def __init__(self) -> None:
        """Start with no follow-up."""
        self.sent: list[str] = []

    async def send(self, content: str) -> None:
        """Record a follow-up.

        Args:
            content: Its text.
        """
        self.sent.append(content)


@final
class FakeInteraction:
    """A slash command invocation.

    Attributes:
        user: Who ran the command.
        response: The first reply's recorder.
        followup: The follow-ups' recorder.
    """

    def __init__(self, user_id: int = AUTHOR_ID) -> None:
        """Create an interaction.

        Args:
            user_id: ID of the user running the command.
        """
        self.user: FakeUser = FakeUser(bot=False, user_id=user_id)
        self.response: FakeInteractionResponse = FakeInteractionResponse()
        self.followup: FakeFollowup = FakeFollowup()


def command_entry(  # pylint: disable=too-many-arguments  # one per field
    name: str,
    *,
    module_name: str = "tb1",
    params: "list[ParamDescriptor] | None" = None,
    aliases: list[str] | None = None,
    description: str = "",
    attachment_paths: list[str] | None = None,
    category_help: "dict[str, CategoryHelp] | None" = None,
) -> CommandEntry:
    """Build a discovered command, as `build_commands` would.

    Args:
        name: Command name.
        module_name: Module advertising it.
        params: Its query parameters.
        aliases: Its aliases.
        description: Its description.
        attachment_paths: Its companion files' paths.
        category_help: Category help advertised by its module.

    Returns:
        The command, on port 8002 at `/api/<module>/<name>`.
    """
    return CommandEntry(
        name=name,
        port=8002,
        path=f"/api/{module_name}/{name}",
        module_name=module_name,
        module_description=f"{module_name} module",
        category_help=category_help or {},
        query_params=params or [],
        aliases=aliases or [],
        description=description,
        attachment_paths=attachment_paths or [],
    )


def command_map(*commands: CommandEntry) -> dict[str, CommandEntry]:
    """Key commands by name and alias, as the bot does.

    Args:
        *commands: The commands.

    Returns:
        Name/alias -> command.
    """
    return {key: command for command in commands for key in (command.name, *command.aliases)}


def cast_session() -> "aiohttp.ClientSession":
    """Stand in for the HTTP session, unused once the HTTP helpers are replaced.

    Returns:
        A placeholder typed as a session.
    """
    return object()  # pyright: ignore[reportReturnType]
