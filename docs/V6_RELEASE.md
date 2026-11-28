# Hive Dispatch v6.0 — Public Release: audit, feature comparison, security review and test report

## 1. What was inspected

Stack: Python 3 · discord.py 2.7 · aiohttp web server inside the bot · SQLite (aiosqlite) with ordered migrations ·
vanilla-JS dashboard (no build step) on Netlify through an edge-function proxy. Services in `community/` never import
discord.py; Discord side effects go through `community.actions.DiscordActions`.

### Bugs found and fixed

| # | Problem | Cause | Fix |
|---|---|---|---|
| 1 | Server console: “ER:LC refused the command” | Every failure (empty server, rate limit, network, missing key, Hive bug) was reported with the same words. The client shared **one** rate-limit state between the 911 poll and commands, so a command could wait behind / be blocked by the poll, and two commands in a row (e.g. `:pm` then `:kick`) hit ER:LC's documented 1-command-per-5-seconds limit and were refused. | Per-bucket rate limits; commands wait for their window (max 12 s); every result is explained with its *source* (ER:LC / connection / Hive Dispatch), ER:LC's own message and its `commandId`. Endpoint `POST /v2/server/command` verified against the official docs. |
| 2 | “ER:LC API Error” notifications and log spam | An **empty private server** (ER:LC answers 422 / code 3002 when no one is in it) was treated as an error, so the status flapped error→connected every time the server emptied and refilled. Single timeouts were also reported immediately. | Empty server is a normal state (`server_empty`); temporary problems are only reported after 3 consecutive failures; notifications are titled by source and de-duplicated per kind for 3 h; the log channel only records real changes and only says “restored” after a reported error. |
| 3 | A key test failed when the server was empty | 422 came after authentication but was treated as a bad key | 422 during a key test = key accepted. |
| 4 | **Security:** `.env` ER:LC key used by *every* server | With no `DEV_GUILD_ID` the env key applied to any guild — on a public bot, any server inviting it could read that private server and run commands. | The env key now needs `ERLC_SERVER_KEY_GUILD_ID` (or `DEV_GUILD_ID`); startup warns otherwise. |
| 5 | Masked keys still showed characters | `mask()` printed the first and last 3 characters | Fixed placeholder `••••••••••••••••`; `SecretStore.meta()` exposes only *set / when / by whom*. |
| 6 | Integrations page said commands weren't supported | Outdated text from v4 | Capabilities list matches what the code really does. |

## 2. Feature comparison (internal)

Sources: Melonly's public documentation and listings (docs.melonly.xyz, top.gg). We reviewed *functionality only*; no
code, wording, layout or assets were copied. ✅ supported · ◐ partial · ✖ not supported · 🔒 not possible via the official API.

