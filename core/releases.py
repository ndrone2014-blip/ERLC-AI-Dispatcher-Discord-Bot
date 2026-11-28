"""Release history shown on the dashboard's "What's new" page and used for update announcements (no discord.py)."""
from __future__ import annotations

from .version import RELEASE, RELEASE_DATE, VERSION

RELEASES: list[dict] = [
    {"version": "6.0.0", "date": "2026-11-28", "title": "Public Release",
     "announcement": [
         "Dashboard permissions: custom groups, Discord role sync, co-owners and staff join codes",
         "New Moderator Panel: staff can moderate without full dashboard access",
         "Discord management: auto roles, welcome & goodbye, one-click logging channels",
         "Voice controls on the dashboard; applications answered in DMs; ban appeals",
         "ER:LC server console fixed with clear reasons when ER:LC refuses a command",
         "Security hardening, setup health check, bug fixes and performance improvements",
     ],
     "highlights": [
         "🔐 Access control: custom permission groups linked to Discord roles, co-owners, owner-only security, join codes",
         "🛡️ Moderator Panel: a separate staff surface for Discord and in-game moderation, history, notes and appeals",
         "🎮 ER:LC console: per-bucket rate limits, command history, accepted / refused results with the real reason",
         "🧭 Discord management: auto roles, welcome & goodbye, rules channel, staff roles, one-click logging channels",
         "📝 Applications can be answered in DMs (up to 30 questions); ⚖️ ban appeals on the website",
         "🎙️ Voice management on the dashboard: join, leave, mute, deafen and listening controls",
         "🩺 Setup health check, punishment presets, ER:LC auto shifts, mod-call alerts and weekly reports",
         "🛠️ Security audit: masked API keys, scoped .env key, privilege-escalation guards, quieter ER:LC error reporting",
     ]},
    {"version": "5.0.1", "date": "2026-11-27", "title": "Hive Dispatch rename",
     "highlights": ["🐝 Pulse Dispatch is now Hive Dispatch | ERLC — same bot, same data"]},
    {"version": "5.0.0", "date": "2026-11-27", "title": "Platform Overhaul",
     "highlights": ["🖥️ Redesigned dark dashboard", "🎮 ER:LC live server", "🚔 Moderation center", "👁️ BOLO board", "👥 Staff overview"]},
    {"version": "4.0.0", "date": "2026-11-27", "title": "Command Center Update",
     "highlights": ["🖥️ Web dashboard", "✅ Roblox verification", "📝 Applications", "🛡️ Moderation cases"]},
]


def current() -> dict:
    for r in RELEASES:
        if r["version"] == VERSION:
            return r
    return {"version": VERSION, "date": RELEASE_DATE, "title": RELEASE, "highlights": [], "announcement": []}
