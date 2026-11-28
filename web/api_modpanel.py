"""Moderator Panel API (v6.0): a separate staff surface under /mp/.

* Every route needs `modpanel.view` and then the permission of the action itself (mod.warn, erlc.ban, ...).
* Staff who have the Moderator Panel but not the dashboard can reach ONLY these routes: `Api.dispatch` refuses every
  other path for them, so typing a dashboard URL or calling a dashboard endpoint by hand gets a 403.
* The handlers reuse the dashboard's service calls (same validation, hierarchy checks, logs and audit trail), so the
  two surfaces can never disagree about what's allowed.
"""
from __future__ import annotations


from community.common import as_int, clean_text, paginate_sql, row_dicts, utcnow

from .api import ApiError, Ctx, _sid, route

MP = "modpanel.view"
MOD_CATEGORIES = ("moderation", "erlc_moderation", "erlc_commands", "erlc_modcalls")

# Moderator Panel sections -> permission(s) (a tuple means "any of these").
MP_NAV = [
    ("Moderator Panel", [("mp", "Overview", MP), ("mp/moderate", "Moderate", ("mod.warn", "erlc.moderate")),
                         ("mp/lookup", "Player & member lookup", ("mod.view", "erlc.view"))]),
    ("Records", [("mp/cases", "Discord cases", "mod.view"), ("mp/records", "In-game records", "erlc.view"),
                 ("mp/active", "Active punishments", ("mod.view", "erlc.view")), ("mp/logs", "Moderation log", "mod.view")]),
    ("Queues", [("mp/reports", "Member reports", "mod.reports_manage"), ("mp/appeals", "Ban appeals", "appeals.review")]),
    ("Server", [("mp/live", "Live server", "erlc.view"), ("mp/staff", "Staff activity", ("mod.view", "erlc.view")),
                ("mp/shift", "My shift", "shift.self")]),
]


def _allowed(perm, perms) -> bool:
    return any(p in perms for p in perm) if isinstance(perm, tuple) else perm in perms