| Capability | Commonly offered | Hive Dispatch v6.0 |
|---|---|---|
| Web dashboard | ✅ | ✅ |
| Separate moderator panel | ✅ | ✅ new — own surface, server-enforced isolation |
| Staff join code | ✅ (one code, regenerate only) | ✅ new — many codes, per-group, expiry, single/multi-use, revocable, audited |
| Discord-role-linked permissions | ✅ | ✅ new — custom groups + built-in groups, live sync |
| Punishment presets | paid tier | ✅ free |
| Temporary bans | paid tier | ✅ free (since v5) |
| ER:LC auto shifts | paid tier | ✅ free (needs Roblox verification) |
| ER:LC event log forwarding (joins, kills, mod calls) | paid tier | ✅ free |
| Run ER:LC commands | ✅ | ✅ with explained results |
| Ban appeals | varies | ✅ new |
| Applications (form / DM) | varies | ✅ both, up to 30 questions |
| Raid rollback | some | ✖ (needs data the official API doesn't provide) |
| AFK checks via in-game code | some | ◐ not built: the API's command log doesn't reliably attribute replies; left out rather than shipped half-working |
| Vehicle / inventory management | — | 🔒 the official API offers a vehicle list only; no ownership or inventories |
| Dispatch CAD with AI, voice radio, BOLOs | rare | ✅ (Hive Dispatch's core) |

### Original v6.0 tools
* **Setup health check** — checks the ER:LC key, the bot's real permissions and role position, deleted log/welcome/review
  channels and auto-roles, sign-in and public-URL configuration, and links straight to the fix.
* **Weekly report** — a once-a-week digest built only from recorded data.
* **Explained ER:LC errors** — every failure says who caused it (ER:LC, the connection, or Hive Dispatch) and what to do.
* **Escalation-safe permission groups** — nobody can grant what they don't have; join codes can never carry permission management or the API key.

## 3. Security review

Protected: ER:LC/AI/verification keys, bot token, dashboard sessions, server configuration, per-server data.

* **Secrets** — Fernet (AES-128-CBC + HMAC-SHA256, authenticated) at rest; key only in `.env`/`data/secret.key`
  (created `0600`); never in the database, backups, frontend or logs (`register_secret` + `redact`). Write-only: no route
  returns a secret or any part of it (covered by tests that scan every relevant response).
* **Access control** — every API route declares a permission, checked server-side against the user's *current* Discord
  roles; guild ids come from the URL and are verified against real membership. Moderator-Panel-only users can reach `/mp/`
  routes only. Owner-only permissions can't be granted. Group edits can't escalate. Only the Discord owner names co-owners.
* **Join codes** — 60-bit random, SHA-256 hashed, shown once, atomic redemption (race-tested), identical error for every
  invalid case (no probing), rate-limited per account and IP, membership in the Discord server required.
* **Web** — CSRF token + same-origin check on every write, HttpOnly/SameSite cookies with only a hash stored, strict CSP
  (no inline scripts), no framing, user content always inserted as text (no `innerHTML` with data), parameterized SQL
  (the two dynamic fragments are constants), request size limit, per-session/IP rate limits, Netlify proxy secret.
* **Discord** — commands use the same permission manager as the dashboard; mentions are disabled by default; logs and
  messages never include secrets.
* **Dependencies** — `aiohttp>=3.13.3` (request-smuggling fixes CVE-2025-53643, CVE-2025-69224), `cryptography>=44`.

### Remaining risks (honest list)
* The bot and database run on the owner's PC: anyone with access to that PC (or `data/secret.key` + the database) can
  read secrets. Keep the PC secured and back up `data/secret.key` separately.
* Discord administrators of a server are dashboard administrators by design (they already control the server).
* The ngrok tunnel URL is public; requests without the Netlify proxy secret are refused, so keep `DASHBOARD_PROXY_SECRET` set.
* No system is unhackable; report issues privately to drone.hive.studios@gmail.com.

## 4. Test report

Run in an environment without discord.py/aiohttp installed (test-only stand-ins were used; they are not in the repo).

* **Automated tests:** 273 pass, including 29 new v6 tests (`tests/test_v6_release.py`, `tests/test_v6_frontend.py`).
  17 older tests that need the real discord.py / aiohttp / voice libraries could not run here; they are unchanged by v6
  and should pass on the bot's PC (`run_tests.bat`).
* **Browser test (headless Chrome)** against the real API code and a real SQLite database: all 70 dashboard pages and
  12 Moderator Panel pages load without errors as an owner and as a Moderator-Panel-only moderator; flows tested: console
  success + cooldown + history, join-code create → redeem, Moderator Panel warning, voice join + mute, one-click logging,
  mod-only redirect, phone layout.
* **Not tested here (needs live Discord/ER:LC):** real Discord role/channel creation, real voice connection, real
  ER:LC responses. Those code paths are thin wrappers around discord.py / documented ER:LC calls and are covered by
  unit tests with fakes.

## 5. Limitations
* ER:LC answers only while the private server has a player; commands are limited to about one every 5 seconds and ER:LC
  decides which commands the API may run.
* Voice listening needs the optional `discord-ext-voice-recv` library; audio is processed locally and not stored.
* Ban-appeal links and Roblox sign-in need `DASHBOARD_PUBLIC_URL` to be an https:// address.
* Auto shifts need staff to be in the Staff directory and verified with Roblox.
