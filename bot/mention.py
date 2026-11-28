"""Reply when someone mentions Hive Dispatch (v6.0): a short, useful card, rate limited so it can't be spammed."""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

import discord

from core.version import VERSION

from . import embeds as E

if TYPE_CHECKING:
    from bot.client import DispatchBot


def is_plain_mention(bot: "DispatchBot", message: discord.Message) -> bool:
    """True for "@Hive Dispatch", "@Hive Dispatch help" or "hey @Hive Dispatch" — not for a long message that merely
    includes the mention (those may be talking *about* the bot, or be dispatch traffic)."""
    if bot.user is None or bot.user not in message.mentions or message.mention_everyone:
        return False
    if message.reference is not None and not re.search(rf"<@!?{bot.user.id}>", message.content or ""):
        return False  # replying to one of the bot's messages pings it without meaning to
    rest = re.sub(rf"<@!?{bot.user.id}>", "", message.content or "").strip(" ,.!?:").lower()
    return rest in {"", "help", "hi", "hello", "hey", "commands", "info", "dashboard", "invite", "setup", "?"}


async def mention_reply(bot: "DispatchBot", message: discord.Message) -> None:
    look = await E.look_for(bot, message.guild.id if message.guild else None)
    url = bot.settings.dashboard_public_url
    e = E.base("🐝 Thanks for mentioning Hive Dispatch!", look=look, description=(
        "The free ER:LC dispatch & community management bot.\n\n"
        "**Looking to get started?**\n"
        "• Invite Hive Dispatch to your server with the button below.\n"
        + ("• Open your server's **dashboard** to manage everything from the web.\n" if url.startswith("https://") else
           "• Run **`/dashboard web`** for this server's dashboard link.\n")
        + "• Run **`/help`** to browse every command by category.\n"
        "• Run **`/setup-guide`** for step-by-step configuration help."))
    e.set_footer(text=f"{look.footer()} • v{VERSION}")
    view = discord.ui.View(timeout=None)
    if bot.settings.invite_url.startswith("https://"):
        view.add_item(discord.ui.Button(label="Invite Hive Dispatch", url=bot.settings.invite_url, emoji="➕"))
    if url.startswith("https://"):
        view.add_item(discord.ui.Button(label="Open dashboard", url=url, emoji="🖥️"))
    try:
        await message.reply(embed=e, view=view, mention_author=False, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
        pass