class ModPanelApi:
    """Mixin for `web.api.Api`."""

    @route("GET", "/mp/meta", MP)
    async def mp_meta(self, ctx: Ctx):
        g = self._guild(ctx.guild_id)
        nav = [{"group": grp, "items": [{"path": p, "label": lbl} for p, lbl, perm in items if _allowed(perm, ctx.perms)]} for grp, items in MP_NAV]
        return {"surface": "modpanel", "guild": {"id": str(ctx.guild_id), "name": g.name if g else str(ctx.guild_id),
                                                 "icon": g.icon.url if g is not None and g.icon else None},
                "nav": [n for n in nav if n["items"]], "permissions": sorted(ctx.perms), "channels": [], "roles": [],
                "has_dashboard": "dashboard.view" in ctx.perms, "user": {"id": str(ctx.user_id), "name": ctx.username},
                "presets": await self.bot.db.get_config(ctx.guild_id, "punishment_presets", []) or []}

    @route("GET", "/mp/overview", MP)
    async def mp_overview(self, ctx: Ctx):
        gid = ctx.guild_id
        today = utcnow().strftime("%Y-%m-%dT00:00:00.000000Z")
        mine = int(await self.bot.db.fetchval("SELECT COUNT(*) FROM mod_cases WHERE guild_id = ? AND moderator_id = ? AND created_at >= ?",
                                              (gid, ctx.user_id, today), 0))
        mine += int(await self.bot.db.fetchval("SELECT COUNT(*) FROM erlc_mod_records WHERE guild_id = ? AND moderator_id = ? AND created_at >= ?",
                                               (gid, ctx.user_id, today), 0))
        out = {"my_actions_today": mine, "open_reports": None, "open_appeals": None, "players": None, "staff_in_game": None,
               "my_shift": await self.c.shifts.current(gid, ctx.user_id) if "shift.self" in ctx.perms else None,
               "on_shift": len(await self.c.shifts.active(gid))}
        if "mod.reports_manage" in ctx.perms:
            out["open_reports"] = int(await self.bot.db.fetchval("SELECT COUNT(*) FROM member_reports WHERE guild_id = ? AND status = 'open'",
                                                                 (gid,), 0))
        if "appeals.review" in ctx.perms:
            out["open_appeals"] = await self.c.appeals.open_count(gid)
        if "erlc.view" in ctx.perms and getattr(self, "live", None):
            snap = self.live.snapshot(gid)
            out["players"], out["staff_in_game"] = snap.get("current_players"), len(snap.get("staff_online") or [])
        if any(p in ctx.perms for p in ("mod.view", "erlc.view")):
            out["stats"] = await self.moderation_stats(ctx)
        return out

    # ------------------------------------------------------------------ Discord moderation
    @route("GET", "/mp/cases", "mod.view")
    async def mp_cases(self, ctx: Ctx):
        ctx.need(MP)
        return await self.cases(ctx)

    @route("GET", "/mp/cases/{n}", "mod.view")
    async def mp_case(self, ctx: Ctx):
        ctx.need(MP)
        return await self.case(ctx)

    @route("POST", "/mp/cases", "mod.view")
    async def mp_case_create(self, ctx: Ctx):
        ctx.need(MP)
        return await self.case_create(ctx)

    @route("POST", "/mp/cases/{n}/revoke", "mod.timeout")
    async def mp_case_revoke(self, ctx: Ctx):
        ctx.need(MP)
        return await self.case_revoke(ctx)

    # ------------------------------------------------------------------ in-game moderation
    @route("GET", "/mp/records", "erlc.view")
    async def mp_records(self, ctx: Ctx):
        ctx.need(MP)
        return await self.erlc_records(ctx)

    @route("POST", "/mp/records", "erlc.view")
    async def mp_record_create(self, ctx: Ctx):
        ctx.need(MP)
        return await self.erlc_record_create(ctx)

    @route("POST", "/mp/records/{n}/revoke", "erlc.moderate")
    async def mp_record_revoke(self, ctx: Ctx):
        ctx.need(MP)
        return await self.erlc_record_revoke(ctx)

    @route("GET", "/mp/players", "erlc.view")
    async def mp_players(self, ctx: Ctx):
        ctx.need(MP)
        return await self.erlc_players(ctx)

    @route("GET", "/mp/player/{key}", "erlc.view")
    async def mp_player(self, ctx: Ctx):
        ctx.need(MP)
        return await self.erlc_player(ctx)

    @route("POST", "/mp/player/{key}/notes", "erlc.moderate")
    async def mp_player_note(self, ctx: Ctx):
        ctx.need(MP)
        return await self.erlc_player_note(ctx)

    @route("GET", "/mp/live", "erlc.view")
    async def mp_live(self, ctx: Ctx):
        ctx.need(MP)
        return await self.erlc_live(ctx)

    @route("POST", "/mp/erlc/command", "erlc.command")
    async def mp_command(self, ctx: Ctx):
        ctx.need(MP)
        return await self.erlc_command(ctx)

    # ------------------------------------------------------------------ members (limited view for moderators)
    @route("GET", "/mp/members", "mod.view")
    async def mp_members(self, ctx: Ctx):
        ctx.need(MP)
        q = clean_text(ctx.q("q"), 60)
        if len(q) < 2:
            return {"items": []}
        like = f"%{q}%"
        rows = row_dicts(await self.bot.db.fetchall(
            "SELECT m.user_id, m.username, m.display_name, m.avatar_url, m.left_at, rl.roblox_username FROM members m LEFT JOIN roblox_links rl "
            "ON rl.guild_id = m.guild_id AND rl.discord_id = m.user_id WHERE m.guild_id = ? AND m.is_bot = 0 AND (m.username LIKE ? OR "
            "m.display_name LIKE ? OR CAST(m.user_id AS TEXT) = ? OR rl.roblox_username LIKE ?) ORDER BY m.left_at IS NOT NULL, m.username LIMIT 15",
            (ctx.guild_id, like, like, q, like)))
        for r in rows:
            r["user_id"] = str(r["user_id"])
        return {"items": rows}

    @route("GET", "/mp/members/{uid}", "mod.view")
    async def mp_member(self, ctx: Ctx):
        ctx.need(MP)
        p = await self.c.members.profile(ctx.guild_id, as_int(ctx.params["uid"]), include_notes="members.notes" in ctx.perms, include_cases=True)
        p["member"] = {**p["member"], "user_id": str(p["member"].get("user_id"))}
        for n in p.get("notes") or []:
            n["author_id"] = str(n["author_id"])
        return p

    @route("POST", "/mp/members/{uid}/notes", "members.notes")
    async def mp_member_note(self, ctx: Ctx):
        ctx.need(MP)
        return await self.member_note(ctx)

    # ------------------------------------------------------------------ logs, active punishments, staff activity
    @route("GET", "/mp/logs", "mod.view")
    async def mp_logs(self, ctx: Ctx):
        ctx.need(MP)
        marks = ",".join("?" * len(MOD_CATEGORIES))
        where, params = [f"guild_id = ? AND category IN ({marks})"], [ctx.guild_id, *MOD_CATEGORIES]
        if q := clean_text(ctx.q("q"), 60):
            where.append("(title LIKE ? OR body LIKE ?)")
            params += [f"%{q}%", f"%{q}%"]
        base = " FROM activity_events WHERE " + " AND ".join(where)
        pg = await paginate_sql(self.bot.db, "SELECT *" + base + " ORDER BY id DESC", "SELECT COUNT(*)" + base, params, ctx.qi("page"), 40)
        names = await self._names(ctx.guild_id, [i.get("actor_id") for i in pg.items])
        for i in pg.items:
            i["actor_id"] = _sid(i.get("actor_id"))
            i["actor"] = names.get(i["actor_id"]) if i["actor_id"] else None
        return pg.as_dict()

    @route("GET", "/mp/active", MP)
    async def mp_active(self, ctx: Ctx):
        return await self.moderation_active(ctx)

    @route("GET", "/mp/staff", MP)
    async def mp_staff(self, ctx: Ctx):
        out = await self.moderation_staff(ctx)
        out = out if isinstance(out, dict) else {"items": out}
        out["on_shift"] = row_dicts(await self.c.shifts.active(ctx.guild_id))
        names = await self._names(ctx.guild_id, [s.get("user_id") for s in out["on_shift"]] + [r.get("user_id") for r in out.get("items", [])])
        for s in out["on_shift"]:
            s["user_id"] = str(s["user_id"])
            s["user"] = names.get(s["user_id"])
        for r in out.get("items", []):
            n = names.get(str(r.get("user_id")))
            r.setdefault("name", (n or {}).get("name"))
            r.setdefault("avatar", (n or {}).get("avatar"))
        return out

    # ------------------------------------------------------------------ reports & appeals
    @route("GET", "/mp/reports", "mod.reports_manage")
    async def mp_reports(self, ctx: Ctx):
        ctx.need(MP)
        return await self.reports(ctx)

    @route("POST", "/mp/reports/{n}", "mod.reports_manage")
    async def mp_report_resolve(self, ctx: Ctx):
        ctx.need(MP)
        return await self.report_resolve(ctx)

    @route("GET", "/mp/appeals", "appeals.review")
    async def mp_appeals(self, ctx: Ctx):
        ctx.need(MP)
        status = ctx.q("status", "open")
        return await self.c.appeals.list(ctx.guild_id, status if status != "all" else "", ctx.qi("page"))

    @route("GET", "/mp/appeals/{n}", "appeals.review")
    async def mp_appeal(self, ctx: Ctx):
        ctx.need(MP)
        a = await self.c.appeals.get(ctx.guild_id, as_int(ctx.params["n"]))
        if not a:
            raise ApiError(404, "Appeal not found.")
        cases = await self.c.moderation.list(ctx.guild_id, target_id=int(a["user_id"]), page=1)
        a["history"] = cases.get("items", [])[:10]
        return a

    @route("POST", "/mp/appeals/{n}/decide", "appeals.review")
    async def mp_appeal_decide(self, ctx: Ctx):
        ctx.need(MP)
        decision = str(ctx.b("decision") or "")
        if decision == "approved":
            ctx.need("mod.ban")  # approving unbans, so it needs the unban permission too
        return await self.c.appeals.decide(ctx.guild_id, as_int(ctx.params["n"]), decision, ctx.user_id, str(ctx.b("note") or ""))

    # ------------------------------------------------------------------ shifts
    @route("GET", "/mp/shift", "shift.self")
    async def mp_shift(self, ctx: Ctx):
        ctx.need(MP)
        return await self.shifts(ctx)

    @route("POST", "/mp/shift/start", "shift.self")
    async def mp_shift_start(self, ctx: Ctx):
        ctx.need(MP)
        return await self.shift_start(ctx)

    @route("POST", "/mp/shift/end", "shift.self")
    async def mp_shift_end(self, ctx: Ctx):
        ctx.need(MP)
        return await self.shift_end(ctx)

    @route("GET", "/mp/presets", MP)
    async def mp_presets(self, ctx: Ctx):
        return {"items": await self.bot.db.get_config(ctx.guild_id, "punishment_presets", []) or []}
