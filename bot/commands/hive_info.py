"""Information commands: /about /statistics /ping /version, and the /help system (v6.0: built from the live command tree)."""
from __future__ import annotations

import datetime as dt
import time
from typing import TYPE_CHECKING, Any, Optional

import discord
from discord import app_commands
from discord.ext import commands

from bot import embeds as E
from bot.ui import has_perm, reply, require
from core.version import CREDIT, HIGHLIGHTS, NAME, RELEASE, RELEASE_DATE, REPO_URL, VERSION
from database.models import PRIORITIES, PRIORITY_LABEL, loads, parse_iso, utcnow

if TYPE_CHECKING:
    from bot.client import DispatchBot

_HELP_CACHE: dict[str, Any] = {}
PER_PAGE = 6


def help_catalogue(bot: "DispatchBot") -> dict[str, list[dict]]:
    """Built from the live command tree (v6.0): only commands the bot really has, always up to date."""
    if "data" not in _HELP_CACHE:
        from bot.help_catalog import describe, walk_tree
        _HELP_CACHE["data"] = describe(walk_tree(list(bot.tree.get_commands())))
    return _HELP_CACHE["data"]


def _cmd_value(c: dict, perms: Optional[set]) -> str:
    lines = [E.safe(c["description"], 180)]
    if c["permissions"]:
        locked = perms is not None and not any(p in perms for p in c["permissions"])
        lines.append(("🔒 " if locked else "🔑 ") + "**Permission:** " + " · ".join(f"`{p}`" for p in c["permissions"])
                     + (" — you don't have it" if locked else ""))
    elif c.get("discord_permission"):
        lines.append("🔑 **Discord permission:** " + ", ".join(f"`{p}`" for p in c["discord_permission"][:3]))
    else:
        lines.append("🔓 **Permission:** everyone")
    if c["params"]:
        opts = []
        for p in c["params"][:6]:
            txt = f"`{p['name']}`{'' if p['required'] else ' *(optional)*'}"
            if p.get("choices"):
                txt += f" ({', '.join(p['choices'][:4])}{'…' if len(p['choices']) > 4 else ''})"
            opts.append(txt)
        lines.append("⚙️ **Options:** " + ", ".join(opts))
    lines.append(f"💡 `{E.safe(c['example'], 150)}`")
    if c.get("limitation"):
        lines.append(f"⚠️ {E.safe(c['limitation'], 200)}")
    out = "\n".join(lines)
    return out[:1020] + "…" if len(out) > 1024 else out


