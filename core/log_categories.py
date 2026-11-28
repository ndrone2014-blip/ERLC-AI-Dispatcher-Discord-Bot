"""Log categories (shared by the Discord logbook and the web dashboard; no discord.py import)."""

LOG_CATEGORIES: dict[str, tuple[str, str]] = {
    # key: (label, icon)
    "calls": ("New 911 calls", "🚨"),
    "incidents": ("New incidents & live incident cards", "📁"),
    "ai_responses": ("AI dispatch responses", "🧠"),
    "assignments": ("Unit assignments", "🚓"),
    "unit_status": ("Unit status changes", "🔁"),
    "backup": ("Backup requests", "🆘"),
    "priority": ("Priority changes", "🎚️"),
    "bolos": ("BOLO announcements", "📢"),
    "closures": ("Incident closures", "🔒"),
    "failed": ("Failed dispatch requests", "⚠️"),
    "admin": ("Administrative changes", "🛠️"),
    "ai_failures": ("AI provider failures", "🔌"),
    "radio": ("Radio traffic (announcements & voice)", "📻"),
    "erlc": ("ER:LC connection changes", "🎮"),
    # v4.0 Command Center
    "members": ("Member joins & leaves", "👋"),
    "roles": ("Member role changes", "🎭"),
    "verification": ("Roblox verification", "✅"),
    "moderation": ("Moderation actions & reports", "🛡️"),
    "applications": ("Applications", "📝"),
    "staff": ("Staff changes & leave", "👥"),
    "shifts": ("Staff shifts", "⏱️"),
    "sessions": ("Sessions", "🎮"),
    "automation": ("Automations", "⚙️"),
    "commands": ("Bot commands used", "⌨️"),
    "security": ("Security events (dashboard sign-ins, denied access)", "🔐"),
    "dashboard": ("Dashboard activity", "🖥️"),
    "errors": ("System errors", "🧯"),
    # v5.0 Platform Overhaul
    "erlc_players": ("In-game player joins & leaves", "🎮"),
    "erlc_moderation": ("In-game moderation (ER:LC)", "🚔"),
    "erlc_commands": ("In-game commands run from the dashboard", "⌨️"),
    # v6.0 Public Release
    "erlc_modcalls": ("In-game moderator calls (!mod)", "📣"),
    "erlc_kills": ("In-game kill log", "💀"),
}
# Noisy categories start switched off; administrators can turn them on.
DEFAULT_ENABLED = {k: k not in {"commands", "roles", "dashboard", "erlc_players", "erlc_kills"} for k in LOG_CATEGORIES}

# v6.0 one-click setup: at most FIVE channels, each receiving a logical set of categories (every category is in one).
LOG_BUCKETS: list[tuple[str, str, str, list[str]]] = [
    # (key, channel name, topic, categories)
    ("general", "hive-general-logs", "Hive Dispatch: configuration changes, dispatch and general activity",
     ["admin", "dashboard", "commands", "calls", "incidents", "ai_responses", "assignments", "unit_status", "backup", "priority",
      "bolos", "closures", "failed", "radio", "sessions", "automation", "staff", "shifts"]),
    ("moderation", "hive-moderation-logs", "Hive Dispatch: warnings, timeouts, kicks, bans and in-game moderation",
     ["moderation", "erlc_moderation", "erlc_commands", "erlc_modcalls", "erlc_kills"]),
    ("members", "hive-member-logs", "Hive Dispatch: member joins, leaves, role changes and verification",
     ["members", "roles", "verification", "erlc_players"]),
    ("applications", "hive-application-logs", "Hive Dispatch: new applications and decisions", ["applications"]),
    ("system", "hive-system-logs", "Hive Dispatch: ER:LC API problems, integrations, security and bot errors",
     ["erlc", "ai_failures", "errors", "security"]),
]
