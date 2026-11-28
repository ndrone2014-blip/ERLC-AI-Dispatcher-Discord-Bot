"""Ban appeals (v6.0): banned members appeal on the Hive Dispatch website; staff review in the Moderator Panel.

* A banned member can't use the Discord server, so the appeal page is on the website (sign in with Discord).
  Only someone who is actually banned from that server (checked with Discord) can submit, once per cooldown.
* Approving an appeal unbans through Discord and records the real result ("Unbanned" or Discord's error).
* The member is told the decision by DM when their DMs allow it.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from database.models import dumps

from .common import ServiceError, ValidationError, clean_text, iso_now, loads, paginate_sql, utcnow

if TYPE_CHECKING:
    from .platform import CommunityPlatform

DEFAULT_QUESTIONS = ["Why were you banned?", "Why should the ban be lifted?", "Is there anything else staff should know?"]
DEFAULTS = {"enabled": False, "questions": DEFAULT_QUESTIONS, "cooldown_days": 14, "intro": "Explain honestly why your ban should be reviewed."}
STATUSES = {"open": "Open", "approved": "Approved", "denied": "Denied"}


class AppealService:
    def __init__(self, p: "CommunityPlatform"):
        self.p = p
        self.db = p.db

    async def settings(self, guild_id: int) -> dict:
        return await self.p.settings(guild_id, "appeal_settings", DEFAULTS)

    async def update_settings(self, guild_id: int, changes: dict, actor_id: int) -> dict:
        clean: dict[str, Any] = {}
        if "enabled" in changes:
            clean["enabled"] = bool(changes["enabled"])
        if "questions" in changes:
            qs = [clean_text(q, 200) for q in (changes["questions"] or [])]
            qs = [q for q in qs if q]
            if not 1 <= len(qs) <= 10:
                raise ValidationError("Appeals need between 1 and 10 questions.")
            clean["questions"] = qs
        if "cooldown_days" in changes:
            clean["cooldown_days"] = max(1, min(90, int(changes["cooldown_days"] or 14)))
        if "intro" in changes:
            clean["intro"] = clean_text(changes["intro"], 400)
        return await self.p.update_settings(guild_id, "appeal_settings", DEFAULTS, clean, actor_id)

    def link(self, guild_id: int, base_url: str) -> Optional[str]:
        return f"{base_url.rstrip('/')}/#/appeal/{guild_id}" if base_url and base_url.startswith("https://") else None

    async def _is_banned(self, guild_id: int, user_id: int) -> Optional[dict]:
        fn = getattr(self.p.actions, "ban_entry", None)
        if fn is None:
            return None
        return await fn(guild_id, user_id)

    async def public_info(self, guild_id: int, user_id: int) -> dict:
        info = self.p.actions.guild_info(guild_id)
        s = await self.settings(guild_id)
        if not info or not s["enabled"]:
            return {"available": False, "reason": "This server doesn't accept ban appeals through Hive Dispatch."}
        ban = await self._is_banned(guild_id, user_id)
        last = await self.db.fetchone("SELECT number, status, created_at FROM ban_appeals WHERE guild_id = ? AND user_id = ? ORDER BY id DESC LIMIT 1",
                                      (guild_id, int(user_id)))
        return {"available": True, "server": info.get("name"), "icon": info.get("icon_url"), "banned": ban is not None,
                "ban_reason": (ban or {}).get("reason"), "questions": s["questions"], "intro": s["intro"],
                "last": dict(last) if last else None, "cooldown_days": s["cooldown_days"]}

    async def submit(self, guild_id: int, user_id: int, username: str, answers: dict) -> dict:
        s = await self.settings(guild_id)
        if not s["enabled"] or not self.p.actions.guild_info(guild_id):
            raise ServiceError("This server doesn't accept ban appeals through Hive Dispatch.")
        ban = await self._is_banned(guild_id, user_id)
        if ban is None:
            raise ServiceError("You're not banned from this server, so there's nothing to appeal.")
        if await self.db.fetchone("SELECT 1 FROM ban_appeals WHERE guild_id = ? AND user_id = ? AND status = 'open'", (guild_id, int(user_id))):
            raise ServiceError("You already have an open appeal. Staff will review it.")
        import datetime as dt
        since = (utcnow() - dt.timedelta(days=int(s["cooldown_days"]))).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        if await self.db.fetchone("SELECT 1 FROM ban_appeals WHERE guild_id = ? AND user_id = ? AND created_at >= ?", (guild_id, int(user_id), since)):
            raise ServiceError(f"You can appeal once every {s['cooldown_days']} days.")
        clean = []
        for i, q in enumerate(s["questions"]):
            a = clean_text((answers or {}).get(str(i)) or (answers or {}).get(q), 1500)
            if not a:
                raise ValidationError(f"Please answer: “{q}”")
            clean.append({"question": q, "answer": a})
        number = await self.db.next_number(guild_id, "appeal")
        await self.db.execute("INSERT INTO ban_appeals(guild_id, number, user_id, username, ban_reason, answers) VALUES (?, ?, ?, ?, ?, ?)",
                              (guild_id, number, int(user_id), clean_text(username, 80), clean_text(ban.get("reason"), 500) or None, dumps(clean)))
        await self.p.log(guild_id, "moderation", f"Ban Appeal #{number} Submitted", fields=[("Member", f"<@{user_id}> ({clean_text(username, 60)})", True)])
        await self.p.notifications.create(guild_id, "moderation", f"New ban appeal #{number}", body=f"{clean_text(username, 60) or user_id} appealed their ban.",
                                          link=f"#/mp/appeals/{number}", permission="appeals.review")
        await self.p.publish("appeal.submitted", guild_id, number=number, user_id=int(user_id))
        return {"ok": True, "number": number}

    def _row(self, r) -> dict:
        d = dict(r)
        d["answers"] = loads(d["answers"], [])
        d["user_id"] = str(d["user_id"])
        d["reviewer_id"] = str(d["reviewer_id"]) if d.get("reviewer_id") else None
        return d

    async def list(self, guild_id: int, status: str = "open", page: int = 1) -> dict:
        where, params = ["guild_id = ?"], [guild_id]
        if status in STATUSES:
            where.append("status = ?")
            params.append(status)
        base = " FROM ban_appeals WHERE " + " AND ".join(where)
        pg = await paginate_sql(self.db, "SELECT *" + base + " ORDER BY id DESC", "SELECT COUNT(*)" + base, params, page, 25)
        pg.items = [self._row(i) for i in pg.items]
        return pg.as_dict()

    async def get(self, guild_id: int, number: int) -> Optional[dict]:
        r = await self.db.fetchone("SELECT * FROM ban_appeals WHERE guild_id = ? AND number = ?", (guild_id, int(number)))
        return self._row(r) if r else None

    async def decide(self, guild_id: int, number: int, decision: str, actor_id: int, note: str = "") -> dict:
        if decision not in {"approved", "denied"}:
            raise ValidationError("Choose approve or deny.")
        a = await self.get(guild_id, number)
        if not a:
            raise ServiceError("Appeal not found.")
        if a["status"] != "open":
            raise ServiceError(f"That appeal was already {a['status']}.")
        note = clean_text(note, 1000)
        result = None
        if decision == "approved":
            err = await self.p.actions.unban(guild_id, int(a["user_id"]), f"Ban appeal #{number} approved by {actor_id}")
            result = f"Not unbanned: {err}" if err else "Unbanned"
        await self.db.execute("UPDATE ban_appeals SET status = ?, reviewer_id = ?, decision_note = ?, unban_result = ?, decided_at = ? "
                              "WHERE guild_id = ? AND number = ?", (decision, actor_id, note or None, result, iso_now(), guild_id, int(number)))
        server = (self.p.actions.guild_info(guild_id) or {}).get("name") or "the server"
        text = (f"Your ban appeal for **{server}** was **approved** — you can join again." if decision == "approved"
                else f"Your ban appeal for **{server}** was **denied**.") + (f"\n\n**Staff note:** {note}" if note else "")
        dm_err = await self.p.actions.dm(int(a["user_id"]), embed={"title": "⚖️ Ban appeal decision", "description": text,
                                                                   "color": 0x2EA043 if decision == "approved" else 0xDA3633,
                                                                   "footer": {"text": "Hive Dispatch | ERLC"}})
        await self.p.audit.record(guild_id, actor_id, f"appeal.{decision}", f"appeal:{number}", {"unban": result})
        await self.p.log(guild_id, "moderation", f"Ban Appeal #{number} {STATUSES[decision]}",
                         fields=[("Member", f"<@{a['user_id']}>", True)] + ([("Unban", result, True)] if result else [])
                         + ([("Note", note, False)] if note else []) + ([("DM", f"Not delivered: {dm_err}", True)] if dm_err else []),
                         actor_id=actor_id, colour=0x2EA043 if decision == "approved" else 0xDA3633)
        out = await self.get(guild_id, number)
        out["dm_error"] = dm_err
        return out

    async def open_count(self, guild_id: int) -> int:
        return int(await self.db.fetchval("SELECT COUNT(*) FROM ban_appeals WHERE guild_id = ? AND status = 'open'", (guild_id,), 0))
