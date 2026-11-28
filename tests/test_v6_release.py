"""v6.0 Public Release: ER:LC console & errors, access control, Moderator Panel isolation, join codes, secrets,
Discord management, logging setup, DM applications, appeals, update announcements, health check, help & mentions."""
import asyncio
import json
import time

import pytest
import pytest_asyncio

from community.actions import RecordingActions
from community.platform import CommunityPlatform
from erlc.client import ERLCClient, ERLCError
from erlc.errors import explain
from erlc.live import ErlcLive
from security.audit import AuditLog
from security.permissions import DEFAULT_PERMISSIONS, OWNER_ONLY, Actor, PermissionManager
from security.secrets import MASK, SecretStore, mask
from tests.conftest import GUILD, settle
from tests.test_dashboard_api import FakeBot, ctx
from web.api import ROUTES, Api, ApiError

ALL = set(DEFAULT_PERMISSIONS) - OWNER_ONLY
MOD_ONLY = {"modpanel.view", "mod.view", "mod.warn", "erlc.view", "erlc.moderate", "shift.self"}
HEALTH = {"permissions": {"view_channel": True, "send_messages": True, "embed_links": True, "manage_roles": True, "manage_channels": True,
                          "moderate_members": True, "kick_members": True, "ban_members": True, "manage_nicknames": False, "connect": True, "speak": True},
          "top_role_position": 5, "top_role": "Hive", "role_count": 8,
          "roles": [{"id": "500", "name": "Member", "managed": False, "assignable": True}, {"id": "501", "name": "Admin", "managed": False, "assignable": False}],
          "text_channels": [{"id": "900", "name": "general", "category": "", "can_send": True}],
          "voice_channels": [{"id": "700", "name": "Dispatch", "category": "", "can_join": True, "can_speak": True, "members": 0}]}


class FakeSync:
    def __init__(self):
        self.commands, self.fail, self.ok_key = [], None, True

    async def run_command(self, gid, command):
        if self.fail:
            raise self.fail
        self.commands.append(command)
        return {"message": "Success", "_latency_ms": 12}

    async def test_connection(self, gid, key=None):
        return (self.ok_key, "Connected to 'Test RP'." if self.ok_key else "ER:LC rejected the API key. Replace it.", None)

    def state(self, gid):
        return type("S", (), {"status": "connected", "detail": "", "source": "", "kind": ""})()

    def start_guild(self, gid):
        pass

    async def reset_client(self, gid):
        pass

    def trigger(self, gid):
        pass


@pytest_asyncio.fixture
async def v6(db, core, tmp_path):
    actions = RecordingActions()
    actions.health = HEALTH
    pm = PermissionManager(db)
    p = CommunityPlatform(db, core.bus, AuditLog(db), pm, actions=actions, dispatch=core)
    bot = FakeBot(db, core, p)
    bot.secrets = SecretStore(db, "", tmp_path / "secret.key")
    bot.sync = FakeSync()
    bot.erlc_live = ErlcLive(db, core.bus)
    yield {"api": Api(bot), "p": p, "bot": bot, "db": db, "actions": actions, "pm": pm}
    await settle()


# ============================================================================ ER:LC client & error reporting
class FakeResp:
    def __init__(self, status, body=None, headers=None):
        self.status, self._body, self.headers = status, body, headers or {}

    async def json(self, content_type=None):
        if self._body is None:
            raise ValueError("no body")
        return self._body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


class FakeSession:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def request(self, method, url, **kw):
        self.calls.append((method, url, kw, time.monotonic()))
        return self.responses.pop(0)


@pytest.mark.asyncio
async def test_command_uses_v2_endpoint_and_reports_success():
    s = FakeSession([FakeResp(200, {"message": "Success"})])
    c = ERLCClient("key123456789", s)
    out = await c.run_command(":h hello")
    method, url, kw, _ = s.calls[0]
    assert method == "POST" and url.endswith("/v2/server/command") and kw["json"] == {"command": ":h hello"}
    assert kw["headers"]["server-key"] == "key123456789" and out["message"] == "Success"


