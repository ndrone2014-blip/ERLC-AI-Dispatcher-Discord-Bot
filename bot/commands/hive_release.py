"""v6.0 Public Release commands: /join-staff, /mod-panel and /hive-updates (developers only).

/hive-updates never sends anything by itself: `send` shows the exact message and a confirmation button; only that
click (by a Hive Dispatch developer) sends the announcement to server owners.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Optional

import discord
from discord import app_commands
from discord.ext import commands

from bot import embeds as E
from bot.actions import build_embed
from bot.ui import reply
from community.common import ServiceError
from community.updates import UpdateService
from core.version import VERSION

if TYPE_CHECKING:
    from bot.client import DispatchBot

log = logging.getLogger(__name__)


async def bot_owner_ids(bot: "DispatchBot") -> set[int]:
    """The Discord application's owner (or its team members) plus BOT_OWNER_IDS from .env."""
    ids = set(getattr(bot.settings, "bot_owner_ids", set()) or set())
    cached = getattr(bot, "_owner_ids_cache", None)
    if cached is None:
        cached = set()
        try:
            app = await bot.application_info()
            if app.team:
                cached = {m.id for m in app.team.members}
            elif app.owner:
                cached = {app.owner.id}
        except discord.HTTPException:
            log.warning("Could not read the application's owner")
        bot._owner_ids_cache = cached
    return ids | cached


def _preview(a: dict, url: str) -> tuple[discord.Embed, Optional[discord.ui.View]]:
    return build_embed(UpdateService.embed(a, url))


