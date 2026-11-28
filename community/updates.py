"""Update announcements to server owners (v6.0). NOTHING is sent without explicit approval.

Flow:
  1. When the bot starts on a version it hasn't seen, `ensure_draft` creates a *draft* announcement from
     core/releases.py and the bot privately tells its own developers (never server owners) that a draft is ready.
  2. A bot owner reviews it with /hive-updates preview, edits it with /hive-updates edit, and sends it with
     /hive-updates send + a confirmation button. That click is the approval.
  3. `send` DMs each server owner ONCE (an owner of several servers gets one message), skips owners who turned update
     messages off on the dashboard, records DMs that are closed, waits between messages, and can resume after a restart
     without messaging anyone twice (one delivery row per owner and announcement).
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import TYPE_CHECKING, Callable, Optional

from core.releases import RELEASES, current
from core.version import VERSION

from .common import ServiceError, clean_text, iso_now, row_dicts

if TYPE_CHECKING:
    from .platform import CommunityPlatform

log = logging.getLogger(__name__)
SEND_DELAY_S = 1.5  # between DMs, well inside Discord's limits


class UpdateService:
    def __init__(self, p: "CommunityPlatform"):
        self.p = p
        self.db = p.db
        self._sending = False

    async def ensure_draft(self, version: str = VERSION) -> Optional[dict]:
        """Create the draft for `version` if it doesn't exist. Returns it only when it was just created."""
        if await self.db.fetchone("SELECT 1 FROM update_announcements WHERE version = ?", (version,)):
            return None
        rel = next((r for r in RELEASES if r["version"] == version), current())
        bullets = rel.get("announcement") or rel.get("highlights") or ["Bug fixes and performance improvements"]
        await self.db.execute("INSERT OR IGNORE INTO update_announcements(version, title, summary, footer) VALUES (?, ?, ?, ?)",
                              (version, f"Hive Dispatch v{version} — {rel.get('title') or 'Update'}", json.dumps(bullets),
                               "Check out the latest features! Open your dashboard or run /help."))
        return await self.get(version)

    async def get(self, version: str) -> Optional[dict]:
        r = await self.db.fetchone("SELECT * FROM update_announcements WHERE version = ?", (version,))
        if not r:
            return None
        d = dict(r)
        d["summary"] = json.loads(d["summary"] or "[]")
        d["counts"] = {row["status"]: row["n"] for row in await self.db.fetchall(
            "SELECT status, COUNT(*) n FROM update_deliveries WHERE announcement_id = ? GROUP BY status", (d["id"],))}
        return d

    async def history(self) -> list[dict]:
        out = []
        for r in row_dicts(await self.db.fetchall("SELECT version FROM update_announcements ORDER BY id DESC LIMIT 20")):
            out.append(await self.get(r["version"]))
        return out

    async def edit(self, version: str, *, title: Optional[str] = None, summary: Optional[list[str]] = None,
                   footer: Optional[str] = None) -> dict:
        a = await self.get(version)
        if not a:
            raise ServiceError("No announcement for that version.")
        if a["status"] != "draft":
            raise ServiceError(f"That announcement is already {a['status']} and can't be edited.")
        t = clean_text(title, 200) if title is not None else a["title"]
        bullets = [clean_text(x, 200) for x in summary] if summary is not None else a["summary"]
        bullets = [b for b in bullets if b][:10]
        if not t or not bullets:
            raise ServiceError("An announcement needs a title and at least one bullet point.")
        f = clean_text(footer, 200) if footer is not None else a["footer"]
        await self.db.execute("UPDATE update_announcements SET title = ?, summary = ?, footer = ? WHERE id = ?",
                              (t, json.dumps(bullets), f, a["id"]))
        return await self.get(version)

    async def cancel(self, version: str, actor_id: int) -> dict:
        a = await self.get(version)
        if not a or a["status"] != "draft":
            raise ServiceError("Only a draft can be cancelled.")
        await self.db.execute("UPDATE update_announcements SET status = 'cancelled', approved_by = ?, finished_at = ? WHERE id = ?",
                              (actor_id, iso_now(), a["id"]))
        return await self.get(version)

    @staticmethod
    def embed(a: dict, dashboard_url: str = "") -> dict:
        desc = "Hive Dispatch has received a new update!\n\n**What's new:**\n" + "\n".join(f"• {b}" for b in a["summary"])
        if a.get("footer"):
            desc += f"\n\n{a['footer']}"
        desc += "\n\n*You get this because you own a server that uses Hive Dispatch. Turn update messages off on your dashboard: Settings → General.*"
        e = {"title": f"🐝 {a['title']}"[:256], "description": desc[:4000], "color": 0xF2B233,
             "footer": {"text": f"Hive Dispatch | ERLC • v{a['version']}"}, "timestamp": True}
        if dashboard_url.startswith("https://"):
            e["buttons"] = [{"label": "Open dashboard", "url": dashboard_url}]
        return e

    async def recipients(self, guilds: list[dict]) -> dict[int, list[int]]:
        """owner_id -> [guild ids], skipping servers whose owner turned update messages off."""
        out: dict[int, list[int]] = {}
        for g in guilds:
            if not g.get("owner_id"):
                continue
            if await self.db.get_config(int(g["id"]), "update_dms", True) is False:
                continue
            out.setdefault(int(g["owner_id"]), []).append(int(g["id"]))
        return out

    async def send(self, version: str, approver_id: int, guilds: list[dict], dashboard_url: str = "",
                   progress: Optional[Callable] = None) -> dict:
        """Called only after a bot owner explicitly approved (the confirm button). Safe to call again to resume."""
        if self._sending:
            raise ServiceError("An announcement is already being sent.")
        a = await self.get(version)
        if not a:
            raise ServiceError("No announcement for that version.")
        if a["status"] not in {"draft", "sending"}:
            raise ServiceError(f"That announcement was already {a['status']}.")
        self._sending = True
        try:
            if a["status"] == "draft":
                await self.db.execute("UPDATE update_announcements SET status = 'sending', approved_by = ?, approved_at = ? WHERE id = ?",
                                      (approver_id, iso_now(), a["id"]))
            done = {int(r["owner_id"]) for r in await self.db.fetchall("SELECT owner_id FROM update_deliveries WHERE announcement_id = ?", (a["id"],))}
            targets = await self.recipients(guilds)
            # Owners of servers that opted out are recorded too, so the history is complete.
            opted = {int(g["owner_id"]) for g in guilds if g.get("owner_id")} - set(targets) - done
            for oid in opted:
                await self.db.execute("INSERT OR IGNORE INTO update_deliveries(announcement_id, owner_id, status) VALUES (?, ?, 'opted_out')",
                                      (a["id"], oid))
            embed = self.embed(a, dashboard_url)
            for n, (owner, gids) in enumerate(targets.items(), 1):
                if owner in done:
                    continue
                err = await self.p.actions.dm(owner, embed=embed)
                status = "sent" if not err else ("dm_closed" if "closed" in err.lower() else "failed")
                await self.db.execute("INSERT OR IGNORE INTO update_deliveries(announcement_id, owner_id, guild_ids, status, error) VALUES (?, ?, ?, ?, ?)",
                                      (a["id"], owner, json.dumps(gids), status, (err or None) and err[:200]))
                if progress is not None:
                    try:
                        await progress(n, len(targets))
                    except Exception:
                        pass
                await asyncio.sleep(SEND_DELAY_S)
            await self.db.execute("UPDATE update_announcements SET status = 'sent', finished_at = ? WHERE id = ?", (iso_now(), a["id"]))
            log.info("Update announcement v%s sent (approved by %s)", version, approver_id)
            return await self.get(version)
        finally:
            self._sending = False
