"""/help catalogue (v6.0). The command list itself always comes from the bot's live command tree, so /help only ever
shows commands that really exist and updates itself when commands are added. This module only adds what Discord
doesn't know: which category a command belongs to, a hand-written example where the generated one isn't enough,
and known limitations. Required permissions are read from each command's own `require(interaction, "...")` check.
"""
from __future__ import annotations

import inspect
import re
from typing import Any, Callable, Optional

CATEGORIES: list[tuple[str, str, str]] = [
    # key, title, one-line description
    ("general", "🐝 General", "Getting started and everyday commands"),
    ("dispatch", "🚨 Dispatch", "911 calls, incidents, units, BOLOs and radio"),
    ("moderation", "🛡️ Moderation", "Warnings, timeouts, kicks, bans, cases and reports"),
    ("erlc", "🎮 ER:LC", "Your private server: players, in-game moderation and the API"),
    ("management", "🧭 Server Management", "Setup, logging, departments, verification and sessions"),
    ("applications", "📝 Applications", "Apply, review and manage applications"),
    ("staff", "👥 Staff", "Staff team, shifts and leave"),
    ("dashboard", "🖥️ Dashboard", "The web dashboard and Moderator Panel"),
    ("utility", "🧰 Utility", "Information, statistics and quick look-ups"),
    ("voice", "🎙️ Voice", "The dispatcher voice in Discord voice channels"),
    ("configuration", "⚙️ Configuration", "Settings, permissions and AI providers"),
]
CATEGORY_KEYS = [c[0] for c in CATEGORIES]

# Top-level command name -> category.
TOP: dict[str, str] = {
    "help": "general", "about": "general", "verify": "general", "profile": "general", "ask": "general", "report-member": "moderation",
    "join-staff": "staff",
    "911": "dispatch", "dispatch": "dispatch", "incident": "dispatch", "incident-view": "dispatch", "incident-update": "dispatch",
    "incident-close": "dispatch", "incident-close-all": "dispatch", "calls": "dispatch", "priority": "dispatch", "bolo": "dispatch",
    "broadcast": "dispatch", "unit": "dispatch", "unit-register": "dispatch", "unit-status": "dispatch", "unit-assign": "dispatch",
    "unit-unassign": "dispatch", "unit-list": "dispatch", "available-units": "dispatch", "backup": "dispatch", "attach": "dispatch",
    "detach": "dispatch", "report": "dispatch", "notice": "dispatch", "call": "dispatch",
    "warn": "moderation", "timeout": "moderation", "kick": "moderation", "ban": "moderation", "unban": "moderation", "history": "moderation",
    "case": "moderation",
    "ingame": "erlc", "erlc": "erlc",
    "setup": "management", "setup-guide": "management", "logs": "management", "departments": "management", "verification": "management",
    "session": "management", "announcement": "management", "member": "management", "reset-settings": "management", "test": "management",
    "apply": "applications", "application": "applications",
    "staff": "staff", "shift": "staff",
    "dashboard": "dashboard", "mod-panel": "dashboard",
    "ping": "utility", "version": "utility", "statistics": "utility", "server-info": "utility", "bot-info": "utility", "stats": "utility",
    "voice": "voice",
    "settings": "configuration", "permissions": "configuration", "ai": "configuration", "ai-provider": "configuration",
    "ai-status": "configuration", "ai-test": "configuration", "ai-model": "configuration", "ai-failover": "configuration",
    "hive-updates": "configuration",
}

EXAMPLES: dict[str, str] = {
    "dispatch ask": "/dispatch ask message:we have a vehicle crash at the bank, need EMS",
    "warn": "/warn member:@Someone reason:Fail RP at the gas station",
    "timeout": "/timeout member:@Someone duration:1h reason:Spamming",
    "ingame kick": "/ingame kick player:Some_Player reason:RDM",
    "ingame tempban": "/ingame tempban player:Some_Player duration:3d reason:Repeated RDM",
    "apply": "/apply form:Police Department",
    "shift start": "/shift start type:Patrol",
    "join-staff": "/join-staff code:HIVE-ABCD-EFGH-JKMN",
    "voice join": "/voice join",
    "hive-updates send": "/hive-updates send",
}

