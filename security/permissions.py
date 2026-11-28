"""Configurable, role-based permission system.

Permission groups are mapped to Discord roles by administrators (Administration
panel -> Permissions). Each permission lists the groups allowed to use it; those
lists can be overridden per guild.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional

from database.connection import Database

GROUPS = ["owner", "admin", "management", "supervisor", "moderator", "dispatcher", "department_leader", "staff",
          "officer", "fire_ems", "citizen"]
GROUP_LABEL = {
    "owner": "Server Owner",
    "admin": "Administrator",
    "management": "Management",
    "supervisor": "Dispatch Supervisor",
    "moderator": "Moderator",
    "dispatcher": "Dispatcher",
    "department_leader": "Department Leader",
    "staff": "Staff Member",
    "officer": "Officer",
    "fire_ems": "Fire/EMS Personnel",
    "citizen": "Regular Member",
}

ADMINS = {"owner", "admin"}
MANAGEMENT = ADMINS | {"management"}
SUPERVISORS = MANAGEMENT | {"supervisor"}
STAFF = SUPERVISORS | {"dispatcher"}
RESPONDERS = STAFF | {"officer", "fire_ems"}
MODERATORS = MANAGEMENT | {"moderator"}
# Everyone on the community's staff team (any group that may open the web dashboard).
TEAM = STAFF | {"moderator", "department_leader", "staff"}
EVERYONE = set(GROUPS)

DEFAULT_PERMISSIONS: dict[str, set[str]] = {
    # citizen services
    "call.submit": EVERYONE,
    "report.submit": EVERYONE,
    "report.view_own": EVERYONE,
    # responders
    "unit.self_status": RESPONDERS,
    "unit.register": RESPONDERS,
    "incident.view": RESPONDERS,
    "incident.attach_self": RESPONDERS,
    "incident.note": RESPONDERS,
    "incident.backup": RESPONDERS,
    "incident.manual_create": RESPONDERS,
    "bolo.view": RESPONDERS | TEAM,
    "voice.command": RESPONDERS,
    # dispatchers
    "incident.attach_other": STAFF,
    "incident.update": STAFF,
    "incident.close": STAFF,
    "unit.manage_other": STAFF,
    "bolo.manage": STAFF | {"officer"},
    "report.view_all": STAFF,
    "report.manage": STAFF,
    "voice.control": STAFF,
    "announcement.skip_routine": SUPERVISORS,
    # supervisors
    "incident.priority_approve": SUPERVISORS,
    "incident.review_unverified": SUPERVISORS,
    "report.supervisor": SUPERVISORS,
    "stats.view": RESPONDERS,
    # administrators
    "admin.config": ADMINS,
    "admin.erlc": ADMINS,
    "admin.ai": ADMINS,
    "admin.permissions": {"owner", "admin"},
    "admin.backup": ADMINS,
    "admin.test": ADMINS | {"supervisor"},
    # ---- v4.0 Command Center ----------------------------------------------------------
    "dashboard.view": TEAM | RESPONDERS,
    "analytics.view": TEAM,
    "logs.view": SUPERVISORS | {"moderator"},
    "logs.export": MANAGEMENT,
    "members.view": TEAM,
    "members.notes": MODERATORS | {"supervisor", "department_leader"},
    "verification.self": EVERYONE,
    "verification.manage": MODERATORS,
    "staff.view": TEAM,
    "staff.manage": MANAGEMENT,
    "staff.notes": MANAGEMENT | {"department_leader"},
    "staff.leave_review": MANAGEMENT | {"department_leader"},
    "shift.self": TEAM | RESPONDERS,
    "shift.manage": SUPERVISORS | {"department_leader"},
    "session.view": EVERYONE,
    "session.manage": SUPERVISORS | {"department_leader", "moderator"},
    "application.submit": EVERYONE,
    "application.review": MANAGEMENT | {"department_leader"},
    "application.manage": MANAGEMENT,
    "mod.view": MODERATORS | {"supervisor"},
    "mod.warn": MODERATORS | {"supervisor"},
    "mod.timeout": MODERATORS,
    "mod.kick": MODERATORS,
    "mod.ban": MANAGEMENT | {"moderator"},
    "mod.report": EVERYONE,
    "mod.reports_manage": MODERATORS,
    "automation.manage": ADMINS,
    "embeds.manage": MANAGEMENT,
    "announcement.send": MANAGEMENT,
    "notifications.view": TEAM,
    "assistant.use": EVERYONE,
    "dispatch.dashboard": STAFF,
    # v5.0 Platform Overhaul: in-game (ER:LC) management
    "erlc.view": TEAM,
    "erlc.moderate": MODERATORS | {"supervisor"},
    "erlc.ban": MANAGEMENT | {"moderator"},
    "erlc.command": ADMINS,
    # v6.0 Public Release
    "modpanel.view": MODERATORS | {"supervisor"},
    "discord.manage": ADMINS,
    "mod.manage": MANAGEMENT,
    "appeals.review": MODERATORS,
    "security.manage": {"owner"},
}

# Only dashboard owners (the Discord server owner and the co-owners they name) ever hold these. They can't be granted
# through a group, a role or a join code.
OWNER_ONLY = {"security.manage"}
# Never handed out through a join code, even if the code's group is later edited to include them: anyone who can
# change permissions or replace the ER:LC key must get that through a Discord role the owner controls.
JOIN_CODE_FORBIDDEN = OWNER_ONLY | {"admin.permissions", "admin.erlc"}

# How the permissions are grouped on the dashboard's Access page (every key appears exactly once).
PERMISSION_SECTIONS: list[tuple[str, list[str]]] = [
    ("Dashboard", ["dashboard.view", "admin.config", "analytics.view", "notifications.view", "logs.view", "logs.export"]),
    ("Access & security", ["admin.permissions", "security.manage", "admin.backup", "admin.test"]),
    ("Integrations", ["admin.erlc", "discord.manage", "admin.ai", "automation.manage", "embeds.manage"]),
    ("Moderator Panel & moderation", ["modpanel.view", "mod.view", "mod.warn", "mod.timeout", "mod.kick", "mod.ban", "mod.manage",
                                       "mod.reports_manage", "mod.report", "appeals.review"]),
    ("ER:LC", ["erlc.view", "erlc.moderate", "erlc.ban", "erlc.command"]),
    ("Staff", ["staff.view", "staff.manage", "staff.notes", "staff.leave_review", "shift.self", "shift.manage"]),
    ("Community", ["members.view", "members.notes", "verification.self", "verification.manage", "application.submit",
                   "application.review", "application.manage", "session.view", "session.manage", "announcement.send", "assistant.use"]),
    ("Dispatch", ["dispatch.dashboard", "incident.view", "incident.attach_self", "incident.note", "incident.backup", "incident.manual_create",
                  "incident.attach_other", "incident.update", "incident.close", "incident.priority_approve", "incident.review_unverified",
                  "unit.self_status", "unit.register", "unit.manage_other", "bolo.view", "bolo.manage", "report.submit", "report.view_own",
                  "report.view_all", "report.manage", "report.supervisor", "announcement.skip_routine", "call.submit", "stats.view"]),
    ("Voice", ["voice.command", "voice.control"]),
]

PERMISSION_DESCRIPTIONS = {
    "call.submit": "Submit 911 calls in Discord",
    "report.submit": "File police reports",
    "unit.self_status": "Change own unit status",
    "incident.attach_self": "Attach self to incidents",
    "incident.attach_other": "Attach/detach other units",
    "incident.update": "Update incident details",
    "incident.close": "Close incidents",
    "incident.priority_approve": "Approve/override priorities",
    "report.view_all": "View private police reports",
    "report.manage": "Manage police reports",
    "bolo.manage": "Create/update/clear BOLOs",
    "voice.control": "Control the dispatcher voice",
    "admin.config": "Configure the system",
    "admin.erlc": "Configure the ER:LC API",
    "admin.ai": "Configure AI providers",
    "dashboard.view": "Open the web dashboard",
    "analytics.view": "View analytics",
    "logs.view": "View logs",
    "logs.export": "Export logs and reports",
    "members.view": "View the member directory",
    "members.notes": "Add member notes",
    "verification.manage": "Manage Roblox verification",
    "staff.view": "View the staff directory",
    "staff.manage": "Hire, promote, demote and remove staff",
    "staff.notes": "Read/write confidential staff notes",
    "staff.leave_review": "Approve leave requests",
    "shift.self": "Start and end own shifts",
    "shift.manage": "Manage other members' shifts",
    "session.manage": "Create and run sessions",
    "application.review": "Review applications",
    "application.manage": "Build application forms",
    "mod.view": "View moderation history",
    "mod.warn": "Warn members",
    "mod.timeout": "Time out members",
    "mod.kick": "Kick members",
    "mod.ban": "Ban and unban members",
    "mod.reports_manage": "Handle member reports",
    "automation.manage": "Manage automations and schedules",
    "embeds.manage": "Manage embed templates and welcome messages",
    "announcement.send": "Send announcements",
    "notifications.view": "See dashboard notifications",
    "dispatch.dashboard": "Use the web Dispatch Center",
    "bolo.view": "See BOLOs and BOLO alerts",
    "erlc.view": "See the live ER:LC server, players and in-game records",
    "erlc.moderate": "Warn, kick and add notes to in-game players",
    "erlc.ban": "Ban and unban in-game players",
    "erlc.command": "Use the ER:LC server console (run in-game commands)",
    # v6.0
    "modpanel.view": "Open the Moderator Panel",
    "discord.manage": "Manage Discord settings (auto roles, welcome, channels)",
    "mod.manage": "Manage moderation settings and punishment presets",
    "appeals.review": "Review ban appeals",
    "security.manage": "Owner security settings (co-owners, update messages)",
}
# v6.0: clearer wording for existing permissions on the Access page.
PERMISSION_DESCRIPTIONS.update({
    "admin.permissions": "Manage dashboard access, permission groups and join codes",
    "admin.erlc": "Manage the ER:LC API key (replace and test; nobody can view it)",
    "admin.config": "Edit dashboard and bot settings",
    "staff.manage": "Manage staff (hire, promote, remove)",
    "announcement.send": "Manage and send announcements",
    "mod.view": "View moderation logs and history",
})


@dataclass
class Actor:
    """Platform-independent description of who is acting."""

    user_id: int
    role_ids: set[int]
    is_owner: bool = False
    is_discord_admin: bool = False

    @classmethod
    def from_member(cls, member) -> "Actor":
        guild = getattr(member, "guild", None)
        roles = {r.id for r in getattr(member, "roles", [])}
        perms = getattr(member, "guild_permissions", None)
        return cls(
            user_id=member.id,
            role_ids=roles,
            is_owner=bool(guild and guild.owner_id == member.id),
            is_discord_admin=bool(perms and (perms.administrator or perms.manage_guild)),
        )


class PermissionManager:
    def __init__(self, db: Database):
        self.db = db
        # v6.0 custom groups: guild -> (groups [(id, perms, role_ids)], direct members {user_id: [(group_id, source)]}).
        # This process is the only writer (AccessService calls invalidate), so the cache is always exact.
        self._custom: dict[int, tuple[list[tuple[int, frozenset, frozenset]], dict[int, list[tuple[int, str]]]]] = {}

    def invalidate(self, guild_id: int) -> None:
        self._custom.pop(int(guild_id), None)

    async def _custom_state(self, guild_id: int):
        st = self._custom.get(guild_id)
        if st is not None:
            return st
        import json
        groups = []
        for r in await self.db.fetchall("SELECT id, permissions, role_ids FROM access_groups WHERE guild_id = ?", (guild_id,)):
            try:
                perms = frozenset(p for p in json.loads(r["permissions"] or "[]") if p in DEFAULT_PERMISSIONS and p not in OWNER_ONLY)
                roles = frozenset(int(x) for x in json.loads(r["role_ids"] or "[]"))
            except (ValueError, TypeError):
                perms, roles = frozenset(), frozenset()
            groups.append((int(r["id"]), perms, roles))
        members: dict[int, list[tuple[int, str]]] = {}
        for r in await self.db.fetchall("SELECT user_id, group_id, source FROM access_members WHERE guild_id = ?", (guild_id,)):
            members.setdefault(int(r["user_id"]), []).append((int(r["group_id"]), r["source"]))
        st = (groups, members)
        if len(self._custom) > 2000:
            self._custom.clear()
        self._custom[guild_id] = st
        return st

    async def custom_grants(self, guild_id: int, actor: "Actor") -> set[str]:
        """Permissions from custom groups: linked Discord roles (live, so losing the role removes them) and direct
        membership (join codes / added by an owner). Owner-only permissions are never granted this way."""
        try:
            groups, members = await self._custom_state(guild_id)
        except Exception:  # tables missing on a very old database: no custom grants
            return set()
        direct = {gid: src for gid, src in members.get(actor.user_id, [])}
        out: set[str] = set()
        for gid, perms, roles in groups:
            if actor.role_ids & roles:
                out |= perms
            elif gid in direct:
                out |= (perms - JOIN_CODE_FORBIDDEN) if direct[gid] == "join_code" else perms
        return out - OWNER_ONLY

    async def co_owners(self, guild_id: int) -> set[int]:
        return {int(x) for x in (await self.db.get_config(guild_id, "dashboard_owner_ids", []) or [])}

    async def role_map(self, guild_id: int) -> dict[str, list[int]]:
        return await self.db.get_config(guild_id, "perm_roles", {}) or {}

    async def set_group_roles(self, guild_id: int, group: str, role_ids: Iterable[int]) -> None:
        if group not in GROUPS:
            raise ValueError(f"Unknown permission group {group}")
        mapping = await self.role_map(guild_id)
        mapping[group] = sorted({int(r) for r in role_ids})
        await self.db.set_config(guild_id, "perm_roles", mapping)

    async def overrides(self, guild_id: int) -> dict[str, list[str]]:
        return await self.db.get_config(guild_id, "perm_overrides", {}) or {}

    async def set_override(self, guild_id: int, permission: str, groups: Optional[Iterable[str]]) -> None:
        if permission not in DEFAULT_PERMISSIONS:
            raise ValueError(f"Unknown permission {permission}")
        if permission in OWNER_ONLY:
            raise ValueError("That permission always belongs to dashboard owners only.")
        ov = await self.overrides(guild_id)
        if groups is None:
            ov.pop(permission, None)
        else:
            ov[permission] = [g for g in groups if g in GROUPS]
        await self.db.set_config(guild_id, "perm_overrides", ov)

    async def groups_for(self, guild_id: int, actor: Actor) -> set[str]:
        groups = {"citizen"}
        if actor.is_owner or actor.user_id in await self.co_owners(guild_id):
            groups |= {"owner", "admin"}
        if actor.is_discord_admin:
            groups.add("admin")
        mapping = await self.role_map(guild_id)
        for group, roles in mapping.items():
            if actor.role_ids & set(roles):
                groups.add(group)
        return groups

    async def all_for(self, guild_id: int, actor: Actor) -> set[str]:
        """Every permission this actor holds (used to build the dashboard navigation)."""
        groups = await self.groups_for(guild_id, actor)
        if "owner" in groups:
            return set(DEFAULT_PERMISSIONS)
        ov = await self.overrides(guild_id)
        out = set()
        for perm, default in DEFAULT_PERMISSIONS.items():
            allowed = set(ov[perm]) if perm in ov else set(default)
            if groups & allowed or (perm == "admin.permissions" and "admin" in groups):
                out.add(perm)
        return (out | await self.custom_grants(guild_id, actor)) - OWNER_ONLY

    async def allowed_groups(self, guild_id: int, permission: str) -> set[str]:
        ov = await self.overrides(guild_id)
        if permission in ov:
            return set(ov[permission]) | {"owner"}
        return set(DEFAULT_PERMISSIONS.get(permission, ADMINS)) | {"owner"}

    async def has(self, guild_id: int, actor: Actor, permission: str) -> bool:
        groups = await self.groups_for(guild_id, actor)
        if "owner" in groups:
            return True
        if permission in OWNER_ONLY:
            return False
        allowed = await self.allowed_groups(guild_id, permission)
        # Administrators may always manage permissions so they cannot lock themselves out.
        if permission == "admin.permissions" and "admin" in groups:
            return True
        return bool(groups & allowed) or permission in await self.custom_grants(guild_id, actor)
