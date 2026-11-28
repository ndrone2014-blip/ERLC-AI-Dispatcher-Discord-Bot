"""Weekly community report (v6.0, original): one embed a week summarising what actually happened.

Built only from recorded data (member joins, moderation cases, in-game records, shifts, applications, incidents,
ER:LC sessions). Optional, posted once per ISO week to a channel the server chooses; nothing is invented.
"""
from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING, Any

from .common import ValidationError, fmt_duration, utcnow

if TYPE_CHECKING:
    from .platform import CommunityPlatform

DEFAULTS = {"enabled": False, "channel_id": None, "weekday": 0, "hour": 15}
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


class WeeklyReport:
    def __init__(self, p: "CommunityPlatform"):
        self.p = p
        self.db = p.db

    async def settings(self, guild_id: int) -> dict:
        return await self.p.settings(guild_id, "weekly_report", DEFAULTS)

    async def update_settings(self, guild_id: int, changes: dict, actor_id: int, *, valid_channel=None) -> dict:
        clean: dict[str, Any] = {}
        if "enabled" in changes:
            clean["enabled"] = bool(changes["enabled"])
        if "channel_id" in changes:
            clean["channel_id"] = (valid_channel(changes["channel_id"]) if valid_channel else changes["channel_id"]) or None
        if "weekday" in changes:
            w = int(changes["weekday"])
            if not 0 <= w <= 6:
                raise ValidationError("Pick a day of the week.")
            clean["weekday"] = w
        if "hour" in changes:
            hr = int(changes["hour"])
            if not 0 <= hr <= 23:
                raise ValidationError("Hour must be 0-23 (UTC).")
            clean["hour"] = hr
        out = await self.p.update_settings(guild_id, "weekly_report", DEFAULTS, clean, actor_id)
        if out["enabled"] and not out["channel_id"]:
            raise ValidationError("Choose a channel for the weekly report.")
        return out

    async def _count(self, sql: str, params: tuple) -> int:
        try:
            return int(await self.db.fetchval(sql, params, 0))
        except Exception:
            return 0

    async def build(self, guild_id: int, now: dt.datetime | None = None) -> dict:
        now = now or utcnow()
        since = (now - dt.timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        p = (guild_id, since)
        joins = await self._count("SELECT COUNT(*) FROM member_events WHERE guild_id = ? AND kind = 'join' AND at >= ?", p)
        leaves = await self._count("SELECT COUNT(*) FROM member_events WHERE guild_id = ? AND kind = 'leave' AND at >= ?", p)
        cases = await self._count("SELECT COUNT(*) FROM mod_cases WHERE guild_id = ? AND created_at >= ?", p)
        ingame = await self._count("SELECT COUNT(*) FROM erlc_mod_records WHERE guild_id = ? AND created_at >= ?", p)
        apps = await self._count("SELECT COUNT(*) FROM applications WHERE guild_id = ? AND created_at >= ?", p)
        approved = await self._count("SELECT COUNT(*) FROM applications WHERE guild_id = ? AND status = 'approved' AND updated_at >= ?", p)
        incidents = await self._count("SELECT COUNT(*) FROM incidents WHERE guild_id = ? AND created_at >= ?", p)
        ingame_joins = await self._count("SELECT COUNT(*) FROM erlc_player_events WHERE guild_id = ? AND kind = 'join' AND at >= ?", p)
        players = await self._count("SELECT COUNT(DISTINCT roblox_id) FROM erlc_player_events WHERE guild_id = ? AND kind = 'join' AND at >= ?", p)
        top = await self.db.fetchall("SELECT user_id, SUM(duration_s) s, COUNT(*) n FROM shifts WHERE guild_id = ? AND started_at >= ? "
                                     "AND duration_s IS NOT NULL GROUP BY user_id ORDER BY s DESC LIMIT 5", p)
        hours = sum(int(r["s"] or 0) for r in top)
        week = f"{(now - dt.timedelta(days=7)).strftime('%b %d')} – {now.strftime('%b %d')}"
        fields = [
            {"name": "👋 Members", "value": f"+{joins} joined · {leaves} left", "inline": True},
            {"name": "🎮 ER:LC", "value": f"{players} unique players · {ingame_joins} joins", "inline": True},
            {"name": "🛡️ Moderation", "value": f"{cases} Discord case(s) · {ingame} in-game record(s)", "inline": True},
            {"name": "📝 Applications", "value": f"{apps} new · {approved} approved", "inline": True},
            {"name": "🚨 Dispatch", "value": f"{incidents} incident(s)", "inline": True},
            {"name": "⏱️ Staff shifts", "value": f"{fmt_duration(hours) if hours else '0m'} total (top 5)", "inline": True},
        ]
        if top:
            fields.append({"name": "🏆 Most active staff", "value": "\n".join(f"{i}. <@{r['user_id']}> — {fmt_duration(r['s'])} ({r['n']} shift(s))"
                                                                         for i, r in enumerate(top, 1))[:1024], "inline": False})
        return {"title": f"🐝 Weekly report · {week}", "color": 0xF2B233, "fields": fields,
                "description": "What happened in the last 7 days, from Hive Dispatch's records.",
                "footer": {"text": "Hive Dispatch | ERLC • Weekly report"}, "timestamp": True}

    async def send_now(self, guild_id: int) -> str | None:
        s = await self.settings(guild_id)
        if not s["channel_id"]:
            return "Choose a channel first."
        _, err = await self.p.actions.send(guild_id, int(s["channel_id"]), embed=await self.build(guild_id))
        return err

    async def tick(self, guild_id: int, now: dt.datetime | None = None) -> bool:
        now = now or utcnow()
        s = await self.settings(guild_id)
        if not s["enabled"] or not s["channel_id"] or now.weekday() != int(s["weekday"]) or now.hour < int(s["hour"]):
            return False
        week = now.strftime("%G-W%V")
        if await self.db.get_config(guild_id, "weekly_report_last", None) == week:
            return False
        await self.db.set_config(guild_id, "weekly_report_last", week)  # mark first: never posts twice in a week
        await self.send_now(guild_id)
        return True