LIMITS: dict[str, str] = {
    "ingame": "Runs through the official ER:LC API: your private server must have at least one player, and ER:LC accepts about one command every 5 seconds.",
    "voice": "Listening needs the optional voice-receive library on the bot's PC.",
    "timeout": "Discord's maximum timeout is 28 days.",
    "apply": "Forms have up to 30 questions. DM applications need your DMs to be open.",
    "hive-updates": "Only Hive Dispatch's developers can use this.",
    "ban": "The bot's role must be above the member's highest role.",
    "kick": "The bot's role must be above the member's highest role.",
}

_REQ = re.compile(r"""(?:require|has_perm)\(\s*\w+\s*,\s*["']([a-z_]+\.[a-z_]+)["']""")


def category_of(qualified: str) -> str:
    top = qualified.split(" ", 1)[0]
    return TOP.get(top, "utility")


def permissions_in(callback: Optional[Callable]) -> list[str]:
    """Permission keys checked by a command's callback, read from its source (so it stays correct automatically)."""
    if callback is None:
        return []
    try:
        src = inspect.getsource(callback)
    except (OSError, TypeError):
        return []
    seen: list[str] = []
    for m in _REQ.finditer(src):
        if m.group(1) not in seen:
            seen.append(m.group(1))
    return seen[:3]


def example_for(qualified: str, params: list[dict]) -> str:
    if qualified in EXAMPLES:
        return EXAMPLES[qualified]
    parts = [f"/{qualified}"]
    for p in params:
        if p["required"]:
            parts.append(f"{p['name']}:<{p['name']}>")
    return " ".join(parts)


def limitation_for(qualified: str) -> Optional[str]:
    return LIMITS.get(qualified) or LIMITS.get(qualified.split(" ", 1)[0])


def describe(entries: list[dict]) -> dict[str, list[dict]]:
    """entries: [{qualified, description, params:[{name, description, required, choices}], callback, default_permissions}]
    -> {category: [command dicts ready for display]} (sorted, every category present)."""
    out: dict[str, list[dict]] = {k: [] for k in CATEGORY_KEYS}
    for e in entries:
        q = e["qualified"]
        perms = permissions_in(e.get("callback"))
        out[category_of(q)].append({"name": f"/{q}", "qualified": q, "description": e.get("description") or "—", "permissions": perms,
                                    "discord_permission": e.get("default_permissions"), "params": e.get("params") or [],
                                    "example": example_for(q, e.get("params") or []), "limitation": limitation_for(q),
                                    "guild_only": e.get("guild_only", True)})
    for k in out:
        out[k].sort(key=lambda c: c["name"])
    return out


def walk_tree(commands: list[Any]) -> list[dict]:
    """Flatten discord.py app commands (groups → their subcommands) into plain dicts. Works on duck-typed objects."""
    entries: list[dict] = []

    def visit(cmd: Any, prefix: str = "") -> None:
        name = f"{prefix}{cmd.name}"
        children = getattr(cmd, "commands", None)
        if children:
            for c in children:
                visit(c, name + " ")
            return
        params = []
        for p in getattr(cmd, "parameters", []) or []:
            params.append({"name": p.name, "description": getattr(p, "description", "") or "", "required": bool(getattr(p, "required", False)),
                           "choices": [c.name for c in (getattr(p, "choices", None) or [])][:10]})
        dp = getattr(cmd, "default_permissions", None)
        entries.append({"qualified": name, "description": getattr(cmd, "description", ""), "params": params,
                        "callback": getattr(cmd, "callback", None),
                        "default_permissions": [k for k, v in (dp or []) if v] if dp is not None and hasattr(dp, "__iter__") else None,
                        "guild_only": bool(getattr(cmd, "guild_only", False))})

    for c in commands:
        if getattr(c, "type", None) is not None and str(getattr(c, "type", "")).endswith(("user", "message")):
            continue  # context-menu commands have no slash form
        visit(c)
    return entries
