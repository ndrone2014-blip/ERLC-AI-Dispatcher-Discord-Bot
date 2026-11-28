"""Applications answered in Discord DMs (v6.0), alongside the existing form wizard.

The bot DMs one question at a time; the applicant replies with a normal message. Progress is saved after every
answer (a restart doesn't lose it). Applicants can type `back`, `skip` (optional questions), `cancel`, and at the end
`submit`. A DM has no server attached, so each person can answer one DM application at a time (database-enforced).

The finished answers go through `ApplicationService.submit`, so DM and form applications share the same rules
(open-duplicate check, cooldown, required roles, verification), review flow, logs and result DMs.
"""
from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING, Any, Optional

from database.models import dumps

from .common import ServiceError, clean_text, iso_now, loads, utcnow

if TYPE_CHECKING:
    from .platform import CommunityPlatform

IDLE_HOURS = 24
COLOUR = 0x8957E5
YES = {"yes", "y", "yeah", "yep", "true", "1"}
NO = {"no", "n", "nope", "false", "0"}
AGREE = {"i agree", "agree", "yes", "y", "confirm", "confirmed", "i confirm"}


def _footer(form: dict, i: int, n: int) -> dict:
    return {"text": f"{form['name']} • Question {i} of {n} • Reply 'cancel' to stop, 'back' to go back"}