@pytest.mark.asyncio
async def test_empty_server_and_refusals_are_explained_with_their_source():
    s = FakeSession([FakeResp(422, {"message": "The private server is currently offline.", "commandId": "abc-1"}),
                     FakeResp(403, {"code": 2002, "message": "Invalid server-key"}),
                     FakeResp(400, {"code": 4002, "message": "Command restricted"}),
                     FakeResp(500, {"message": "Error communicating with Roblox", "commandId": "cid-9"})])
    c = ERLCClient("key123456789", s)
    import erlc.client as cl
    cl.COMMAND_SPACING_S = 0  # don't wait between test commands
    try:
        for kind in ("server_empty", "bad_key", "restricted", "erlc_outage"):
            with pytest.raises(ERLCError) as e:
                await c.run_command(":kick Someone")
            x = explain(e.value, for_command=True)
            assert x.kind == kind and x.source == "erlc", (kind, x)
        assert e.value.command_id == "cid-9" and "cid-9" in x.hint
    finally:
        cl.COMMAND_SPACING_S = 5.0


def test_network_and_internal_errors_are_not_blamed_on_erlc():
    assert explain(ERLCError("ER:LC API request timed out", source="network")).source == "network"
    assert explain(ERLCError("No ER:LC server key configured.", None, 2000, source="hive")).kind == "not_configured"
    x = explain(RuntimeError("boom"))
    assert x.source == "hive" and "boom" in x.detail


@pytest.mark.asyncio
async def test_commands_have_their_own_rate_limit_bucket_and_wait_for_it():
    import erlc.client as cl
    cl.COMMAND_SPACING_S = 0.3
    try:
        s = FakeSession([FakeResp(200, {"message": "Success"}), FakeResp(200, {"message": "Success"}),
                         FakeResp(200, {"Name": "x", "Players": []}, {"X-RateLimit-Bucket": "global", "X-RateLimit-Remaining": "40"})])
        c = ERLCClient("key123456789", s)
        await c.run_command(":pm A hi")
        await c.run_command(":kick A")       # waits for the command window instead of being refused
        gap = s.calls[1][3] - s.calls[0][3]
        assert gap >= 0.25
        await c.get_server()
        assert c.rate.bucket == "global" and c.buckets["command"].bucket == "command"  # reads don't share the command state
    finally:
        cl.COMMAND_SPACING_S = 5.0


@pytest.mark.asyncio
async def test_command_refuses_when_the_wait_would_be_too_long():
    c = ERLCClient("key123456789", FakeSession([]))
    c.buckets["command"].blocked_until = time.time() + 60
    with pytest.raises(ERLCError) as e:
        await c.run_command(":h hi")
    assert e.value.rate_limited and explain(e.value, for_command=True).kind == "rate_limited"


@pytest.mark.asyncio
async def test_sync_loop_treats_an_empty_server_as_normal_and_waits_out_blips(v6, tmp_path):
    from erlc.synchronization import TRANSIENT_GRACE, SyncManager
    events = []

    async def rec(e):
        events.append((e.data.get("status"), e.data.get("source")))
    v6["p"].bus.subscribe("erlc.status", rec)

    class Client:
        rate = type("R", (), {"remaining": None, "reset": None})()
        mode = "empty"

        async def get_server(self, **flags):
            if self.mode == "empty":
                raise ERLCError("offline", 422, 3002)
            raise ERLCError("ER:LC API request timed out", source="network")

    client = Client()
    sm = SyncManager(v6["db"], v6["p"].bus, SecretStore(v6["db"], "", tmp_path / "k2"), lambda: None, lambda: None,
                     base_url="x", env_server_key="", env_global_key="", env_guild_id=0, poll_seconds=1)
    sm.live = v6["bot"].erlc_live

    async def fake_client(gs):
        return client
    sm._client_for = fake_client
    sm._sleep = lambda gs, s: asyncio.sleep(0.01)
    sm.start_guild(GUILD)
    await asyncio.sleep(0.1)
    assert ("server_empty", "erlc") in events and not any(s == "error" for s, _ in events)
    client.mode = "timeout"
    await asyncio.sleep(0.2)
    await sm.stop()
    statuses = [s for s, _ in events]
    assert "retrying" in statuses and statuses.index("error") > statuses.index("retrying")  # error only after the grace period
    assert ("error", "network") in events and TRANSIENT_GRACE >= 2


