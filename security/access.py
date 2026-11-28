"""Dashboard access control (v6.0): custom permission groups, direct members, co-owners and staff join codes.

How someone's permissions are worked out (PermissionManager does this on every request):
  1. The Discord server owner and the co-owners they name are dashboard owners: everything, including the
     owner-only permissions.
  2. Built-in groups mapped to Discord roles (Settings → Permissions), as before v6.0.
  3. Custom groups: each has its own permission list and can be linked to Discord roles (live: losing the role removes
     the permissions on the next request) and/or given directly to people (a join code or an owner adding them).

Security rules enforced here, never only in the browser:
  * Nobody can give a group a permission they don't hold themselves (no privilege escalation), and owner-only
    permissions can't be put in a group at all.
  * Join codes are 60-bit random, stored only as SHA-256 hashes, shown once, optionally single-use and expiring,
    revocable, redeemed atomically (a single-use code can't be used twice, even at the same moment), and never carry
    owner-level permissions (JOIN_CODE_FORBIDDEN is stripped from join-code memberships).
  * Only the real Discord server owner can name co-owners.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
from typing import Any, Callable, Iterable, Optional

from community.common import ServiceError, ValidationError, clean_text, iso_in, iso_now, parse_iso, row_dicts, utcnow

from .permissions import DEFAULT_PERMISSIONS, JOIN_CODE_FORBIDDEN, OWNER_ONLY, PermissionManager

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L: easy to read out loud
CODE_RE = re.compile(r"^HIVE-[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}$")
MAX_GROUPS = 50
MAX_CODES = 100
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

# Starting points owners can create in one click (then edit freely). Original Hive Dispatch presets.
TEMPLATES: dict[str, dict] = {
    "Moderator Panel only": {"color": "#3CC8F0", "description": "Moderator Panel access without the main dashboard.",
                             "permissions": ["modpanel.view", "mod.view", "mod.warn", "erlc.view", "erlc.moderate", "bolo.view", "shift.self"]},
    "Trial Moderator": {"color": "#7EE787", "description": "Limited Moderator Panel: warnings, notes and look-ups.",
                        "permissions": ["modpanel.view", "mod.view", "mod.warn", "erlc.view", "bolo.view", "shift.self"]},
    "Moderator": {"color": "#58A6FF", "description": "Moderator Panel with warnings, timeouts, kicks and in-game moderation.",
                  "permissions": ["modpanel.view", "mod.view", "mod.warn", "mod.timeout", "mod.kick", "mod.reports_manage", "erlc.view",
                                  "erlc.moderate", "bolo.view", "bolo.manage", "shift.self", "appeals.review", "members.view"]},
    "Administrator": {"color": "#D29922", "description": "Moderation, staff management and the main dashboard.",
                      "permissions": ["dashboard.view", "modpanel.view", "mod.view", "mod.warn", "mod.timeout", "mod.kick", "mod.ban",
                                      "mod.reports_manage", "appeals.review", "erlc.view", "erlc.moderate", "erlc.ban", "staff.view",
                                      "staff.manage", "staff.notes", "staff.leave_review", "shift.self", "shift.manage", "members.view",
                                      "members.notes", "logs.view", "analytics.view", "notifications.view", "bolo.view", "bolo.manage"]},
    "Management": {"color": "#F778BA", "description": "Everything administrators have, plus settings, applications and announcements.",
                   "permissions": ["dashboard.view", "admin.config", "modpanel.view", "mod.view", "mod.warn", "mod.timeout", "mod.kick",
                                   "mod.ban", "mod.manage", "mod.reports_manage", "appeals.review", "erlc.view", "erlc.moderate", "erlc.ban",
                                   "erlc.command", "staff.view", "staff.manage", "staff.notes", "staff.leave_review", "shift.self",
                                   "shift.manage", "members.view", "members.notes", "logs.view", "logs.export", "analytics.view",
                                   "notifications.view", "application.review", "application.manage", "announcement.send", "embeds.manage",
                                   "session.manage", "bolo.view", "bolo.manage", "discord.manage"]},
}


def hash_code(code: str) -> str:
    return hashlib.sha256(code.strip().upper().encode()).hexdigest()


def new_code() -> str:
    raw = "".join(secrets.choice(ALPHABET) for _ in range(12))
    return f"HIVE-{raw[0:4]}-{raw[4:8]}-{raw[8:12]}"


def normalize_code(text: str) -> str:
    t = re.sub(r"[^A-Za-z0-9]", "", str(text or "")).upper()
    if t.startswith("HIVE"):
        t = t[4:]
    if len(t) != 12:
        return ""
    return f"HIVE-{t[0:4]}-{t[4:8]}-{t[8:12]}"


class AccessService:
    def __init__(self, db, permissions: PermissionManager, audit=None, log: Optional[Callable] = None):
        self.db = db
        self.pm = permissions
        self.audit = audit
        self.log = log  # CommunityPlatform.log (Discord log + activity feed)

    async def _audit(self, guild_id: int, actor_id: Optional[int], action: str, target: Optional[str] = None, detail: Any = None):
        if self.audit is not None:
            await self.audit.record(guild_id, actor_id, action, target, detail)

    async def _log(self, guild_id: int, title: str, fields: list, actor_id: Optional[int]) -> None:
        if self.log is not None:
            await self.log(guild_id, "security", title, fields=fields, actor_id=actor_id)

    # ------------------------------------------------------------------ groups
    @staticmethod
    def _group(r) -> dict:
        d = dict(r)
        d["permissions"] = sorted(json.loads(d.get("permissions") or "[]"))
        d["role_ids"] = [str(x) for x in json.loads(d.get("role_ids") or "[]")]
        return d

    async def groups(self, guild_id: int) -> list[dict]:
        rows = await self.db.fetchall(
            "SELECT g.*, (SELECT COUNT(*) FROM access_members m WHERE m.group_id = g.id) AS member_count FROM access_groups g "
            "WHERE g.guild_id = ? ORDER BY g.position, g.name COLLATE NOCASE", (guild_id,))
        return [self._group(r) for r in rows]

    async def group(self, guild_id: int, group_id: int) -> Optional[dict]:
        r = await self.db.fetchone("SELECT * FROM access_groups WHERE guild_id = ? AND id = ?", (guild_id, int(group_id)))
        return self._group(r) if r else None

    def _check_perms(self, wanted: Iterable[str], actor_perms: set[str], actor_is_owner: bool) -> list[str]:
        perms = sorted({str(p) for p in wanted})
        unknown = [p for p in perms if p not in DEFAULT_PERMISSIONS]
        if unknown:
            raise ValidationError(f"Unknown permission(s): {', '.join(unknown[:5])}")
        owner_only = [p for p in perms if p in OWNER_ONLY]
        if owner_only:
            raise ValidationError("Owner-only permissions can't be put in a group.")
        if not actor_is_owner:
            missing = [p for p in perms if p not in actor_perms]
            if missing:
                raise ValidationError("You can only grant permissions you have yourself. Missing: " + ", ".join(missing[:6]))
        return perms

    async def save_group(self, guild_id: int, data: dict, *, actor_id: int, actor_perms: set[str], actor_is_owner: bool,
                         group_id: Optional[int] = None, valid_role: Optional[Callable[[int], bool]] = None) -> dict:
        name = clean_text(data.get("name"), 40, required=True, field="Group name")
        color = str(data.get("color") or "#3CC8F0")
        if not COLOR_RE.match(color):
            raise ValidationError("Colour must look like #3CC8F0.")
        perms = self._check_perms(data.get("permissions") or [], actor_perms, actor_is_owner)
        roles = []
        for r in data.get("role_ids") or []:
            try:
                rid = int(str(r).strip())
            except ValueError:
                raise ValidationError("Role IDs must be numbers.") from None
            if valid_role is not None and not valid_role(rid):
                raise ValidationError("That role is not in this server.")
            roles.append(rid)
        roles = sorted(set(roles))[:25]
        desc = clean_text(data.get("description"), 200) or None
        if group_id:
            old = await self.group(guild_id, group_id)
            if not old:
                raise ServiceError("Group not found.")
            if not actor_is_owner:
                # Editing a group can't remove permissions the editor couldn't have granted either (keeps it symmetric).
                hidden = [p for p in old["permissions"] if p not in actor_perms and p not in perms]
                perms = sorted(set(perms) | set(hidden))
            try:
                await self.db.execute("UPDATE access_groups SET name = ?, description = ?, color = ?, permissions = ?, role_ids = ?, "
                                      "updated_at = ? WHERE guild_id = ? AND id = ?",
                                      (name, desc, color, json.dumps(perms), json.dumps(roles), iso_now(), guild_id, int(group_id)))
            except Exception as e:
                raise ServiceError(f"A group named '{name}' already exists.") from e
            gid = int(group_id)
            action = "access.group_update"
        else:
            if await self.db.fetchval("SELECT COUNT(*) FROM access_groups WHERE guild_id = ?", (guild_id,), 0) >= MAX_GROUPS:
                raise ServiceError(f"A server can have up to {MAX_GROUPS} custom groups.")
            try:
                gid = await self.db.execute("INSERT INTO access_groups(guild_id, name, description, color, permissions, role_ids, created_by) "
                                            "VALUES (?, ?, ?, ?, ?, ?, ?)", (guild_id, name, desc, color, json.dumps(perms), json.dumps(roles), actor_id))
            except Exception as e:
                raise ServiceError(f"A group named '{name}' already exists.") from e
            action = "access.group_create"
        self.pm.invalidate(guild_id)
        await self._audit(guild_id, actor_id, action, name, {"permissions": perms, "roles": [str(r) for r in roles]})
        await self._log(guild_id, f"Permission group {'updated' if group_id else 'created'}: {name}",
                        [("Permissions", str(len(perms)), True), ("Linked roles", " ".join(f"<@&{r}>" for r in roles) or "None", True)], actor_id)
        return await self.group(guild_id, gid)

    async def create_from_template(self, guild_id: int, template: str, *, actor_id: int, actor_perms: set[str],
                                   actor_is_owner: bool) -> dict:
        if template not in TEMPLATES:
            raise ServiceError("Unknown template.")
        t = TEMPLATES[template]
        name, n = template, 2
        while await self.db.fetchone("SELECT 1 FROM access_groups WHERE guild_id = ? AND name = ? COLLATE NOCASE", (guild_id, name)):
            name, n = f"{template} {n}", n + 1
        perms = t["permissions"] if actor_is_owner else [p for p in t["permissions"] if p in actor_perms]
        return await self.save_group(guild_id, {"name": name, "description": t["description"], "color": t["color"], "permissions": perms},
                                     actor_id=actor_id, actor_perms=actor_perms, actor_is_owner=actor_is_owner)

    async def delete_group(self, guild_id: int, group_id: int, *, actor_id: int, actor_perms: set[str], actor_is_owner: bool) -> None:
        g = await self.group(guild_id, group_id)
        if not g:
            raise ServiceError("Group not found.")
        if not actor_is_owner and any(p not in actor_perms for p in g["permissions"]):
            raise ServiceError("That group has permissions you don't have, so only a dashboard owner can delete it.")
        await self.db.execute("DELETE FROM access_members WHERE guild_id = ? AND group_id = ?", (guild_id, int(group_id)))
        await self.db.execute("UPDATE staff_join_codes SET revoked_at = COALESCE(revoked_at, ?), revoked_by = COALESCE(revoked_by, ?) "
                              "WHERE guild_id = ? AND group_id = ?", (iso_now(), actor_id, guild_id, int(group_id)))
        await self.db.execute("DELETE FROM access_groups WHERE guild_id = ? AND id = ?", (guild_id, int(group_id)))
        self.pm.invalidate(guild_id)
        await self._audit(guild_id, actor_id, "access.group_delete", g["name"])
        await self._log(guild_id, f"Permission group deleted: {g['name']}", [], actor_id)

    # ------------------------------------------------------------------ direct members
    async def members(self, guild_id: int) -> list[dict]:
        rows = await self.db.fetchall(
            "SELECT a.user_id, a.group_id, a.source, a.added_by, a.added_at, g.name AS group_name, g.color, m.username, m.display_name, "
            "m.avatar_url, m.left_at FROM access_members a JOIN access_groups g ON g.id = a.group_id LEFT JOIN members m "
            "ON m.guild_id = a.guild_id AND m.user_id = a.user_id WHERE a.guild_id = ? ORDER BY a.added_at DESC", (guild_id,))
        out = row_dicts(rows)
        for r in out:
            r["user_id"] = str(r["user_id"])
            r["added_by"] = str(r["added_by"]) if r["added_by"] else None
        return out

    async def add_member(self, guild_id: int, user_id: int, group_id: int, *, actor_id: int, actor_perms: set[str],
                         actor_is_owner: bool) -> None:
        g = await self.group(guild_id, group_id)
        if not g:
            raise ServiceError("Group not found.")
        if not actor_is_owner and any(p not in actor_perms for p in g["permissions"]):
            raise ServiceError("That group has permissions you don't have, so you can't give it to someone.")
        await self.db.execute("INSERT OR IGNORE INTO access_members(guild_id, user_id, group_id, source, added_by) VALUES (?, ?, ?, 'manual', ?)",
                              (guild_id, int(user_id), int(group_id), actor_id))
        self.pm.invalidate(guild_id)
        await self._audit(guild_id, actor_id, "access.member_add", f"user:{user_id}", {"group": g["name"]})
        await self._log(guild_id, "Staff access granted", [("Member", f"<@{user_id}>", True), ("Group", g["name"], True)], actor_id)

    async def remove_member(self, guild_id: int, user_id: int, group_id: Optional[int], *, actor_id: int) -> int:
        if group_id:
            n = await self.db.execute_rowcount("DELETE FROM access_members WHERE guild_id = ? AND user_id = ? AND group_id = ?",
                                               (guild_id, int(user_id), int(group_id)))
        else:
            n = await self.db.execute_rowcount("DELETE FROM access_members WHERE guild_id = ? AND user_id = ?", (guild_id, int(user_id)))
        self.pm.invalidate(guild_id)
        if n:
            await self._audit(guild_id, actor_id, "access.member_remove", f"user:{user_id}", {"group_id": group_id})
            await self._log(guild_id, "Staff access removed", [("Member", f"<@{user_id}>", True)], actor_id)
        return n

    # ------------------------------------------------------------------ co-owners
    async def set_co_owners(self, guild_id: int, user_ids: Iterable[Any], *, actor_id: int, actor_is_guild_owner: bool) -> list[str]:
        if not actor_is_guild_owner:
            raise ServiceError("Only the Discord server owner can choose dashboard co-owners.")
        ids = []
        for u in user_ids:
            try:
                ids.append(int(str(u).strip()))
            except ValueError:
                raise ValidationError("User IDs must be numbers.") from None
        ids = sorted(set(ids))[:10]
        await self.db.set_config(guild_id, "dashboard_owner_ids", ids)
        self.pm.invalidate(guild_id)
        await self._audit(guild_id, actor_id, "access.co_owners", None, {"users": [str(i) for i in ids]})
        await self._log(guild_id, "Dashboard co-owners changed", [("Co-owners", " ".join(f"<@{i}>" for i in ids) or "None", False)], actor_id)
        return [str(i) for i in ids]

    # ------------------------------------------------------------------ join codes
    @staticmethod
    def _code_status(r: dict) -> str:
        if r.get("revoked_at"):
            return "revoked"
        exp = parse_iso(r.get("expires_at")) if r.get("expires_at") else None
        if exp and exp <= utcnow():
            return "expired"
        if r.get("max_uses") is not None and r["uses"] >= r["max_uses"]:
            return "used_up"
        return "active"

    async def codes(self, guild_id: int) -> list[dict]:
        rows = row_dicts(await self.db.fetchall(
            "SELECT c.id, c.hint, c.group_id, c.label, c.max_uses, c.uses, c.expires_at, c.revoked_at, c.revoked_by, c.created_by, "
            "c.created_at, g.name AS group_name FROM staff_join_codes c LEFT JOIN access_groups g ON g.id = c.group_id "
            "WHERE c.guild_id = ? ORDER BY c.id DESC LIMIT 200", (guild_id,)))
        for r in rows:
            r["status"] = self._code_status(r)
            r["display"] = f"HIVE-••••-••••-{r['hint']}"
            for k in ("created_by", "revoked_by"):
                r[k] = str(r[k]) if r[k] else None
            r["redeemed_by"] = [str(x["user_id"]) for x in await self.db.fetchall(
                "SELECT user_id FROM staff_join_redemptions WHERE code_id = ? ORDER BY id DESC LIMIT 20", (r["id"],))]
        return rows

    async def create_code(self, guild_id: int, group_id: int, *, actor_id: int, actor_perms: set[str], actor_is_owner: bool,
                          label: str = "", expires_hours: Optional[int] = 168, max_uses: Optional[int] = 1) -> dict:
        g = await self.group(guild_id, group_id)
        if not g:
            raise ServiceError("Choose a permission group for the code.")
        bad = [p for p in g["permissions"] if p in JOIN_CODE_FORBIDDEN]
        if bad:
            raise ServiceError("Join codes can't hand out permission management or the ER:LC API key. Remove "
                               + ", ".join(bad) + " from the group, or give it through a Discord role instead.")
        if not actor_is_owner and any(p not in actor_perms for p in g["permissions"]):
            raise ServiceError("That group has permissions you don't have, so you can't create codes for it.")
        active = await self.db.fetchval("SELECT COUNT(*) FROM staff_join_codes WHERE guild_id = ? AND revoked_at IS NULL", (guild_id,), 0)
        if active >= MAX_CODES:
            raise ServiceError(f"Revoke some old codes first (a server can have {MAX_CODES} unrevoked codes).")
        if expires_hours not in (None, ""):
            expires_hours = int(expires_hours)
            if not 1 <= expires_hours <= 720:
                raise ValidationError("Expiry must be between 1 hour and 30 days.")
        if max_uses not in (None, ""):
            max_uses = int(max_uses)
            if not 1 <= max_uses <= 100:
                raise ValidationError("Uses must be between 1 and 100 (or unlimited).")
        else:
            max_uses = None
        code = new_code()
        cid = await self.db.execute(
            "INSERT INTO staff_join_codes(guild_id, code_hash, hint, group_id, label, max_uses, expires_at, created_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (guild_id, hash_code(code), code[-4:], int(group_id), clean_text(label, 60) or None, max_uses,
             iso_in(expires_hours * 3600) if expires_hours else None, actor_id))
        await self._audit(guild_id, actor_id, "access.code_create", f"code:{cid}",
                          {"group": g["name"], "max_uses": max_uses, "expires_hours": expires_hours})
        await self._log(guild_id, "Staff join code created", [("Group", g["name"], True), ("Code", f"…{code[-4:]}", True),
                                                             ("Uses", str(max_uses or "Unlimited"), True)], actor_id)
        return {"id": cid, "code": code, "group": g["name"], "max_uses": max_uses,
                "expires_at": iso_in(expires_hours * 3600) if expires_hours else None}

    async def revoke_code(self, guild_id: int, code_id: int, *, actor_id: int) -> None:
        n = await self.db.execute_rowcount("UPDATE staff_join_codes SET revoked_at = ?, revoked_by = ? WHERE guild_id = ? AND id = ? "
                                           "AND revoked_at IS NULL", (iso_now(), actor_id, guild_id, int(code_id)))
        if not n:
            raise ServiceError("Code not found or already revoked.")
        await self._audit(guild_id, actor_id, "access.code_revoke", f"code:{code_id}")
        await self._log(guild_id, "Staff join code revoked", [("Code ID", str(code_id), True)], actor_id)

    async def redeem(self, user_id: int, text: str, *, is_member: Callable[[int], Any]) -> dict:
        """Join a server's staff with a code. `is_member(guild_id)` says whether the user is in that Discord server.

        Every failure gives the same answer, so codes can't be probed."""
        code = normalize_code(text)
        generic = ServiceError("That join code isn't valid. Check it with the person who gave it to you — codes can expire or be single-use.")
        if not code or not CODE_RE.match(code):
            raise generic
        row = await self.db.fetchone("SELECT * FROM staff_join_codes WHERE code_hash = ?", (hash_code(code),))
        if row is None or self._code_status(dict(row)) != "active":
            raise generic
        guild_id, cid, gid = int(row["guild_id"]), int(row["id"]), int(row["group_id"])
        member = is_member(guild_id)
        if hasattr(member, "__await__"):
            member = await member
        if not member:
            raise ServiceError("Join that community's Discord server first, then use the code again.")
        g = await self.group(guild_id, gid)
        if not g:
            raise generic
        if await self.db.fetchone("SELECT 1 FROM access_members WHERE guild_id = ? AND user_id = ? AND group_id = ?", (guild_id, int(user_id), gid)):
            return {"guild_id": str(guild_id), "group": g["name"], "already": True, "modpanel": "modpanel.view" in g["permissions"],
                    "dashboard": "dashboard.view" in g["permissions"]}
        async with self.db.transaction() as c:
            # Atomic: the WHERE clause re-checks every rule, so two people racing for a single-use code can't both win.
            cur = await c.execute("UPDATE staff_join_codes SET uses = uses + 1 WHERE id = ? AND revoked_at IS NULL "
                                  "AND (max_uses IS NULL OR uses < max_uses) AND (expires_at IS NULL OR expires_at > ?)", (cid, iso_now()))
            if cur.rowcount != 1:
                raise generic
            await c.execute("INSERT OR IGNORE INTO access_members(guild_id, user_id, group_id, source, code_id, added_by) "
                            "VALUES (?, ?, ?, 'join_code', ?, NULL)", (guild_id, int(user_id), gid, cid))
            await c.execute("INSERT INTO staff_join_redemptions(code_id, guild_id, user_id) VALUES (?, ?, ?)", (cid, guild_id, int(user_id)))
        self.pm.invalidate(guild_id)
        await self._audit(guild_id, int(user_id), "access.code_redeem", f"code:{cid}", {"group": g["name"]})
        await self._log(guild_id, "Staff join code redeemed", [("Member", f"<@{user_id}>", True), ("Group", g["name"], True),
                                                              ("Code", f"…{row['hint']}", True)], int(user_id))
        return {"guild_id": str(guild_id), "group": g["name"], "already": False, "modpanel": "modpanel.view" in g["permissions"],
                "dashboard": "dashboard.view" in g["permissions"]}
