"""Resolve which ER:LC credentials a guild uses (encrypted DB secret first, .env fallback)."""
from __future__ import annotations

from typing import Optional

from security.secrets import SecretStore

SERVER_KEY_NAME = "erlc_server_key"
GLOBAL_KEY_NAME = "erlc_global_key"


async def resolve_server_key(secrets: SecretStore, guild_id: int, env_key: str, env_guild_id: int = 0) -> Optional[str]:
    key = await secrets.get(guild_id, SERVER_KEY_NAME)
    if key:
        return key
    # v6.0 security fix: the .env key belongs to ONE private server, so it is only used for the Discord server named in
    # ERLC_SERVER_KEY_GUILD_ID (or DEV_GUILD_ID). Before v6.0 it applied to every server when no id was set, which on a
    # public bot would let any server that invited the bot see that private server and run commands in it.
    if env_key and env_guild_id and env_guild_id == guild_id:
        return env_key
    return None


async def key_source(secrets: SecretStore, guild_id: int, env_key: str, env_guild_id: int = 0) -> Optional[str]:
    """"dashboard" (saved encrypted for this server), "env" (.env, this server only) or None. Never the key itself."""
    if await secrets.exists(guild_id, SERVER_KEY_NAME):
        return "dashboard"
    if env_key and env_guild_id and env_guild_id == guild_id:
        return "env"
    return None


async def resolve_global_key(secrets: SecretStore, guild_id: int, env_key: str) -> str:
    return (await secrets.get(guild_id, GLOBAL_KEY_NAME)) or env_key or ""


def looks_like_server_key(value: str) -> bool:
    v = (value or "").strip()
    return 10 <= len(v) <= 200 and " " not in v