@pytest.mark.asyncio
async def test_console_route_returns_erlcs_real_answer(v6):
    api, sync = v6["api"], v6["bot"].sync
    ok = await api.dispatch("POST", "/erlc/command", ctx(ALL, body={"command": ":h hello"}))
    assert ok["ok"] and ok["message"] == "Success" and sync.commands == [":h hello"]
    sync.fail = ERLCError("The private server is currently offline.", 422, 3002, source="erlc", api_message="offline")
    bad = await api.dispatch("POST", "/erlc/command", ctx(ALL, body={"command": ":h hello"}))
    assert not bad["ok"] and bad["error"]["kind"] == "server_empty" and bad["error"]["source_label"] == "ER:LC API"
    with pytest.raises(ApiError) as e:
        await api.dispatch("POST", "/erlc/command", ctx(ALL, body={"command": "h hello"}))
    assert e.value.status == 400
    with pytest.raises(ApiError) as e:
        await api.dispatch("POST", "/erlc/command", ctx({"dashboard.view", "erlc.view"}, body={"command": ":h hi"}))
    assert e.value.status == 403
    with pytest.raises(ApiError) as e:  # privileged in-game command needs the API-key permission too
        await api.dispatch("POST", "/erlc/command", ctx({"dashboard.view", "erlc.command"}, body={"command": ":admin Someone"}))
    assert e.value.status == 403


# ============================================================================ secrets & API key configuration
@pytest.mark.asyncio
async def test_api_key_is_write_only_and_never_returned(v6):
    api, bot = v6["api"], v6["bot"]
    secret = "SuperSecretErlcKey123456"
    out = await api.dispatch("POST", "/settings/erlc-key", ctx(ALL, body={"key": secret}))
    assert out["ok"] and secret not in json.dumps(out)
    assert await bot.secrets.get(GUILD, "erlc_server_key") == secret
    raw = await bot.db.fetchval("SELECT ciphertext FROM secrets WHERE guild_id = ?", (GUILD,))
    assert secret not in raw  # encrypted at rest
    for path in ("/settings/erlc-api", "/settings/integrations", "/settings", "/health-check"):
        res = await api.dispatch("GET", path, ctx(ALL))
        dumped = json.dumps(res, default=str)
        assert secret not in dumped and secret[:6] not in dumped and secret[-4:] not in dumped, path
    cfg = await api.dispatch("GET", "/settings/erlc-api", ctx(ALL))
    assert cfg["configured"] and cfg["masked"] == MASK and cfg["source"] == "dashboard"
    with pytest.raises(ApiError) as e:  # staff without the API permission can't even see the config
        await api.dispatch("GET", "/settings/erlc-api", ctx(ALL - {"admin.erlc"}))
    assert e.value.status == 403
    assert mask(secret) == MASK and secret[:3] not in mask(secret)


@pytest.mark.asyncio
async def test_invalid_key_is_rejected_and_not_saved(v6):
    v6["bot"].sync.ok_key = False
    with pytest.raises(ApiError) as e:
        await v6["api"].dispatch("POST", "/settings/erlc-key", ctx(ALL, body={"key": "WrongKey123456789"}))
    assert e.value.status == 400 and "Replace" in e.value.message
    assert not await v6["bot"].secrets.exists(GUILD, "erlc_server_key")


@pytest.mark.asyncio
async def test_env_key_only_applies_to_its_own_server(db, tmp_path):
    from erlc.authentication import resolve_server_key
    s = SecretStore(db, "", tmp_path / "k3")
    assert await resolve_server_key(s, GUILD, "envkey", 0) is None          # no guild id: never shared
    assert await resolve_server_key(s, GUILD, "envkey", GUILD) == "envkey"
    assert await resolve_server_key(s, 999, "envkey", GUILD) is None


# ============================================================================ permissions, groups, owners
@pytest.mark.asyncio
async def test_custom_group_linked_to_a_role_follows_the_role(v6):
    api, pm = v6["api"], v6["pm"]
    g = await api.dispatch("POST", "/access/groups", ctx(ALL, is_owner=True, body={"name": "Mods", "permissions": ["modpanel.view", "mod.warn"],
                                                                                 "role_ids": ["500"]}))
    assert g["permissions"] == ["mod.warn", "modpanel.view"]
    with_role = Actor(user_id=42, role_ids={500})
    without = Actor(user_id=42, role_ids=set())
    assert "mod.warn" in await pm.all_for(GUILD, with_role) and await pm.has(GUILD, with_role, "modpanel.view")
    assert "mod.warn" not in await pm.all_for(GUILD, without)  # losing the Discord role removes the permission


