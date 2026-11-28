"""Setup Health Check (v6.0, an original Hive Dispatch tool): finds configuration problems before staff hit them.

Every check reads real state (Discord permissions and roles, saved settings, the ER:LC connection) and says what to
fix and where. Nothing is guessed: a check that can't be evaluated says so instead of passing.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from .platform import CommunityPlatform

# (permission key from Discord, label, why Hive Dispatch needs it)
BOT_PERMISSIONS = [
    ("view_channel", "View Channels", "see the channels it posts in"),
    ("send_messages", "Send Messages", "post logs, panels and replies"),
    ("embed_links", "Embed Links", "send every Hive Dispatch embed"),
    ("manage_roles", "Manage Roles", "auto roles, verification roles, on-duty roles"),
    ("manage_channels", "Manage Channels", "one-click logging channel setup"),
    ("moderate_members", "Timeout Members", "timeouts from the Moderator Panel"),
    ("kick_members", "Kick Members", "kicks from the Moderator Panel"),
    ("ban_members", "Ban Members", "bans, unbans and ban appeals"),
    ("manage_nicknames", "Manage Nicknames", "Roblox nicknames after verification"),
    ("connect", "Connect", "join the dispatch voice channel"),
    ("speak", "Speak", "radio announcements in voice"),
]


def _item(cid: str, title: str, status: str, detail: str, fix: Optional[str] = None, link: Optional[str] = None) -> dict:
    return {"id": cid, "title": title, "status": status, "detail": detail, "fix": fix, "link": link}


async def run_checks(p: "CommunityPlatform", guild_id: int, *, health: Optional[dict], settings: Any, sync: Optional[dict],
                     key_source: Optional[str]) -> dict:
    out: list[dict] = []
    # ---- ER:LC
    if not key_source:
        out.append(_item("erlc_key", "ER:LC API key", "bad", "No ER:LC API key is saved, so 911 calls, live players and the console don't work.",
                         "Paste the key from Private Server Settings → ER:LC API.", "settings/integrations"))
    else:
        st = (sync or {}).get("status")
        if st in {"connected", "server_empty"}:
            out.append(_item("erlc_key", "ER:LC API key", "ok", "Saved and accepted by ER:LC." +
                             (" Your private server is empty right now." if st == "server_empty" else "")))
        elif st in {"error", "rate_limited"}:
            out.append(_item("erlc_key", "ER:LC API key", "bad" if (sync or {}).get("kind") == "bad_key" else "warn",
                             (sync or {}).get("detail") or "The last ER:LC request failed.", "Open Integrations to test or replace the key.",
                             "settings/integrations"))
        else:
            out.append(_item("erlc_key", "ER:LC API key", "info", f"Saved; connection status: {st or 'unknown'}."))
    # ---- Discord permissions
    if health is None:
        out.append(_item("bot_perms", "Bot permissions", "info", "Couldn't read the bot's permissions (is Discord connected?)."))
    else:
        missing = [(label, why) for key, label, why in BOT_PERMISSIONS if not health.get("permissions", {}).get(key)]
        if health.get("permissions", {}).get("administrator"):
            missing = []
        if missing:
            out.append(_item("bot_perms", "Bot permissions", "warn",
                             "Missing: " + "; ".join(f"{label} (to {why})" for label, why in missing),
                             "Server Settings → Roles → the Hive Dispatch role → turn these on.", "discord"))
        else:
            out.append(_item("bot_perms", "Bot permissions", "ok", "The bot has every permission its features use."))
        if health.get("top_role_position") is not None and health.get("role_count") and health["top_role_position"] <= 1:
            out.append(_item("bot_role", "Bot role position", "warn",
                             "The bot's role is at the bottom, so it can't give or remove most roles.",
                             "Drag the Hive Dispatch role above the roles it should manage (Server Settings → Roles).", "discord"))
    # ---- logging
    main = await p.db.get_config(guild_id, "log_channel_id")
    if not main:
        out.append(_item("logs", "Logging channels", "warn", "No log channel is set, so logs are only kept on the dashboard.",
                         "Use “Set up logging channels” to create them in one click.", "logs/settings"))
    elif health is not None and str(main) not in {c["id"] for c in health.get("text_channels", [])}:
        out.append(_item("logs", "Logging channels", "bad", "The main log channel was deleted or the bot can't see it.",
                         "Pick a new one or run the one-click setup again.", "logs/settings"))
    else:
        out.append(_item("logs", "Logging channels", "ok", "A main log channel is set."))
    # ---- auto roles & welcome
    w = await p.members.welcome_settings(guild_id)
    roles = {r["id"]: r for r in (health or {}).get("roles", [])}
    bad_roles = []
    for rid in w.get("auto_role_ids") or []:
        r = roles.get(str(rid))
        if health is not None and r is None:
            bad_roles.append(f"role {rid} was deleted")
        elif r is not None and not r.get("assignable"):
            bad_roles.append(f"@{r['name']} is above the bot's role")
    if w.get("auto_role_ids") and w.get("auto_role_enabled", True):
        out.append(_item("autoroles", "Automatic roles", "warn" if bad_roles else "ok",
                         ("Problems: " + "; ".join(bad_roles)) if bad_roles else f"{len(w['auto_role_ids'])} role(s) given to new members.",
                         "Choose roles below the bot's highest role." if bad_roles else None, "discord" if bad_roles else None))
    if w.get("enabled") and w.get("channel_id") and health is not None and str(w["channel_id"]) not in {c["id"] for c in health.get("text_channels", [])}:
        out.append(_item("welcome", "Welcome messages", "bad", "The welcome channel was deleted or the bot can't see it.",
                         "Pick a new welcome channel.", "discord"))
    # ---- dashboard sign-in & public address
    if not getattr(settings, "discord_client_secret", ""):
        out.append(_item("signin", "Dashboard sign-in", "bad", "DISCORD_CLIENT_SECRET isn't set in .env, so nobody can sign in.",
                         "Add it from the Discord Developer Portal (see docs/DASHBOARD.md)."))
    url = getattr(settings, "dashboard_public_url", "") or ""
    if not url.startswith("https://"):
        out.append(_item("public_url", "Public dashboard address", "info",
                         "DASHBOARD_PUBLIC_URL isn't an https:// address, so ban appeal links and Roblox sign-in can't be offered.",
                         "Set it to your Netlify or tunnel address (docs/NETLIFY.md)."))
    # ---- access
    has_staff_access = bool(await p.db.get_config(guild_id, "perm_roles", {})) or bool(
        await p.db.fetchval("SELECT COUNT(*) FROM access_groups WHERE guild_id = ?", (guild_id,), 0))
    out.append(_item("access", "Staff access", "ok" if has_staff_access else "info",
                     "Staff roles or permission groups are set up." if has_staff_access else
                     "Only the owner and Discord administrators can open the dashboard so far.",
                     None if has_staff_access else "Create groups or join codes for your staff.", None if has_staff_access else "settings/access"))
    # ---- applications pointing at deleted channels
    if health is not None:
        chans = {c["id"] for c in health.get("text_channels", [])}
        broken = [f["name"] for f in await p.applications.forms(guild_id) if f.get("review_channel_id") and f["review_channel_id"] not in chans]
        if broken:
            out.append(_item("applications", "Application review channels", "warn",
                             "These forms post to a channel that no longer exists: " + ", ".join(broken[:5]), "Pick a new review channel.", "applications"))
    order = {"bad": 0, "warn": 1, "info": 2, "ok": 3}
    out.sort(key=lambda i: order[i["status"]])
    score = round(100 * sum(1 for i in out if i["status"] == "ok") / max(1, sum(1 for i in out if i["status"] != "info")))
    return {"items": out, "score": min(100, score), "problems": sum(1 for i in out if i["status"] in {"bad", "warn"})}