def help_embed(bot: "DispatchBot", section: str, look: E.Look, page: int = 0, perms: Optional[set] = None) -> discord.Embed:
    from bot.help_catalog import CATEGORIES
    data = help_catalogue(bot)
    if section == "home":
        total = sum(len(v) for v in data.values())
        e = E.base(f"🐝 {NAME} — Help", look=look, description=(
            "Talk to dispatch naturally: *“we have a vehicle crash at the bank”*, *“need EMS at the gas station”*. "
            "Use the dispatch channel, `/dispatch ask`, or the 📻 radio. In-game 911 calls arrive automatically through the official ER:LC API.\n\n"
            f"**{total} commands** in {sum(1 for v in data.values() if v)} categories. Pick one below. "
            "🔑 shows the permission a command needs; 🔒 means your roles don't include it.\n"
            "New here? Run **`/setup-guide`**."))
        for key, title, desc in CATEGORIES:
            if data.get(key):
                e.add_field(name=title, value=f"{desc}\n`{len(data[key])} command{'s' if len(data[key]) != 1 else ''}`", inline=True)
        e.add_field(name="Roleplay only", value="Hive Dispatch is part of a roleplay community — not a real emergency service. 100% free.",
                    inline=False)
        return e
    title = next((t for k, t, _ in CATEGORIES if k == section), section)
    items = data.get(section, [])
    pages = max(1, -(-len(items) // PER_PAGE))
    page = max(0, min(page, pages - 1))
    e = E.base(f"{title} Commands", look=look, description=next((d for k, _, d in CATEGORIES if k == section), None))
    for c in items[page * PER_PAGE:(page + 1) * PER_PAGE]:
        e.add_field(name=c["name"][:256], value=_cmd_value(c, perms), inline=False)
    if not items:
        e.description = "No commands in this category yet."
    e.set_footer(text=f"Page {page + 1} of {pages} • {look.footer()}")
    return e


class HelpView(discord.ui.View):
    """Category menu + page buttons (v6.0)."""

    def __init__(self, bot: "DispatchBot", look: E.Look, perms: Optional[set] = None):
        super().__init__(timeout=600)
        from bot.help_catalog import CATEGORIES
        self.bot, self.look, self.perms = bot, look, perms
        self.section, self.page = "home", 0
        data = help_catalogue(bot)
        opts = [discord.SelectOption(label="Overview", value="home", emoji="🐝")]
        for k, t, d in CATEGORIES:
            if data.get(k):
                emoji, label = t.split(" ", 1)
                opts.append(discord.SelectOption(label=label, value=k, emoji=emoji, description=f"{d} ({len(data[k])})"[:100]))
        self.sel = discord.ui.Select(placeholder="Choose a category…", options=opts[:25], row=0)
        self.sel.callback = self._pick
        self.add_item(self.sel)
        self.prev = discord.ui.Button(label="Previous", emoji="◀️", style=discord.ButtonStyle.secondary, row=1)
        self.next = discord.ui.Button(label="Next", emoji="▶️", style=discord.ButtonStyle.secondary, row=1)
        self.home = discord.ui.Button(label="Overview", emoji="🏠", style=discord.ButtonStyle.secondary, row=1)
        self.prev.callback, self.next.callback, self.home.callback = self._prev, self._next, self._home
        for b in (self.prev, self.next, self.home):
            self.add_item(b)
        self._sync()

    def _sync(self) -> None:
        n = len(help_catalogue(self.bot).get(self.section, [])) if self.section != "home" else 0
        pages = max(1, -(-n // PER_PAGE))
        self.prev.disabled = self.section == "home" or self.page <= 0
        self.next.disabled = self.section == "home" or self.page >= pages - 1
        self.home.disabled = self.section == "home"

    async def _show(self, interaction: discord.Interaction) -> None:
        self._sync()
        await interaction.response.edit_message(embed=help_embed(self.bot, self.section, self.look, self.page, self.perms), view=self)

    async def _pick(self, interaction: discord.Interaction):
        self.section, self.page = self.sel.values[0], 0
        await self._show(interaction)

    async def _prev(self, interaction: discord.Interaction):
        self.page -= 1
        await self._show(interaction)

    async def _next(self, interaction: discord.Interaction):
        self.page += 1
        await self._show(interaction)

    async def _home(self, interaction: discord.Interaction):
        self.section, self.page = "home", 0
        await self._show(interaction)


async def statistics_data(bot: "DispatchBot", guild_id: int) -> dict:
    from panels.statistics import gather
    s = await gather(bot, guild_id)
    db = bot.db
    s["calls_911"] = int(await db.fetchval("SELECT COUNT(*) FROM incidents WHERE guild_id = ? AND source IN ('erlc', 'discord')",
                                           (guild_id,), 0))
    rows = await db.fetchall("SELECT recommended_departments FROM incidents WHERE guild_id = ? AND recommended_departments IS NOT NULL "
                             "ORDER BY id DESC LIMIT 2000", (guild_id,))
    by_dept: dict[str, int] = {}
    for r in rows:
        for d in loads(r["recommended_departments"], []) or []:
            by_dept[d] = by_dept.get(d, 0) + 1
    s["by_department"] = sorted(by_dept.items(), key=lambda x: -x[1])[:8]
    rows = await db.fetchall(
        "SELECT i.created_at, MIN(a.assigned_at) AS first FROM incidents i JOIN incident_assignments a ON a.incident_id = i.id "
        "WHERE i.guild_id = ? GROUP BY i.id ORDER BY i.id DESC LIMIT 500", (guild_id,))
    deltas = []
    for r in rows:
        a, b = parse_iso(r["created_at"]), parse_iso(r["first"])
        if a and b and b >= a:
            deltas.append((b - a).total_seconds())
    s["avg_response_all_s"] = sum(deltas) / len(deltas) if deltas else None
    return s


def _fmt_secs(v) -> str:
    if v is None:
        return "—"
    return f"{v:.0f} s" if v < 90 else f"{v / 60:.1f} min"


class HiveInfoCog(commands.Cog):
    def __init__(self, bot: "DispatchBot"):
        self.bot = bot

    @app_commands.command(name="about", description="About Hive Dispatch | ERLC")
    async def about(self, interaction: discord.Interaction):
        look = await E.look_for(self.bot, interaction.guild_id)
        e = E.base(f"📡 {NAME}", look=look, url=REPO_URL, description=(
            "An intelligent, realistic dispatch operation inside Discord for Emergency Response: Liberty County roleplay "
            "communities: automatic in-game 911 calls, natural-language dispatch, radio voice, unit tracking, "
            "professional logging and free AI with automatic failover.\n\n*Roleplay only — not a real emergency service.*"))
        e.add_field(name="Version", value=f"{VERSION} · {RELEASE}", inline=True)
        e.add_field(name="Servers", value=str(len(self.bot.guilds)), inline=True)
        e.add_field(name="Credits", value=CREDIT, inline=False)
        await reply(interaction, embed=e)

    @app_commands.command(name="version", description="Version and what's new in this release")
    async def version(self, interaction: discord.Interaction):
        look = await E.look_for(self.bot, interaction.guild_id)
        e = E.base(f"🐝 {NAME} — {RELEASE}", look=look, colour=0xF2B233, url=REPO_URL,
                   description=f"**Version {VERSION}** · released {RELEASE_DATE}\n\n" + "\n".join(f"• {h}" for h in HIGHLIGHTS))
        e.add_field(name="Credits", value=CREDIT, inline=False)
        await reply(interaction, embed=e)

    @app_commands.command(name="ping", description="Check Discord, database and AI latency")
    async def ping(self, interaction: discord.Interaction):
        t0 = time.perf_counter()
        await self.bot.db.fetchval("SELECT 1")
        db_ms = (time.perf_counter() - t0) * 1000
        t1 = time.perf_counter()
        from dispatch import nlu
        nlu.analyze("we have a vehicle crash at the bank, need ems")
        nlu_ms = (time.perf_counter() - t1) * 1000
        look = await E.look_for(self.bot, interaction.guild_id)
        e = E.base("🏓 Pong", look=look, colour=E.OK)
        e.add_field(name="Discord gateway", value=f"{self.bot.latency * 1000:.0f} ms", inline=True)
        e.add_field(name="Database", value=f"{db_ms:.1f} ms", inline=True)
        e.add_field(name="Local recognition", value=f"{nlu_ms:.2f} ms", inline=True)
        if interaction.guild_id:
            active = self.bot.ai.active_provider(interaction.guild_id)
            e.add_field(name="Last AI reply", value=f"{active['label']} · {active['latency_ms']} ms" if active else "—", inline=True)
            sync = self.bot.sync.guilds.get(interaction.guild_id)
            e.add_field(name="ER:LC sync", value="running" if sync and sync.task and not sync.task.done() else "not running", inline=True)
        up = utcnow() - (parse_iso(self.bot.started_at_iso) or utcnow())
        e.add_field(name="Uptime", value=str(dt.timedelta(seconds=int(up.total_seconds()))), inline=True)
        await reply(interaction, embed=e)

    @app_commands.command(name="statistics", description="Dispatch statistics (calls, incidents, response times, units)")
    @app_commands.guild_only()
    async def statistics(self, interaction: discord.Interaction):
        if not await require(interaction, "stats.view"):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        s = await statistics_data(self.bot, interaction.guild_id)
        look = await E.look_for(self.bot, interaction.guild_id)
        e = E.base("📊 Dispatch Statistics", look=look)
        e.add_field(name="911 calls", value=str(s["calls_911"]), inline=True)
        e.add_field(name="Incidents", value=str(s["total"]), inline=True)
        e.add_field(name="Last 24 h", value=str(s["last24"]), inline=True)
        e.add_field(name="Open", value=str(s["active"]), inline=True)
        e.add_field(name="Closed", value=str(s["closed"]), inline=True)
        av = s["availability"]
        e.add_field(name="Units available / assigned", value=f"{av['available']} / {av['assigned']}", inline=True)
        e.add_field(name="Avg time to first unit", value=f"24 h: {_fmt_secs(s['avg_response_s'])}\nAll time: {_fmt_secs(s['avg_response_all_s'])}",
                    inline=True)
        bp = s["by_priority"]
        e.add_field(name="By priority", value="\n".join(f"{E.PRIORITY_DOT[p]} {PRIORITY_LABEL[p]}: {bp.get(p, 0)}"
                                                        for p in reversed(PRIORITIES)), inline=True)
        e.add_field(name="By department", value="\n".join(f"`{d}` {n}" for d, n in s["by_department"]) or "—", inline=True)
        if await has_perm(interaction, "report.view_all"):
            e.add_field(name="Top categories", value="\n".join(f"{E.safe(c, 40)}: {n}" for c, n in s["by_category"][:6]) or "—",
                        inline=False)
        await interaction.followup.send(embed=e, ephemeral=True)


async def setup(bot: "DispatchBot"):
    await bot.add_cog(HiveInfoCog(bot))