@pytest.mark.asyncio
async def test_no_privilege_escalation_and_owner_only_permissions(v6):
    api = v6["api"]
    limited = {"dashboard.view", "admin.permissions", "mod.warn"}
    with pytest.raises(ApiError) as e:
        await api.dispatch("POST", "/access/groups", ctx(limited, body={"name": "Evil", "permissions": ["mod.ban"]}))
    assert "only grant permissions you have" in e.value.message
    with pytest.raises(ApiError):
        await api.dispatch("POST", "/access/groups", ctx(ALL, is_owner=True, body={"name": "X", "permissions": ["security.manage"]}))
    assert not await v6["pm"].has(GUILD, Actor(1, set(), is_discord_admin=True), "security.manage")
    with pytest.raises(ApiError):  # only the real Discord owner names co-owners
        await api.dispatch("PUT", "/access/owners", ctx(ALL, is_owner=True, body={"user_ids": ["77"]}))
    await api.dispatch("PUT", "/access/owners", ctx(ALL, is_owner=True, is_guild_owner=True, body={"user_ids": ["77"]}))
    assert "security.manage" in await v6["pm"].all_for(GUILD, Actor(77, set())) or await v6["pm"].groups_for(GUILD, Actor(77, set())) >= {"owner"}


@pytest.mark.asyncio
async def test_join_codes_are_single_use_hashed_revocable_and_never_grant_owner(v6):
    api, p, db = v6["api"], v6["p"], v6["db"]
    g = await api.dispatch("POST", "/access/groups", ctx(ALL, is_owner=True, body={"name": "Trial", "permissions": ["modpanel.view", "mod.warn"]}))
    code = await api.dispatch("POST", "/access/codes", ctx(ALL, is_owner=True, body={"group_id": g["id"], "max_uses": 1, "expires_hours": 24}))
    assert code["code"].startswith("HIVE-") and len(code["code"]) == 19
    stored = json.dumps([dict(r) for r in await db.fetchall("SELECT * FROM staff_join_codes")], default=str)
    assert code["code"] not in stored  # only the hash is kept
    listing = await api.dispatch("GET", "/access", ctx(ALL, is_owner=True))
    assert code["code"] not in json.dumps(listing, default=str)

    async def member(gid):
        return True
    res = await p.access.redeem(10, code["code"].lower().replace("-", " "), is_member=member)  # forgiving format
    assert res["group"] == "Trial" and res["modpanel"]
    from community.common import ServiceError
    with pytest.raises(ServiceError):
        await p.access.redeem(11, code["code"], is_member=member)  # single use
    assert await v6["pm"].has(GUILD, Actor(10, set()), "mod.warn")
    # a join-code member never gets forbidden permissions, even if the group is edited later
    await api.dispatch("PUT", f"/access/groups/{g['id']}", ctx(ALL, is_owner=True, body={"name": "Trial", "permissions": ["modpanel.view", "admin.permissions"]}))
    assert not await v6["pm"].has(GUILD, Actor(10, set()), "admin.permissions")
    with pytest.raises(ApiError):  # and codes can't be created for such a group
        await api.dispatch("POST", "/access/codes", ctx(ALL, is_owner=True, body={"group_id": g["id"]}))

    async def not_member(gid):
        return False
    g2 = await api.dispatch("POST", "/access/groups", ctx(ALL, is_owner=True, body={"name": "Staff", "permissions": ["modpanel.view"]}))
    c2 = await api.dispatch("POST", "/access/codes", ctx(ALL, is_owner=True, body={"group_id": g2["id"], "max_uses": "unlimited"}))
    with pytest.raises(ServiceError, match="Join that community"):
        await p.access.redeem(12, c2["code"], is_member=not_member)
    await api.dispatch("POST", f"/access/codes/{c2['id']}/revoke", ctx(ALL, is_owner=True, body={}))
    with pytest.raises(ServiceError):
        await p.access.redeem(12, c2["code"], is_member=member)
    with pytest.raises(ServiceError, match="isn't valid"):
        await p.access.redeem(12, "HIVE-AAAA-BBBB-CCCC", is_member=member)


@pytest.mark.asyncio
async def test_concurrent_redemptions_of_a_single_use_code(v6):
    api, p = v6["api"], v6["p"]
    g = await api.dispatch("POST", "/access/groups", ctx(ALL, is_owner=True, body={"name": "Once", "permissions": ["modpanel.view"]}))
    c = await api.dispatch("POST", "/access/codes", ctx(ALL, is_owner=True, body={"group_id": g["id"], "max_uses": 1}))

    async def member(gid):
        return True
    res = await asyncio.gather(*(p.access.redeem(100 + i, c["code"], is_member=member) for i in range(5)), return_exceptions=True)
    assert sum(1 for r in res if isinstance(r, dict)) == 1


