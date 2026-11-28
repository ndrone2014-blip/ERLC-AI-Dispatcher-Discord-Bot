"""ER:LC automations (v6.0), built only on data the official API returns.

* Auto shifts: when a staff member whose Discord account is verified to a Roblox account joins the private server,
  a shift starts; when they leave, that automatically started shift ends. Manual shifts are never touched.
* Mod-call alerts: a new, unanswered in-game `ModCalls` entry notifies on-duty staff (dashboard bell, optional
  Discord channel with an optional role ping).
* Log forwarding: new mod calls and kill-log entries go to the `erlc_modcalls` / `erlc_kills` log categories.

The first poll after start-up is a baseline: old entries are never re-announced after a restart.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Optional

from .common import ServiceError, ValidationError, clean_text

if TYPE_CHECKING:
    from .platform import CommunityPlatform

log = logging.getLogger(__name__)
DEFAULTS = {"auto_shift": False, "auto_shift_type": "", "modcall_alerts": False, "modcall_channel_id": None, "modcall_role_id": None}


class ErlcEvents:
    def __init__(self, p: "CommunityPlatform"):
        self.p = p
        self.db = p.db
        self._seen: dict[tuple[int, str], set] = {}      # (guild, section) -> keys already handled
        self._baseline: set[tuple[int, str]] = set()
        p.bus.subscribe("erlc.players", self._on_players)

    async def settings(self, guild_id: int) -> dict:
        return await self.p.settings(guild_id, "erlc_automation", DEFAULTS)

    async def update_settings(self, guild_id: int, changes: dict, actor_id: int, *, valid_channel=None, valid_role=None) -> dict:
        clean: dict[str, Any] = {}
        for k in ("auto_shift", "modcall_alerts"):
            if k in changes:
                clean[k] = bool(changes[k])
        if "auto_shift_type" in changes:
            t = clean_text(changes["auto_shift_type"], 30)
            types = (await self.p.shifts.settings(guild_id))["types"]
            if t and t not in types:
                raise ValidationError(f"Shift type must be one of: {', '.join(types)}.")
            clean["auto_shift_type"] = t
        for k, check in (("modcall_channel_id", valid_channel), ("modcall_role_id", valid_role)):
            if k in changes:
                v = changes[k]
                clean[k] = (check(v) if check else (int(v) if v else None)) or None
        return await self.p.update_settings(guild_id, "erlc_automation", DEFAULTS, clean, actor_id)

    # ------------------------------------------------------------------ auto shifts
    async def _discord_staff(self, guild_id: int, roblox_id: str) -> Optional[int]:
        try:
            link = await self.p.verification.link_by_roblox(guild_id, int(roblox_id))
        except (TypeError, ValueError):
            return None
        if not link:
            return None
        uid = int(link["discord_id"]) if isinstance(link, dict) else int(link)
        row = await self.db.fetchone("SELECT 1 FROM staff WHERE guild_id = ? AND user_id = ? AND status IN ('active','leave')", (guild_id, uid))
        return uid if row else None

    async def _auto_ids(self, guild_id: int) -> set[int]:
        return {int(x) for x in (await self.db.get_config(guild_id, "erlc_auto_shift_ids", []) or [])}

    async def _on_players(self, e) -> None:
        try:
            s = await self.settings(e.guild_id)
            if not s["auto_shift"]:
                return
            gid = e.guild_id
            auto = await self._auto_ids(gid)
            stype = s["auto_shift_type"] or (await self.p.shifts.settings(gid))["types"][0]
            for rid in e.data.get("join_ids") or []:
                uid = await self._discord_staff(gid, rid)
                if uid is None or await self.p.shifts.current(gid, uid):
                    continue
                try:
                    shift = await self.p.shifts.start(gid, uid, stype)
                except (ServiceError, ValidationError):
                    continue
                auto.add(int(shift["id"]))
            for rid in e.data.get("leave_ids") or []:
                uid = await self._discord_staff(gid, rid)
                if uid is None:
                    continue
                cur = await self.p.shifts.current(gid, uid)
                if cur and int(cur["id"]) in auto:
                    try:
                        await self.p.shifts.end(gid, uid, uid, "Ended automatically: left the ER:LC server")
                    except ServiceError:
                        pass
                    auto.discard(int(cur["id"]))
            await self.db.set_config(gid, "erlc_auto_shift_ids", sorted(auto)[-500:])
        except Exception:
            log.exception("ER:LC auto shift handling failed")

    # ------------------------------------------------------------------ sections (mod calls, kill logs)
    def _new(self, guild_id: int, section: str, items: list[dict], key) -> list[dict]:
        k = (guild_id, section)
        seen = self._seen.setdefault(k, set())
        fresh = [i for i in items if key(i) not in seen]
        for i in items:
            seen.add(key(i))
        if len(seen) > 600:
            self._seen[k] = {key(i) for i in items}
        if k not in self._baseline:
            self._baseline.add(k)
            return []  # first look since start-up: remember, don't announce
        return fresh

    async def on_sections(self, guild_id: int, sections: dict) -> None:
        calls = sections.get("mod_calls")
        if isinstance(calls, list):
            fresh = self._new(guild_id, "mod_calls", calls, lambda c: (c.get("ts"), c.get("caller_id") or c.get("caller")))
            for c in reversed(fresh):  # oldest first
                await self._mod_call(guild_id, c)
        kills = sections.get("kill_logs")
        if isinstance(kills, list):
            fresh = self._new(guild_id, "kill_logs", kills, lambda k: (k.get("ts"), k.get("killer_id"), k.get("killed_id")))
            for k in reversed(fresh[:25]):
                await self.p.log(guild_id, "erlc_kills", f"{k.get('killer') or '?'} killed {k.get('killed') or '?'}",
                                 fields=[("Killer", f"{k.get('killer')} ({k.get('killer_id') or '?'})", True),
                                         ("Killed", f"{k.get('killed')} ({k.get('killed_id') or '?'})", True)])

    async def _mod_call(self, guild_id: int, c: dict) -> None:
        caller = c.get("caller") or "Someone"
        answered = c.get("moderator")
        await self.p.log(guild_id, "erlc_modcalls", f"Moderator call from {caller}",
                         fields=[("Caller", f"{caller} ({c.get('caller_id') or '?'})", True),
                                 ("Answered by", answered or "Not answered yet", True)])
        if answered:
            return
        s = await self.settings(guild_id)
        if not s["modcall_alerts"]:
            return
        await self.p.notifications.create(guild_id, "moderation", f"In-game mod call from {caller}",
                                          body="A player used the in-game moderator call. Nobody has answered it yet.", severity="warning",
                                          link="#/erlc", permission="erlc.view",
                                          dedupe_key=f"modcall:{c.get('caller_id') or caller}:{c.get('ts')}", window_seconds=900)
        if s.get("modcall_channel_id"):
            role = s.get("modcall_role_id")
            await self.p.actions.send(guild_id, int(s["modcall_channel_id"]), content=f"<@&{role}>" if role else None,
                                      embed={"title": "📣 In-game moderator call", "color": 0xF0883E,
                                             "description": f"**{caller}** called for a moderator in the private server.",
                                             "footer": {"text": "Hive Dispatch | ERLC • ER:LC"}, "timestamp": True},
                                      mention_roles=[int(role)] if role else None)