class DMApplicationService:
    def __init__(self, p: "CommunityPlatform"):
        self.p = p
        self.db = p.db

    # ------------------------------------------------------------------ helpers
    async def active(self, user_id: int) -> Optional[dict]:
        r = await self.db.fetchone("SELECT * FROM application_dm_sessions WHERE user_id = ? AND status = 'active'", (int(user_id),))
        if not r:
            return None
        d = dict(r)
        d["answers"] = loads(d["answers"], {})
        d["role_ids"] = set(loads(d["role_ids"], []))
        return d

    async def _save(self, sid: int, **cols: Any) -> None:
        cols["updated_at"] = iso_now()
        sets = ", ".join(f"{k} = ?" for k in cols)
        await self.db.execute(f"UPDATE application_dm_sessions SET {sets} WHERE id = ?", (*cols.values(), sid))

    def _question_embed(self, form: dict, idx: int) -> dict:
        q = form["questions"][idx]
        n = len(form["questions"])
        how = {"short": "Reply with a short answer.", "long": "Reply with your answer (up to 1500 characters).",
               "yesno": "Reply **yes** or **no**.", "confirm": "Reply **I agree** to confirm.",
               "choice": "Reply with the number or the text of your choice.", "dropdown": "Reply with the number or the text of your choice."}[q["type"]]
        desc = f"**{q['label']}**\n\n{how}"
        if q["type"] in {"choice", "dropdown"}:
            desc += "\n" + "\n".join(f"`{i}` {o}" for i, o in enumerate(q["options"], 1))
        if not q["required"]:
            desc += "\n\n*Optional — reply **skip** to leave it blank.*"
        return {"title": f"📝 Application Question {idx + 1} of {n}", "description": desc[:4000], "color": COLOUR, "footer": _footer(form, idx + 1, n)}

    def _summary_embed(self, form: dict, answers: dict) -> dict:
        fields = []
        for q in form["questions"][:24]:
            a = answers.get(q["id"])
            fields.append({"name": q["label"][:256], "value": (str(a) if a not in (None, "") else "—")[:1024], "inline": False})
        return {"title": f"✅ All questions answered — {form['name']}", "color": 0x2EA043, "fields": fields,
                "description": "Check your answers. Reply **submit** to send your application, **back** to change the last answer, or **cancel**.",
                "footer": {"text": "Hive Dispatch | ERLC • Applications"}}

    @staticmethod
    def parse_answer(q: dict, text: str) -> tuple[Optional[Any], Optional[str]]:
        """Returns (value, error). value None + no error = skipped (optional question)."""
        t = (text or "").strip()
        low = t.lower()
        if low == "skip":
            return (None, None) if not q["required"] else (None, "This question is required, so it can't be skipped.")
        if q["type"] == "confirm":
            return ("I agree", None) if low in AGREE else (None, "Reply **I agree** to confirm, or **cancel** to stop.")
        if q["type"] == "yesno":
            if low in YES:
                return "Yes", None
            if low in NO:
                return "No", None
            return None, "Please reply **yes** or **no**."
        if q["type"] in {"choice", "dropdown"}:
            opts = q["options"]
            if t.isdigit() and 1 <= int(t) <= len(opts):
                return opts[int(t) - 1], None
            for o in opts:
                if o.lower() == low:
                    return o, None
            return None, f"Reply with a number from 1 to {len(opts)} or the exact text of an option."
        if not t:
            return None, "Please type an answer."
        if len(t) > q["max_length"]:
            return None, f"That answer is too long ({len(t)} characters; the limit is {q['max_length']})."
        return clean_text(t, q["max_length"]), None

    # ------------------------------------------------------------------ start
    async def start(self, guild_id: int, form_id: int, user_id: int, role_ids: set[int]) -> dict:
        form = await self.p.applications.form(guild_id, form_id)
        if not form:
            raise ServiceError("Form not found.")
        if form.get("answer_mode", "form") == "form":
            raise ServiceError("This application is answered with the form, not in DMs.")
        problem = await self.p.applications.can_submit(guild_id, form, user_id, role_ids)
        if problem:
            raise ServiceError(problem)
        cur = await self.active(user_id)
        if cur:
            if int(cur["guild_id"]) == guild_id and int(cur["form_id"]) == form["id"]:
                raise ServiceError("You're already answering this application in your DMs. Check your messages from Hive Dispatch.")
            raise ServiceError("You're answering another application in your DMs. Finish it or reply **cancel** there first.")
        try:
            sid = await self.db.execute("INSERT INTO application_dm_sessions(guild_id, form_id, user_id, role_ids) VALUES (?, ?, ?, ?)",
                                        (guild_id, form["id"], int(user_id), dumps(sorted(int(r) for r in role_ids))))
        except Exception as e:  # unique index: one active DM application per person
            raise ServiceError("You're already answering an application in your DMs.") from e
        server = (self.p.actions.guild_info(guild_id) or {}).get("name") or "the server"
        intro = {"title": "Hive Dispatch Applications", "color": COLOUR,
                 "description": (f"You started the **{form['name']}** application for **{server}**.\n\n"
                                 f"I'll ask **{len(form['questions'])}** question(s), one at a time. Reply to each one here.\n"
                                 "Type **back** to change your previous answer, **skip** for optional questions or **cancel** to stop.\n"
                                 f"Your progress is saved; unanswered applications expire after {IDLE_HOURS} hours."),
                 "footer": {"text": "Hive Dispatch | ERLC • Applications"}}
        err = await self.p.actions.dm(int(user_id), embed=intro)
        if err:
            await self._save(sid, status="failed")
            raise ServiceError("I couldn't DM you — your DMs are closed. Open Discord → this server → Privacy Settings → allow direct "
                               "messages, then try again (or use the form instead if the server allows it).")
        await self.p.actions.dm(int(user_id), embed=self._question_embed(form, 0))
        await self.p.log(guild_id, "applications", "DM Application Started", fields=[("Form", form["name"], True), ("Applicant", f"<@{user_id}>", True)],
                         actor_id=int(user_id))
        return {"ok": True, "form": form["name"], "questions": len(form["questions"])}

    # ------------------------------------------------------------------ replies
    async def handle(self, user_id: int, text: str) -> bool:
        """Process a DM from `user_id`. Returns True when it belonged to an application."""
        sess = await self.active(user_id)
        if not sess:
            return False
        guild_id, sid = int(sess["guild_id"]), int(sess["id"])
        form = await self.p.applications.form(guild_id, sess["form_id"])
        if not form or not form["enabled"]:
            await self._save(sid, status="cancelled")
            await self.p.actions.dm(int(user_id), content="This application was closed by the server, so your answers weren't sent.")
            return True
        low = (text or "").strip().lower()
        qs, step, answers = form["questions"], int(sess["step"]), dict(sess["answers"])
        if low == "cancel":
            await self._save(sid, status="cancelled")
            await self.p.actions.dm(int(user_id), content="❌ Application cancelled. Nothing was sent.")
            await self.p.log(guild_id, "applications", "DM Application Cancelled", fields=[("Form", form["name"], True),
                                                                                           ("Applicant", f"<@{user_id}>", True)], actor_id=int(user_id))
            return True
        if low == "back":
            step = max(0, step - 1)
            await self._save(sid, step=step)
            await self.p.actions.dm(int(user_id), embed=self._question_embed(form, step))
            return True
        if step >= len(qs):
            if low != "submit":
                await self.p.actions.dm(int(user_id), content="Reply **submit** to send your application, **back** to change the last answer, or **cancel**.")
                return True
            return await self._submit(sess, form, answers)
        q = qs[step]
        value, error = self.parse_answer(q, text)
        if error:
            await self.p.actions.dm(int(user_id), content=f"⚠️ {error}")
            return True
        answers[q["id"]] = value if value is not None else ""
        step += 1
        await self._save(sid, step=step, answers=dumps(answers))
        if step < len(qs):
            await self.p.actions.dm(int(user_id), embed=self._question_embed(form, step))
        else:
            await self.p.actions.dm(int(user_id), embed=self._summary_embed(form, answers))
        return True

    async def _submit(self, sess: dict, form: dict, answers: dict) -> bool:
        guild_id, uid, sid = int(sess["guild_id"]), int(sess["user_id"]), int(sess["id"])
        member = self.p.actions.member(guild_id, uid)
        roles = set(member.get("roles") or []) if member else sess["role_ids"]
        raw = {q["id"]: (True if q["type"] == "confirm" and answers.get(q["id"]) else answers.get(q["id"], "")) for q in form["questions"]}
        try:
            app = await self.p.applications.submit(guild_id, form["id"], uid, raw, roles, method="dm")
        except Exception as e:
            await self.p.actions.dm(uid, content=f"⚠️ Your application couldn't be sent: {e}")
            if "already have an open application" in str(e) or "once every" in str(e) or "closed" in str(e):
                await self._save(sid, status="cancelled")
            return True
        await self._save(sid, status="submitted", application_number=int(app["number"]))
        await self.p.actions.dm(uid, embed={"title": "📨 Application submitted", "color": 0x2EA043,
                                            "description": f"Your **{form['name']}** application (#{app['number']}) was sent to staff. "
                                                           "You'll get a DM when it's reviewed.", "footer": {"text": "Hive Dispatch | ERLC"}})
        return True

    async def expire_idle(self) -> int:
        cutoff = (utcnow() - dt.timedelta(hours=IDLE_HOURS)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        rows = await self.db.fetchall("SELECT id, user_id FROM application_dm_sessions WHERE status = 'active' AND updated_at < ?", (cutoff,))
        for r in rows:
            await self._save(int(r["id"]), status="expired")
            await self.p.actions.dm(int(r["user_id"]), content=f"⌛ Your application in DMs expired after {IDLE_HOURS} hours without a reply. "
                                                               "Start it again with `/apply` when you're ready.")
        return len(rows)