# ============================================================================ Moderator Panel isolation
@pytest.mark.asyncio
async def test_moderator_panel_only_staff_cannot_reach_the_dashboard(v6):
    api = v6["api"]
    meta = await api.dispatch("GET", "/mp/meta", ctx(MOD_ONLY))
    assert meta["surface"] == "modpanel" and not meta["has_dashboard"] and meta["channels"] == []
    assert await api.dispatch("GET", "/mp/overview", ctx(MOD_ONLY))
    for method, path in [("GET", "/meta"), ("GET", "/moderation"), ("GET", "/members"), ("GET", "/settings"), ("POST", "/moderation"),
                         ("GET", "/erlc/live"), ("GET", "/access"), ("GET", "/settings/erlc-api")]:
        with pytest.raises(ApiError) as e:
            await api.dispatch(method, path, ctx(MOD_ONLY, body={}))
        assert e.value.status == 403, path
    with pytest.raises(ApiError) as e:  # action permissions still apply inside the panel
        await api.dispatch("POST", "/mp/cases", ctx(MOD_ONLY, body={"action": "ban", "user_id": "5", "reason": "x", "confirm": True}))
    assert e.value.status == 403
    with pytest.raises(ApiError) as e:  # and the panel itself needs modpanel.view
        await api.dispatch("GET", "/mp/cases", ctx({"dashboard.view", "mod.view"}))
    assert e.value.status == 403


@pytest.mark.asyncio
async def test_moderator_panel_actions_are_recorded(v6):
    api = v6["api"]
    case = await api.dispatch("POST", "/mp/cases", ctx(MOD_ONLY, body={"action": "warn", "user_id": "55", "reason": "Fail RP"}))
    assert case["number"] == 1 and case["action"] == "warn"
    listed = await api.dispatch("GET", "/mp/cases", ctx(MOD_ONLY))
    assert listed["items"][0]["number"] == 1
    logs = await api.dispatch("GET", "/mp/logs", ctx(MOD_ONLY))
    assert logs["total"] >= 1


@pytest.mark.asyncio
async def test_every_v6_route_is_permission_checked():
    v6_paths = [(m, p, perm) for m, p, _h, perm in ROUTES if p.startswith(("/mp/", "/access", "/discord", "/voice", "/settings/erlc", "/logs/setup"))]
    assert v6_paths and all(perm for _m, _p, perm in v6_paths)
    assert all(perm in DEFAULT_PERMISSIONS for _m, _p, perm in v6_paths)


# ============================================================================ Discord management & logging setup
@pytest.mark.asyncio
async def test_discord_overview_and_autoroles(v6):
    api, p = v6["api"], v6["p"]
    d = await api.dispatch("GET", "/discord", ctx(ALL))
    assert any(not x["ok"] and x["key"] == "manage_nicknames" for x in d["bot"]["permissions"])
    with pytest.raises(ApiError) as e:  # a role above the bot is refused before anything is saved
        await api.dispatch("PUT", "/discord/autoroles", ctx(ALL, body={"role_ids": ["501"]}))
    assert "above the bot" in e.value.message
    await api.dispatch("PUT", "/discord/autoroles", ctx(ALL, body={"enabled": True, "role_ids": ["500"]}))
    await p.members.on_join(GUILD, {"id": 900001, "name": "newbie"})
    assert v6["actions"].called("add_role")[-1][1][2] == 500
    await api.dispatch("PUT", "/discord/autoroles", ctx(ALL, body={"enabled": False}))
    n = len(v6["actions"].called("add_role"))
    await p.members.on_join(GUILD, {"id": 900002, "name": "other"})
    assert len(v6["actions"].called("add_role")) == n  # switched off


@pytest.mark.asyncio
async def test_one_click_logging_creates_at_most_five_channels_and_reuses_existing(v6):
    api, actions, bot = v6["api"], v6["actions"], v6["bot"]
    actions.existing_channels = {"hive-system-logs": 4242}
    r = await api.dispatch("POST", "/logs/setup", ctx(ALL, body={}))
    assert len(r["channels"]) == 5 and r["created"] == 4 and r["reused"] == 1
    assert len(actions.called("create_log_channels")[-1][1][1]) <= 5
    routes = bot.logbook.s["channels"]
    assert routes["moderation"] == routes["erlc_moderation"] and routes["erlc"] == 4242
    r2 = await api.dispatch("POST", "/logs/setup", ctx(ALL, body={}))
    assert r2["created"] == 0 and r2["reused"] == 5  # running it again never duplicates channels


