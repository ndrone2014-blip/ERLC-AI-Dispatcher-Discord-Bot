"""v6.0 "Public Release" dashboard routes.

Imported by `web/api.py` before the v4/v5 routes (first match wins). Every route declares its permission and is
scoped to the server in the URL; handlers that need a second permission check it explicitly. Secrets (the ER:LC key)
are write-only: no route returns them, or any part of them.
"""
from __future__ import annotations

from typing import Any, Optional

from community.common import as_int, clean_text, row_dicts

from .api import ApiError, Ctx, _opt_int, _sid, route

PRESET_ACTIONS = {"discord": {"warn", "timeout", "kick", "ban", "note"}, "ingame": {"warn", "kick", "ban", "tempban", "note"}}
MAX_PRESETS = 30
STAFF_GROUPS = [("staff", "Staff Member"), ("moderator", "Moderator"), ("supervisor", "Dispatch Supervisor"),
                ("management", "Management"), ("admin", "Administrator")]


class ReleaseApi:
    """Mixin for `web.api.Api` (uses self.bot, self.c, self.core and the v4 helpers)."""

    # ------------------------------------------------------------------ helpers
    def _health(self, gid: int) -> Optional[dict]:
        fn = getattr(self.c.actions, "guild_health", None)
        return fn(gid) if fn else None

    def _owner_flags(self, ctx: Ctx) -> dict:
        return {"actor_id": ctx.user_id, "actor_perms": set(ctx.perms), "actor_is_owner": ctx.is_owner}

    def _role_ok(self, gid: int):
        def ok(rid: int) -> bool:
            try:
                return self._check_role(gid, rid) is not None
            except ApiError:
                return False
        return ok

    async def _key_source(self, gid: int) -> Optional[str]:
        from erlc.authentication import key_source
        s = self.bot.settings
        return await key_source(self.bot.secrets, gid, s.erlc_server_key, getattr(s, "erlc_server_key_guild_id", 0))

    # ================================================================== ER:LC API key (write-only)
    @route("GET", "/settings/erlc-api", "admin.erlc")
    async def erlc_api_config(self, ctx: Ctx):
        from erlc.authentication import GLOBAL_KEY_NAME, SERVER_KEY_NAME
        meta = await self.bot.secrets.meta(ctx.guild_id, SERVER_KEY_NAME)
        conn = await self._sync_state(ctx.guild_id)
        row = await self.bot.db.fetchone("SELECT server_name, current_players, max_players, last_success_at FROM api_sync_state WHERE guild_id = ?",
                                         (ctx.guild_id,))
        source = await self._key_source(ctx.guild_id)
        return {"configured": source is not None, "source": source, "masked": "••••••••••••••••" if source else None,
                "updated_at": meta["updated_at"], "updated_by": meta["updated_by"],
                "global_key": await self.bot.secrets.exists(ctx.guild_id, GLOBAL_KEY_NAME) or bool(self.bot.settings.erlc_global_key),
                "monitoring": await self.bot.db.get_config(ctx.guild_id, "erlc_monitoring_enabled", True),
                "status": conn, "server_name": row["server_name"] if row else None,
                "players": row["current_players"] if row else None, "max_players": row["max_players"] if row else None,
                "last_success_at": row["last_success_at"] if row else None}

    @route("POST", "/settings/erlc-key", "admin.erlc")
    async def erlc_key_save(self, ctx: Ctx):
        """Write-only. Tested against ER:LC before it is saved (encrypted). The response never contains the key."""
        from erlc.authentication import SERVER_KEY_NAME, looks_like_server_key
        key = str(ctx.b("key") or "").strip()
        if not looks_like_server_key(key):
            raise ApiError(400, "That doesn't look like an ER:LC server key. In-game: Private Server Settings → ER:LC API → copy the key.")
        if getattr(self.bot, "sync", None) is None:
            raise ApiError(503, "The ER:LC integration is not running.")
        ok, msg, _ = await self.bot.sync.test_connection(ctx.guild_id, key)
        if not ok:
            raise ApiError(400, f"Key not saved — {msg}")
        await self.bot.secrets.set(ctx.guild_id, SERVER_KEY_NAME, key, ctx.user_id)
        await self.c.audit.record(ctx.guild_id, ctx.user_id, "erlc.key_set", None, {"key": "***"})
        await self.c.log(ctx.guild_id, "security", "ER:LC API key replaced", fields=[("By", f"<@{ctx.user_id}>", True)], actor_id=ctx.user_id)
        self.bot.sync.start_guild(ctx.guild_id)
        await self.bot.sync.reset_client(ctx.guild_id)
        return {"ok": True, "message": msg, "masked": "••••••••••••••••"}

    @route("POST", "/settings/erlc-key/test", "admin.erlc")
    async def erlc_key_test(self, ctx: Ctx):
        if getattr(self.bot, "sync", None) is None:
            raise ApiError(503, "The ER:LC integration is not running.")
        ok, msg, _ = await self.bot.sync.test_connection(ctx.guild_id)
        await self.c.audit.record(ctx.guild_id, ctx.user_id, "erlc.key_test", None, {"ok": ok})
        return {"ok": ok, "message": msg}

    @route("DELETE", "/settings/erlc-key", "admin.erlc")
    async def erlc_key_remove(self, ctx: Ctx):
        from erlc.authentication import SERVER_KEY_NAME
        await self.bot.secrets.delete(ctx.guild_id, SERVER_KEY_NAME)
        await self.c.audit.record(ctx.guild_id, ctx.user_id, "erlc.key_removed")
        await self.c.log(ctx.guild_id, "security", "ER:LC API key removed", fields=[("By", f"<@{ctx.user_id}>", True)], actor_id=ctx.user_id)
        if getattr(self.bot, "sync", None):
            await self.bot.sync.reset_client(ctx.guild_id)
        return {"ok": True}

    # ================================================================== access control
    @route("GET", "/access", "admin.permissions")
    async def access_overview(self, ctx: Ctx):
        from security.access import TEMPLATES
        from security.permissions import JOIN_CODE_FORBIDDEN, OWNER_ONLY, PERMISSION_DESCRIPTIONS, PERMISSION_SECTIONS
        a = self.c.access
        info = self.c.actions.guild_info(ctx.guild_id) or {}
        members = await a.members(ctx.guild_id)
        names = await self._names(ctx.guild_id, [m["user_id"] for m in members] + [m["added_by"] for m in members if m["added_by"]])
        for m in members:
            m["user"] = names.get(m["user_id"])
        co = sorted(str(x) for x in await self.bot.permissions.co_owners(ctx.guild_id))
        return {"guild_owner_id": info.get("owner_id"), "co_owners": co, "co_owner_names": await self._names(ctx.guild_id, co),
                "is_owner": ctx.is_owner, "is_guild_owner": ctx.is_guild_owner, "my_permissions": sorted(ctx.perms),
                "groups": await a.groups(ctx.guild_id), "members": members, "codes": await a.codes(ctx.guild_id),
                "templates": [{"name": k, **v} for k, v in TEMPLATES.items()],
                "sections": [{"name": n, "permissions": [{"key": k, "description": PERMISSION_DESCRIPTIONS.get(k, k), "owner_only": k in OWNER_ONLY,
                                                          "join_code_forbidden": k in JOIN_CODE_FORBIDDEN} for k in keys]}
                             for n, keys in PERMISSION_SECTIONS]}

    @route("POST", "/access/groups", "admin.permissions")
    async def access_group_create(self, ctx: Ctx):
        return await self.c.access.save_group(ctx.guild_id, ctx.body, valid_role=self._role_ok(ctx.guild_id), **self._owner_flags(ctx))

    @route("POST", "/access/groups/template", "admin.permissions")
    async def access_group_template(self, ctx: Ctx):
        return await self.c.access.create_from_template(ctx.guild_id, str(ctx.b("template") or ""), **self._owner_flags(ctx))

    @route("PUT", "/access/groups/{gid}", "admin.permissions")
    async def access_group_update(self, ctx: Ctx):
        return await self.c.access.save_group(ctx.guild_id, ctx.body, group_id=as_int(ctx.params["gid"]),
                                              valid_role=self._role_ok(ctx.guild_id), **self._owner_flags(ctx))

    @route("DELETE", "/access/groups/{gid}", "admin.permissions")
    async def access_group_delete(self, ctx: Ctx):
        await self.c.access.delete_group(ctx.guild_id, as_int(ctx.params["gid"]), **self._owner_flags(ctx))
        return {"ok": True}

    @route("POST", "/access/members", "admin.permissions")
    async def access_member_add(self, ctx: Ctx):
        uid = as_int(ctx.b("user_id"), "Member")
        await self.c.access.add_member(ctx.guild_id, uid, as_int(ctx.b("group_id"), "Group"), **self._owner_flags(ctx))
        return {"ok": True}

    @route("DELETE", "/access/members/{uid}", "admin.permissions")
    async def access_member_remove(self, ctx: Ctx):
        n = await self.c.access.remove_member(ctx.guild_id, as_int(ctx.params["uid"]), _opt_int(ctx.q("group_id")), actor_id=ctx.user_id)
        if not n:
            raise ApiError(404, "That person has no directly given access.")
        return {"ok": True, "removed": n}

    @route("PUT", "/access/owners", "admin.permissions")
    async def access_owners(self, ctx: Ctx):
        ids = await self.c.access.set_co_owners(ctx.guild_id, ctx.b("user_ids") or [], actor_id=ctx.user_id,
                                                actor_is_guild_owner=ctx.is_guild_owner)
        return {"co_owners": ids}

    @route("POST", "/access/codes", "admin.permissions")
    async def access_code_create(self, ctx: Ctx):
        exp = ctx.b("expires_hours", 168)
        uses = ctx.b("max_uses", 1)
        return await self.c.access.create_code(ctx.guild_id, as_int(ctx.b("group_id"), "Group"), label=str(ctx.b("label") or ""),
                                               expires_hours=None if exp in (None, "", 0, "0", "never") else int(exp),
                                               max_uses=None if uses in (None, "", 0, "0", "unlimited") else int(uses), **self._owner_flags(ctx))

    @route("POST", "/access/codes/{cid}/revoke", "admin.permissions")
    async def access_code_revoke(self, ctx: Ctx):
        await self.c.access.revoke_code(ctx.guild_id, as_int(ctx.params["cid"]), actor_id=ctx.user_id)
        return {"ok": True}

    @route("GET", "/access/activity", "admin.permissions")
    async def access_activity(self, ctx: Ctx):
        rows = row_dicts(await self.bot.db.fetchall(
            "SELECT * FROM audit_log WHERE guild_id = ? AND (action LIKE 'access.%' OR action LIKE 'permissions.%' OR action LIKE 'erlc.key%') "
            "ORDER BY id DESC LIMIT 100", (ctx.guild_id,)))
        names = await self._names(ctx.guild_id, [r.get("actor_id") for r in rows])
        for r in rows:
            r["actor_id"] = _sid(r.get("actor_id"))
            r["actor"] = names.get(r["actor_id"]) if r["actor_id"] else None
        return {"items": rows}

    # ================================================================== Discord management
    @route("GET", "/discord", "discord.manage")
    async def discord_overview(self, ctx: Ctx):
        from community.doctor import BOT_PERMISSIONS
        h = self._health(ctx.guild_id)
        w = await self.c.members.welcome_settings(ctx.guild_id)
        roles = {r["id"]: r for r in (h or {}).get("roles", [])}
        auto = [{"id": str(r), "name": (roles.get(str(r)) or {}).get("name"), "exists": h is None or str(r) in roles,
                 "assignable": bool((roles.get(str(r)) or {}).get("assignable"))} for r in w.get("auto_role_ids") or []]
        role_map = await self.bot.permissions.role_map(ctx.guild_id)
        notes = await self.c.notifications.settings(ctx.guild_id)
        logs = await self.bot.logbook.settings(ctx.guild_id)
        from core.log_categories import LOG_BUCKETS
        from security.permissions import DEFAULT_PERMISSIONS, GROUP_LABEL
        cmd_perms = [("/warn · /timeout · /kick · /ban", "mod.warn / mod.timeout / mod.kick / mod.ban"), ("/ingame …", "erlc.moderate / erlc.ban"),
                     ("/staff …", "staff.manage"), ("/shift start|end", "shift.self"), ("/application …", "application.review"),
                     ("/logs …", "admin.config"), ("/permissions …", "admin.permissions"), ("/voice …", "voice.control"),
                     ("/hive-updates …", "Bot developers only")]
        ov = await self.bot.permissions.overrides(ctx.guild_id)

        def groups_with(perm: str) -> list[str]:
            first = perm.split(" ")[0]
            if first not in DEFAULT_PERMISSIONS:
                return []
            allowed = set(ov[first]) if first in ov else set(DEFAULT_PERMISSIONS[first])
            return [GROUP_LABEL[g] for g in GROUP_LABEL if g in allowed | {"owner"}]

        return {
            "bot": None if h is None else {
                "top_role": h.get("top_role"), "top_role_position": h.get("top_role_position"),
                "permissions": [{"key": k, "label": label, "why": why, "ok": bool(h["permissions"].get(k) or h["permissions"].get("administrator"))}
                                for k, label, why in BOT_PERMISSIONS]},
            "welcome": {**{k: (_sid(v) if k.endswith("_id") else v) for k, v in w.items() if k != "auto_role_ids"}},
            "auto_roles": {"enabled": bool(w.get("auto_role_enabled", True)), "roles": auto},
            "staff_roles": [{"key": g, "label": label, "roles": [str(r) for r in role_map.get(g, [])]} for g, label in STAFF_GROUPS],
            "moderation_notifications": {"enabled": "moderation" not in (notes.get("disabled") or []),
                                         "channel_id": _sid((notes.get("channels") or {}).get("moderation"))},
            "logging": {"main_channel_id": _sid(await self.bot.db.get_config(ctx.guild_id, "log_channel_id")),
                        "buckets": [{"key": k, "name": n, "channel_id": _sid((logs.get("channels") or {}).get(cats[0]))} for k, n, _, cats in LOG_BUCKETS]},
            "verification": await self.c.verification.settings(ctx.guild_id) if hasattr(self.c.verification, "settings") else None,
            "command_permissions": [{"command": c, "permission": p, "groups": groups_with(p)} for c, p in cmd_perms],
            "can_edit_staff_roles": "admin.permissions" in ctx.perms,
        }

    @route("PUT", "/discord/autoroles", "discord.manage")
    async def discord_autoroles(self, ctx: Ctx):
        from community.members import WELCOME_DEFAULTS
        changes: dict[str, Any] = {}
        if "enabled" in ctx.body:
            changes["auto_role_enabled"] = bool(ctx.b("enabled"))
        if "role_ids" in ctx.body:
            ids = [self._check_role(ctx.guild_id, r) for r in (ctx.b("role_ids") or [])][:5]
            h = self._health(ctx.guild_id)
            if h is not None:
                roles = {r["id"]: r for r in h["roles"]}
                for rid in ids:
                    r = roles.get(str(rid))
                    if r and r.get("managed"):
                        raise ApiError(400, f"@{r['name']} is managed by an integration; bots can't give it.")
                    if r and not r.get("assignable"):
                        raise ApiError(400, f"@{r['name']} is above the bot's highest role. Move the Hive Dispatch role higher first.")
                if ids and not (h["permissions"].get("manage_roles") or h["permissions"].get("administrator")):
                    raise ApiError(400, "Give the bot the Manage Roles permission first, otherwise it can't assign roles.")
            changes["auto_role_ids"] = [i for i in ids if i]
        await self.c.update_settings(ctx.guild_id, "welcome_settings", WELCOME_DEFAULTS, changes, ctx.user_id)
        return await self.discord_overview(ctx)

    @route("PUT", "/discord/welcome", "discord.manage")
    async def discord_welcome(self, ctx: Ctx):
        from community.members import WELCOME_DEFAULTS
        b, changes = ctx.body, {}
        for k in ("enabled", "dm", "leave_enabled"):
            if k in b:
                changes[k] = bool(b[k])
        for k in ("channel_id", "leave_channel_id", "rules_channel_id"):
            if k in b:
                changes[k] = self._check_channel(ctx.guild_id, b[k])
        for k in ("message", "leave_message"):
            if k in b:
                changes[k] = clean_text(b[k], 1500)
        if changes.get("enabled") and not (changes.get("channel_id") or (await self.c.members.welcome_settings(ctx.guild_id)).get("channel_id")) \
                and not changes.get("dm", False):
            raise ApiError(400, "Choose a welcome channel (or turn on the welcome DM).")
        await self.c.update_settings(ctx.guild_id, "welcome_settings", WELCOME_DEFAULTS, changes, ctx.user_id)
        return await self.discord_overview(ctx)

    @route("PUT", "/discord/moderation-notifications", "discord.manage")
    async def discord_mod_notifications(self, ctx: Ctx):
        from community.notifications import DEFAULTS
        s = await self.c.notifications.settings(ctx.guild_id)
        disabled = [k for k in (s.get("disabled") or []) if k != "moderation"]
        if "enabled" in ctx.body and not ctx.b("enabled"):
            disabled.append("moderation")
        chans = dict(s.get("channels") or {})
        if "channel_id" in ctx.body:
            cid = self._check_channel(ctx.guild_id, ctx.b("channel_id"))
            if cid:
                chans["moderation"] = cid
            else:
                chans.pop("moderation", None)
        await self.c.update_settings(ctx.guild_id, "notification_settings", DEFAULTS, {"disabled": disabled, "channels": chans}, ctx.user_id)
        return await self.discord_overview(ctx)

    # ================================================================== one-click logging channels
    @route("GET", "/logs/setup", "admin.config")
    async def logs_setup_info(self, ctx: Ctx):
        from core.log_categories import LOG_BUCKETS, LOG_CATEGORIES
        s = await self.bot.logbook.settings(ctx.guild_id)
        h = self._health(ctx.guild_id)
        names = {c["name"]: c["id"] for c in (h or {}).get("text_channels", [])}
        return {"buckets": [{"key": k, "name": n, "topic": t, "exists": n in names, "channel_id": names.get(n),
                             "categories": [{"key": c, "label": LOG_CATEGORIES[c][0], "enabled": bool(s["categories"].get(c, True)),
                                             "channel_id": _sid(s["channels"].get(c))} for c in cats]} for k, n, t, cats in LOG_BUCKETS],
                "can_manage_channels": bool(h and (h["permissions"].get("manage_channels") or h["permissions"].get("administrator"))),
                "max_channels": len(LOG_BUCKETS)}

    @route("POST", "/logs/setup", "admin.config")
    async def logs_setup(self, ctx: Ctx):
        """Create (or reuse) at most five private logging channels and route every category to the right one."""
        from core.log_categories import LOG_BUCKETS
        wanted = set(ctx.b("buckets") or [k for k, *_ in LOG_BUCKETS])
        specs = [{"key": k, "name": n, "topic": t} for k, n, t, _ in LOG_BUCKETS if k in wanted][:5]
        if not specs:
            raise ApiError(400, "Pick at least one logging channel to set up.")
        role_map = await self.bot.permissions.role_map(ctx.guild_id)
        viewers = sorted({int(r) for g in ("admin", "management", "moderator", "supervisor") for r in role_map.get(g, [])})
        created, err = await self.c.actions.create_log_channels(ctx.guild_id, specs, viewers)
        by_key = {c["key"]: int(c["id"]) for c in created}
        lb = self.bot.logbook
        for k, _, _, cats in LOG_BUCKETS:
            if k in by_key:
                for cat in cats:
                    await lb.set_category_channel(ctx.guild_id, cat, by_key[k])
        if "general" in by_key:
            await self.bot.db.set_config(ctx.guild_id, "log_channel_id", by_key["general"])
        await self.c.audit.record(ctx.guild_id, ctx.user_id, "logs.setup", None, {"channels": [c["name"] for c in created], "error": err})
        if created:
            await self.c.log(ctx.guild_id, "admin", "Logging channels set up",
                             fields=[("Channels", "\n".join(f"<#{c['id']}>{' (new)' if c['created'] else ' (existing)'}" for c in created), False)],
                             actor_id=ctx.user_id)
        if err and not created:
            raise ApiError(400, err)
        return {"ok": not err, "channels": created, "error": err, "created": sum(1 for c in created if c["created"]),
                "reused": sum(1 for c in created if not c["created"])}

    # ================================================================== voice management
    def _voice_state(self, gid: int, s: dict) -> dict:
        v = self.bot.voice
        vc = v.voice_client(gid)
        stt = getattr(self.bot, "stt", None)
        from voice.listener import VOICE_RECV_AVAILABLE
        h = self._health(gid)
        return {"available": True, "connected": vc is not None, "status": v.status(gid),
                "channel": {"id": str(vc.channel.id), "name": vc.channel.name} if vc else None,
                "configured_channel_id": _sid(s.get("channel_id")), "self_mute": bool(s.get("self_mute")), "self_deaf": bool(s.get("self_deaf")),
                "speech_muted": bool(s.get("muted")), "listening": bool(s.get("listening")),
                "listening_supported": VOICE_RECV_AVAILABLE and bool(stt and stt.available()),
                "listening_problem": None if VOICE_RECV_AVAILABLE else "The voice receive library (discord-ext-voice-recv) isn't installed on the bot.",
                "require_wake_word": bool(s.get("require_wake_word")), "autojoin": bool(s.get("autojoin")),
                "last_error": v.gs(gid).last_error, "channels": (h or {}).get("voice_channels", [])}

    @route("GET", "/voice", "voice.control")
    async def voice_state(self, ctx: Ctx):
        if getattr(self.bot, "voice", None) is None:
            return {"available": False}
        return self._voice_state(ctx.guild_id, await self.bot.voice.settings(ctx.guild_id))

    @route("POST", "/voice/join", "voice.control")
    async def voice_join(self, ctx: Ctx):
        cid = as_int(ctx.b("channel_id"), "Voice channel")
        h = self._health(ctx.guild_id)
        ch = next((c for c in (h or {}).get("voice_channels", []) if c["id"] == str(cid)), None)
        if h is not None and ch is None:
            raise ApiError(400, "That voice channel is not in this server.")
        if ch is not None and not ch["can_join"]:
            raise ApiError(400, f"The bot doesn't have permission to connect to {ch['name']}.")
        try:
            vc = await self.bot.voice.join(ctx.guild_id, cid)
        except Exception as e:
            raise ApiError(400, f"Couldn't join voice: {e}") from e
        await self.c.audit.record(ctx.guild_id, ctx.user_id, "voice.join", vc.channel.name)
        out = self._voice_state(ctx.guild_id, await self.bot.voice.settings(ctx.guild_id))
        if ch is not None and not ch["can_speak"]:
            out["warning"] = "Joined, but the bot can't speak in this channel (missing Speak permission)."
        return out

    @route("POST", "/voice/leave", "voice.control")
    async def voice_leave(self, ctx: Ctx):
        await self.bot.voice.leave(ctx.guild_id)
        await self.c.audit.record(ctx.guild_id, ctx.user_id, "voice.leave")
        return self._voice_state(ctx.guild_id, await self.bot.voice.settings(ctx.guild_id))

    @route("POST", "/voice/state", "voice.control")
    async def voice_self_state(self, ctx: Ctx):
        mute = ctx.b("mute") if "mute" in ctx.body else None
        deaf = ctx.b("deaf") if "deaf" in ctx.body else None
        try:
            s = await self.bot.voice.set_self_state(ctx.guild_id, mute=None if mute is None else bool(mute), deaf=None if deaf is None else bool(deaf))
        except Exception as e:
            raise ApiError(400, f"Discord didn't accept the voice change: {e}") from e
        await self.c.audit.record(ctx.guild_id, ctx.user_id, "voice.state", None, {"mute": mute, "deaf": deaf})
        return self._voice_state(ctx.guild_id, s)

    @route("POST", "/voice/listen", "voice.control")
    async def voice_listen(self, ctx: Ctx):
        v = self.bot.voice
        s = await v.settings(ctx.guild_id)
        if ctx.b("on"):
            if s.get("self_deaf"):
                raise ApiError(400, "The bot is deafened, so Discord sends it no audio. Undeafen it first.")
            stt = getattr(self.bot, "stt", None)
            if stt is not None and not stt.available():
                raise ApiError(400, f"Speech recognition is unavailable on the bot: {stt.last_error}")
            ok, msg = await v.enable_listening(ctx.guild_id)
            await self.c.audit.record(ctx.guild_id, ctx.user_id, "voice.listen_on", None, {"ok": ok})
            out = self._voice_state(ctx.guild_id, await v.settings(ctx.guild_id))
            out["message"] = msg
            return out
        await v.disable_listening(ctx.guild_id)
        await self.c.audit.record(ctx.guild_id, ctx.user_id, "voice.listen_off")
        return self._voice_state(ctx.guild_id, await v.settings(ctx.guild_id))

    # ================================================================== setup health check
    @route("GET", "/health-check", "dashboard.view")
    async def health_check(self, ctx: Ctx):
        from community.doctor import run_checks
        conn = await self._sync_state(ctx.guild_id)
        return await run_checks(self.c, ctx.guild_id, health=self._health(ctx.guild_id), settings=self.bot.settings, sync=conn,
                                key_source=await self._key_source(ctx.guild_id))

    # ================================================================== what's new / update messages
    @route("GET", "/updates", "dashboard.view")
    async def updates(self, ctx: Ctx):
        from core.releases import RELEASES
        from core.version import VERSION
        return {"version": VERSION, "releases": RELEASES, "update_dms": await self.bot.db.get_config(ctx.guild_id, "update_dms", True) is not False,
                "can_change": "security.manage" in ctx.perms or ctx.is_owner}

    @route("PUT", "/updates/settings", "dashboard.view")
    async def updates_settings(self, ctx: Ctx):
        if not ctx.is_owner:
            raise ApiError(403, "Only a dashboard owner can change update messages (they go to the server owner).")
        await self.bot.db.set_config(ctx.guild_id, "update_dms", bool(ctx.b("update_dms")))
        await self.c.audit.record(ctx.guild_id, ctx.user_id, "settings.update_dms", None, {"enabled": bool(ctx.b("update_dms"))})
        return await self.updates(ctx)

    # ================================================================== punishment presets
    @route("GET", "/moderation/presets", "mod.view")
    async def presets(self, ctx: Ctx):
        return {"items": await self.bot.db.get_config(ctx.guild_id, "punishment_presets", []) or []}

    @route("PUT", "/moderation/presets", "mod.manage")
    async def presets_save(self, ctx: Ctx):
        from community.common import parse_duration
        items = ctx.b("items") or []
        if not isinstance(items, list) or len(items) > MAX_PRESETS:
            raise ApiError(400, f"Up to {MAX_PRESETS} presets.")
        out = []
        for i, it in enumerate(items, 1):
            scope = it.get("scope") if it.get("scope") in PRESET_ACTIONS else "discord"
            action = str(it.get("action") or "")
            if action not in PRESET_ACTIONS[scope]:
                raise ApiError(400, f"Preset {i}: choose a valid action.")
            name = clean_text(it.get("name"), 40)
            reason = clean_text(it.get("reason"), 300)
            if not name or not reason:
                raise ApiError(400, f"Preset {i} needs a name and a reason.")
            duration = clean_text(it.get("duration"), 20) or None
            if action in {"timeout", "tempban"}:
                if not duration:
                    raise ApiError(400, f"Preset {i}: {action} needs a duration, e.g. 1h.")
                parse_duration(duration)
            out.append({"id": f"p{i}", "name": name, "scope": scope, "action": action, "reason": reason, "duration": duration})
        await self.bot.db.set_config(ctx.guild_id, "punishment_presets", out)
        await self.c.audit.record(ctx.guild_id, ctx.user_id, "moderation.presets", None, {"count": len(out)})
        return {"items": out}

    # ================================================================== ban appeal settings
    @route("GET", "/appeals/settings", "mod.manage")
    async def appeal_settings(self, ctx: Ctx):
        s = await self.c.appeals.settings(ctx.guild_id)
        url = self.bot.settings.dashboard_public_url
        return {**s, "link": self.c.appeals.link(ctx.guild_id, url), "public_url_ready": url.startswith("https://")}

    @route("PUT", "/appeals/settings", "mod.manage")
    async def appeal_settings_save(self, ctx: Ctx):
        await self.c.appeals.update_settings(ctx.guild_id, ctx.body, ctx.user_id)
        return await self.appeal_settings(ctx)

    # ================================================================== ER:LC automations
    @route("GET", "/erlc/automation", "admin.config")
    async def erlc_automation(self, ctx: Ctx):
        s = await self.c.erlc_events.settings(ctx.guild_id)
        return {**s, "modcall_channel_id": _sid(s.get("modcall_channel_id")), "modcall_role_id": _sid(s.get("modcall_role_id")),
                "shift_types": (await self.c.shifts.settings(ctx.guild_id))["types"]}

    @route("PUT", "/erlc/automation", "admin.config")
    async def erlc_automation_save(self, ctx: Ctx):
        await self.c.erlc_events.update_settings(ctx.guild_id, ctx.body, ctx.user_id,
                                                 valid_channel=lambda v: self._check_channel(ctx.guild_id, v),
                                                 valid_role=lambda v: self._check_role(ctx.guild_id, v))
        return await self.erlc_automation(ctx)

    # ================================================================== weekly report
    @route("GET", "/reports/weekly", "admin.config")
    async def weekly(self, ctx: Ctx):
        s = await self.c.weekly.settings(ctx.guild_id)
        return {**s, "channel_id": _sid(s.get("channel_id")), "preview": await self.c.weekly.build(ctx.guild_id)}

    @route("PUT", "/reports/weekly", "admin.config")
    async def weekly_save(self, ctx: Ctx):
        await self.c.weekly.update_settings(ctx.guild_id, ctx.body, ctx.user_id, valid_channel=lambda v: self._check_channel(ctx.guild_id, v))
        return await self.weekly(ctx)

    @route("POST", "/reports/weekly/send", "admin.config")
    async def weekly_send(self, ctx: Ctx):
        err = await self.c.weekly.send_now(ctx.guild_id)
        if err:
            raise ApiError(400, err)
        return {"ok": True}