class ConfirmSend(discord.ui.View):
    def __init__(self, bot: "DispatchBot", version: str, owner_id: int):
        super().__init__(timeout=300)
        self.bot, self.version, self.owner_id = bot, version, owner_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id == self.owner_id

    @discord.ui.button(label="Yes, send to server owners", emoji="📨", style=discord.ButtonStyle.success)
    async def yes(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.edit_message(content="📨 Sending… you'll get a summary here when it's done.", view=None)
        ups = self.bot.community.updates

        async def progress(n, total):
            if n % 10 == 0 or n == total:
                try:
                    await interaction.edit_original_response(content=f"📨 Sending… {n} of {total} owner(s) done.")
                except discord.HTTPException:
                    pass
        try:
            a = await ups.send(self.version, interaction.user.id, self.bot.community.actions.guilds(), self.bot.settings.dashboard_public_url,
                               progress=progress)
        except ServiceError as e:
            return await interaction.edit_original_response(content=f"⚠️ {e}")
        c = a["counts"]
        await interaction.edit_original_response(content=(f"✅ Update v{self.version} announced. Delivered: **{c.get('sent', 0)}** · "
                                                          f"DMs closed: {c.get('dm_closed', 0)} · Failed: {c.get('failed', 0)} · "
                                                          f"Opted out: {c.get('opted_out', 0)}"))

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def no(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.stop()
        await interaction.response.edit_message(content="Not sent. The draft is unchanged.", view=None)


class EditModal(discord.ui.Modal, title="Edit update announcement"):
    def __init__(self, bot: "DispatchBot", a: dict):
        super().__init__(timeout=900)
        self.bot, self.version = bot, a["version"]
        self.t = discord.ui.TextInput(label="Title", default=a["title"][:200], max_length=200)
        self.body = discord.ui.TextInput(label="What's new (one point per line)", style=discord.TextStyle.paragraph,
                                         default="\n".join(a["summary"])[:2000], max_length=2000)
        self.foot = discord.ui.TextInput(label="Closing line", default=(a.get("footer") or "")[:200], max_length=200, required=False)
        for x in (self.t, self.body, self.foot):
            self.add_item(x)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            a = await self.bot.community.updates.edit(self.version, title=str(self.t.value), footer=str(self.foot.value or ""),
                                                      summary=[x.strip(" •-") for x in str(self.body.value).splitlines() if x.strip(" •-")])
        except ServiceError as e:
            return await reply(interaction, f"⚠️ {e}", error=True)
        e, view = _preview(a, self.bot.settings.dashboard_public_url)
        await reply(interaction, "✏️ Saved. This is the message server owners would get:", embed=e)


class ReleaseCog(commands.Cog):
    def __init__(self, bot: "DispatchBot"):
        self.bot = bot

    # ------------------------------------------------------------------ staff join codes
    @app_commands.command(name="join-staff", description="Join a server's Hive Dispatch staff team with a join code")
    @app_commands.describe(code="The code you were given, e.g. HIVE-ABCD-EFGH-JKMN")
    async def join_staff(self, interaction: discord.Interaction, code: str):
        web = getattr(self.bot, "web", None)
        limiter = getattr(web, "join_limiter", None)
        if limiter is not None and limiter.check("join-user", interaction.user.id) is not None:
            return await reply(interaction, "⏳ Too many join attempts. Wait a few minutes and try again.", error=True)

        async def is_member(gid: int) -> bool:
            g = self.bot.get_guild(gid)
            if g is None:
                return False
            if g.get_member(interaction.user.id):
                return True
            try:
                return await g.fetch_member(interaction.user.id) is not None
            except discord.HTTPException:
                return False
        try:
            res = await self.bot.community.access.redeem(interaction.user.id, code, is_member=is_member)
        except ServiceError as e:
            return await reply(interaction, f"⚠️ {e}", error=True)
        g = self.bot.get_guild(int(res["guild_id"]))
        where = []
        url = self.bot.settings.dashboard_url
        if res["modpanel"]:
            where.append(f"Moderator Panel: {url}/#/g/{res['guild_id']}/mp")
        if res["dashboard"]:
            where.append(f"Dashboard: {url}/#/g/{res['guild_id']}/dashboard")
        msg = ("You already had this access." if res["already"] else f"✅ You joined the **{E.safe(res['group'], 60)}** group in **{E.safe(g.name if g else 'the server', 80)}**.")
        await reply(interaction, msg + ("\n" + "\n".join(where) if where else ""))

    @app_commands.command(name="mod-panel", description="Get the link to this server's Moderator Panel")
    @app_commands.guild_only()
    async def mod_panel(self, interaction: discord.Interaction):
        url = self.bot.settings.dashboard_url
        look = await E.look_for(self.bot, interaction.guild_id)
        e = E.base("🛡️ Moderator Panel", look=look, description=(
            f"Open: {url}/#/g/{interaction.guild_id}/mp\n\nSign in with Discord. You'll see the tools your roles or join code allow. "
            "Got a join code? Use `/join-staff` first."))
        await reply(interaction, embed=e)

    # ------------------------------------------------------------------ update announcements (developers only)
    updates = app_commands.Group(name="hive-updates", description="Hive Dispatch update announcements (developers only)")

    async def _guard(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id in await bot_owner_ids(self.bot):
            return True
        await reply(interaction, "⛔ Only Hive Dispatch's developers can manage update announcements.", error=True)
        return False

    async def _current(self, interaction: discord.Interaction, version: Optional[str]) -> Optional[dict]:
        ups = self.bot.community.updates
        v = version or VERSION
        a = await ups.get(v)
        if a is None and v == VERSION:
            a = await ups.ensure_draft(v) or await ups.get(v)
        if a is None:
            await reply(interaction, f"No announcement exists for v{v}.", error=True)
        return a

    @updates.command(name="preview", description="Show the update announcement exactly as server owners would get it")
    async def preview(self, interaction: discord.Interaction, version: Optional[str] = None):
        if not await self._guard(interaction):
            return
        a = await self._current(interaction, version)
        if a is None:
            return
        owners = await self.bot.community.updates.recipients(self.bot.community.actions.guilds())
        e, _ = _preview(a, self.bot.settings.dashboard_public_url)
        await reply(interaction, f"**Status:** {a['status']} · would reach **{len(owners)}** server owner(s) (one DM each). "
                                 "Edit with `/hive-updates edit`, send with `/hive-updates send`.", embed=e)

    @updates.command(name="edit", description="Edit the draft announcement")
    async def edit(self, interaction: discord.Interaction, version: Optional[str] = None):
        if not await self._guard(interaction):
            return
        a = await self._current(interaction, version)
        if a is None:
            return
        if a["status"] != "draft":
            return await reply(interaction, f"That announcement is already {a['status']}.", error=True)
        await interaction.response.send_modal(EditModal(self.bot, a))

    @updates.command(name="send", description="Review and approve sending the announcement to server owners")
    async def send(self, interaction: discord.Interaction, version: Optional[str] = None):
        if not await self._guard(interaction):
            return
        a = await self._current(interaction, version)
        if a is None:
            return
        if a["status"] not in {"draft", "sending"}:
            return await reply(interaction, f"That announcement is already {a['status']}.", error=True)
        owners = await self.bot.community.updates.recipients(self.bot.community.actions.guilds())
        e, _ = _preview(a, self.bot.settings.dashboard_public_url)
        await reply(interaction, f"⚠️ This DMs **{len(owners)}** server owner(s), once each. Owners who turned update messages off are skipped. "
                                 "Send it?", embed=e, view=ConfirmSend(self.bot, a["version"], interaction.user.id))

    @updates.command(name="cancel", description="Cancel the draft so it is never sent")
    async def cancel(self, interaction: discord.Interaction, version: Optional[str] = None):
        if not await self._guard(interaction):
            return
        try:
            a = await self.bot.community.updates.cancel(version or VERSION, interaction.user.id)
        except ServiceError as e:
            return await reply(interaction, f"⚠️ {e}", error=True)
        await reply(interaction, f"🗑️ v{a['version']} announcement cancelled. It will not be sent.")

    @updates.command(name="history", description="Past update announcements and their delivery")
    async def history(self, interaction: discord.Interaction):
        if not await self._guard(interaction):
            return
        items = await self.bot.community.updates.history()
        lines = [f"**v{a['version']}** · {a['status']} · sent {a['counts'].get('sent', 0)}, DMs closed {a['counts'].get('dm_closed', 0)}, "
                 f"failed {a['counts'].get('failed', 0)}, opted out {a['counts'].get('opted_out', 0)}" for a in items]
        await reply(interaction, embed=E.base("🐝 Update announcements", description="\n".join(lines) or "None yet."))


async def setup(bot: "DispatchBot"):
    await bot.add_cog(ReleaseCog(bot))