# ============================================================================ DM applications
@pytest.mark.asyncio
async def test_dm_application_flow(v6):
    p, actions = v6["p"], v6["actions"]
    qs = [{"label": f"Question {i}", "type": "short"} for i in range(1, 4)] + [{"label": "Pick", "type": "choice", "options": ["A", "B"]},
                                                                             {"label": "Agree", "type": "confirm"}]
    form = await p.applications.save_form(GUILD, {"name": "Police", "questions": qs, "enabled": True, "answer_mode": "dm", "cooldown_hours": 0}, 1)
    assert form["answer_mode"] == "dm"
    await p.dm_applications.start(GUILD, form["id"], 77, set())
    assert "1 of 5" in actions.called("dm")[-1][2]["embed"]["title"]
    for a in ("one", "two", "back", "two again", "three", "7", "B", "nope", "I agree"):
        assert await p.dm_applications.handle(77, a)
    assert "All questions answered" in actions.called("dm")[-1][2]["embed"]["title"]
    await p.dm_applications.handle(77, "submit")
    app = (await p.applications.list(GUILD, status="open"))["items"][0]
    full = await p.applications.get(GUILD, app["number"])
    assert [a["answer"] for a in full["answers"]] == ["one", "two again", "three", "B", "Confirmed"] and full["method"] == "dm"
    assert not await p.dm_applications.handle(77, "hello")  # session finished
    from community.common import ServiceError
    with pytest.raises(ServiceError, match="already have an open application"):
        await p.dm_applications.start(GUILD, form["id"], 77, set())


@pytest.mark.asyncio
async def test_dm_application_closed_dms_and_limits(v6):
    from community.common import ServiceError, ValidationError
    p = v6["p"]
    p.actions.fail["dm"] = "Their DMs are closed."
    form = await p.applications.save_form(GUILD, {"name": "Staff", "questions": [{"label": "Why?"}], "enabled": True, "answer_mode": "dm"}, 1)
    with pytest.raises(ServiceError, match="DMs are closed"):
        await p.dm_applications.start(GUILD, form["id"], 78, set())
    assert not await p.dm_applications.active(78)
    p.actions.fail.pop("dm")
    await p.applications.save_form(GUILD, {"name": "Big", "questions": [{"label": f"Q{i}"} for i in range(30)], "enabled": True}, 1)
    with pytest.raises(ValidationError, match="30"):
        await p.applications.save_form(GUILD, {"name": "Too big", "questions": [{"label": f"Q{i}"} for i in range(31)]}, 1)
    with pytest.raises(ServiceError, match="form, not in DMs"):
        f = await p.applications.form_by_name(GUILD, "Big")
        await p.dm_applications.start(GUILD, f["id"], 79, set())


# ============================================================================ appeals, updates, health, presets
@pytest.mark.asyncio
async def test_ban_appeals_only_for_banned_members(v6):
    api, p, actions = v6["api"], v6["p"], v6["actions"]
    await p.appeals.update_settings(GUILD, {"enabled": True, "questions": ["Why?"]}, 1)
    from community.common import ServiceError
    with pytest.raises(ServiceError, match="not banned"):
        await p.appeals.submit(GUILD, 60, "x", {"0": "please"})
    actions.banned = {60: {"reason": "RDM"}}
    r = await p.appeals.submit(GUILD, 60, "Sixty", {"0": "I'm sorry"})
    with pytest.raises(ServiceError, match="open appeal"):
        await p.appeals.submit(GUILD, 60, "Sixty", {"0": "again"})
    perms = {"modpanel.view", "appeals.review"}
    with pytest.raises(ApiError):  # approving unbans, so it needs mod.ban too
        await api.dispatch("POST", f"/mp/appeals/{r['number']}/decide", ctx(perms, body={"decision": "approved"}))
    out = await api.dispatch("POST", f"/mp/appeals/{r['number']}/decide", ctx(perms | {"mod.ban"}, body={"decision": "approved", "note": "ok"}))
    assert out["status"] == "approved" and out["unban_result"] == "Unbanned" and actions.called("unban")


