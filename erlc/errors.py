"""Turn ER:LC integration problems into honest, actionable explanations (v6.0).

Every explanation says *who* produced the problem, so staff can tell an ER:LC refusal or outage apart from a
Hive Dispatch problem:

    source = "erlc"     the ER:LC API answered and refused / failed the request
             "network"  the ER:LC API could not be reached (timeout, connection error, Cloudflare)
             "hive"     Hive Dispatch itself (no key saved, invalid input, an internal error)
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Optional

SOURCE_LABEL = {"erlc": "ER:LC API", "network": "Connection to ER:LC", "hive": "Hive Dispatch"}


@dataclass
class Explanation:
    source: str            # erlc | network | hive
    kind: str              # short machine key, e.g. "server_empty", "bad_key", "rate_limited"
    title: str             # one line for a toast / notification title
    detail: str            # what happened, in plain words
    hint: str              # what to do about it
    retryable: bool        # trying again later can work without changing anything
    status: Optional[int] = None
    code: Optional[int] = None
    command_id: Optional[str] = None
    api_message: Optional[str] = None

    def as_dict(self) -> dict:
        d = asdict(self)
        d["source_label"] = SOURCE_LABEL.get(self.source, self.source)
        return d

    def one_line(self) -> str:
        bits = [f"{self.title}. {self.detail}"]
        if self.hint:
            bits.append(self.hint)
        return " ".join(bits)


def explain(e: Any, *, for_command: bool = False) -> Explanation:
    """Explain an ERLCError (or any exception) without hiding the real cause."""
    status = getattr(e, "status", None)
    code = getattr(e, "code", None)
    source = getattr(e, "source", None)
    api_msg = getattr(e, "api_message", None)
    cmd_id = getattr(e, "command_id", None)
    retry = getattr(e, "retry_after", None)
    raw = str(e) or e.__class__.__name__
    said = f" ER:LC said: “{api_msg}”." if api_msg else ""

    def out(src, kind, title, detail, hint, retryable):
        return Explanation(src, kind, title, detail, hint, retryable, status, code, cmd_id, api_msg)

    if source is None and status is None and code is None:
        # Not an ERLCError at all: a Hive Dispatch bug or missing setup.
        return out("hive", "internal", "Hive Dispatch error", f"Hive Dispatch hit an internal error: {raw[:200]}.",
                   "It was written to the bot's log. Try again; if it keeps happening, report it with the time it happened.", True)
    if source == "hive" or code == 2000 and status is None:
        return out("hive", "not_configured", "No ER:LC API key saved",
                   "This server hasn't saved an ER:LC API key in Hive Dispatch yet.",
                   "Add it under Settings → Integrations → ER:LC API (in-game: Private Server Settings → ER:LC API).", False)
    if source == "network":
        timed_out = "timed out" in raw.lower()
        return out("network", "timeout" if timed_out else "unreachable",
                   "ER:LC API didn't answer" if timed_out else "Couldn't reach the ER:LC API",
                   ("The request took longer than 10 seconds." if timed_out else f"{raw}.")
                   + " Nothing was changed in-game.", "This is usually a temporary ER:LC or internet problem. Try again in a minute.", True)
    if getattr(e, "server_empty", False) or code == 3002 or status == 422:
        return out("erlc", "server_empty", "Your private server is empty",
                   "ER:LC only accepts API requests while at least one player is in the private server." + said,
                   "Join the server (or wait for a player) and try again." if for_command else
                   "Live data and 911 calls resume automatically when someone joins.", True)
    if status == 429 or code == 4001:
        wait = f" Wait about {int(retry) + 1} s." if retry else ""
        return out("erlc", "rate_limited", "ER:LC rate limit",
                   ("ER:LC accepts about one command every 5 seconds." if for_command else
                    "ER:LC asked Hive Dispatch to slow down.") + said,
                   f"Hive Dispatch waits automatically.{wait}", True)
    if code in {2001, 2002} or status in {401, 403} and code is None:
        return out("erlc", "bad_key", "ER:LC rejected the API key",
                   "The saved server key is invalid or expired — this usually means it was regenerated in-game." + said,
                   "Copy the new key from Private Server Settings → ER:LC API and replace it under Settings → Integrations.", False)
    if code == 2004:
        return out("erlc", "key_banned", "API key banned by ER:LC", "ER:LC has banned this server key from the API." + said,
                   "Contact ER:LC API support in their Discord server.", False)
    if code in {2003, 2005}:
        return out("erlc", "global_key", "ER:LC needs a valid application key",
                   (ERROR_TEXT.get(code) or "ER:LC refused the global API key.") + said,
                   "The bot owner must set a valid ERLC_GLOBAL_KEY (public application key) in .env.", False)
    if code == 4002:
        return out("erlc", "restricted", "ER:LC doesn't allow this command through the API",
                   "ER:LC restricts some commands for API use (error 4002)." + said, "Run it in-game instead.", False)
    if code == 4003:
        return out("erlc", "prohibited", "ER:LC blocked the message",
                   "ER:LC refused the message text (error 4003, e.g. filtered words)." + said, "Reword it and try again.", False)
    if code == 4000:
        return out("erlc", "not_authorized", "ER:LC says this key can't do that",
                   "The key isn't authorized for this action on this server (error 4000)." + said, "Check the server key belongs to this private server.", False)
    if code == 3001 or status == 400:
        return out("erlc", "bad_command", "ER:LC didn't understand the command",
                   "ER:LC rejected the command format." + said,
                   "Commands start with ':' (for example :h Hello). Check the spelling and arguments.", False)
    if code == 9999:
        return out("erlc", "module_outdated", "ER:LC in-game module is out of date",
                   "ER:LC reported its in-game module is outdated (error 9999).", "Kick all players from the private server, then retry.", True)
    if code in {1001, 1002} or (status or 0) >= 500:
        return out("erlc", "erlc_outage", "ER:LC is having a problem",
                   ("ER:LC couldn't talk to Roblox or the private server." if code == 1001 else
                    "The ER:LC API reported an internal error.") + said + " This is on ER:LC's side, not Hive Dispatch.",
                   "Try again shortly." + (f" ER:LC support reference: {cmd_id}." if cmd_id else ""), True)
    if code == 9998:
        return out("erlc", "restricted", "ER:LC restricted this resource", "ER:LC reported the resource is restricted (error 9998)." + said,
                   "This data or action isn't available through the API for this server.", False)
    return out("erlc", "unknown", "ER:LC refused the request", (f"{raw}." if raw else "Unknown error.") + said,
               "Try again. If it keeps happening, check the ER:LC API status in their Discord.", True)


ERROR_TEXT = {2003: "ER:LC says the global (application) API key is invalid.",
              2005: "ER:LC wants a public-application key for bots that serve several servers (error 2005)."}