@pytest.mark.asyncio
async def test_update_announcement_is_never_sent_without_approval_and_never_twice(v6):
    p, actions = v6["p"], v6["actions"]
    import community.updates as up
    up.SEND_DELAY_S = 0
    draft = await p.updates.ensure_draft("6.0.0")
    assert draft and draft["status"] == "draft" and not actions.called("dm")  # creating a draft sends nothing
    assert await p.updates.ensure_draft("6.0.0") is None
    await v6["db"].set_config(3, "update_dms", False)
    guilds = [{"id": GUILD, "owner_id": "500"}, {"id": 2, "owner_id": "500"}, {"id": 3, "owner_id": "600"}]
    actions.fail["dm"] = None
    a = await p.updates.send("6.0.0", 1, guilds)
    assert a["status"] == "sent" and a["counts"] == {"sent": 1, "opted_out": 1}
    assert [c[1][0] for c in actions.called("dm")] == [500]  # one DM per owner, opted-out owner skipped
    from community.common import ServiceError
    with pytest.raises(ServiceError):
        await p.updates.send("6.0.0", 1, guilds)


@pytest.mark.asyncio
async def test_health_check_finds_real_problems(v6):
    d = await v6["api"].dispatch("GET", "/health-check", ctx(ALL))
    ids = {i["id"]: i for i in d["items"]}
    assert ids["erlc_key"]["status"] == "bad" and ids["bot_perms"]["status"] == "warn" and "Manage Nicknames" in ids["bot_perms"]["detail"]
    assert 0 <= d["score"] <= 100


@pytest.mark.asyncio
async def test_presets_are_validated(v6):
    api = v6["api"]
    with pytest.raises(ApiError):
        await api.dispatch("PUT", "/moderation/presets", ctx(ALL, body={"items": [{"name": "x", "scope": "discord", "action": "timeout", "reason": "y"}]}))
    r = await api.dispatch("PUT", "/moderation/presets", ctx(ALL, body={"items": [{"name": "RDM", "scope": "ingame", "action": "tempban", "reason": "RDM", "duration": "3d"}]}))
    assert r["items"][0]["id"] == "p1"
    with pytest.raises(ApiError):
        await api.dispatch("PUT", "/moderation/presets", ctx({"dashboard.view", "mod.view"}, body={"items": []}))


@pytest.mark.asyncio
async def test_modcall_alerts_baseline_then_notify(v6):
    p = v6["p"]
    await p.erlc_events.update_settings(GUILD, {"modcall_alerts": True}, 1)
    old = {"mod_calls": [{"caller": "Old", "caller_id": "1", "ts": 1}]}
    await p.erlc_events.on_sections(GUILD, old)  # first poll after start-up: never announced
    assert not await v6["db"].fetchone("SELECT 1 FROM notifications WHERE guild_id = ?", (GUILD,))
    await p.erlc_events.on_sections(GUILD, {"mod_calls": [{"caller": "New", "caller_id": "2", "ts": 5}, *old["mod_calls"]]})
    rows = await v6["db"].fetchall("SELECT title FROM notifications WHERE guild_id = ?", (GUILD,))
    assert [r["title"] for r in rows] == ["In-game mod call from New"]


# ============================================================================ help & mentions
def test_help_catalogue_is_built_from_real_commands():
    from bot.help_catalog import CATEGORY_KEYS, describe, permissions_in

    class P:
        def __init__(self, name, required):
            self.name, self.description, self.required, self.choices = name, "d", required, []

    async def cb(self, interaction):  # noqa: ARG001
        if not await require(interaction, "mod.warn"):  # noqa: F821
            return

    class Cmd:
        def __init__(self, name, desc, params=(), callback=None, commands=None):
            self.name, self.description, self.parameters, self.callback, self.commands = name, desc, list(params), callback, commands
    from bot.help_catalog import walk_tree
    tree = [Cmd("warn", "Warn a member", [P("member", True), P("reason", False)], cb), Cmd("shift", "", commands=[Cmd("start", "Start a shift")])]
    data = describe(walk_tree(tree))
    assert set(data) == set(CATEGORY_KEYS)
    warn = data["moderation"][0]
    assert warn["name"] == "/warn" and warn["permissions"] == ["mod.warn"] and warn["example"].startswith("/warn")
    assert data["staff"][0]["name"] == "/shift start"
    assert permissions_in(None) == []
