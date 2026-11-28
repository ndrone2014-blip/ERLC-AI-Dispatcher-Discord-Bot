# Changelog

## ⚡ Hive Dispatch | ERLC — Speed Update · v6.1.0 (2026-11-28)

The dispatcher answers much faster, by voice and in text. Nothing to configure: `git pull` and restart the bot.
Migration `008_speed.sql` only adds database indexes. Still **100% free**.

### 🧠 AI replies
- **Hedged requests:** if the first AI provider hasn't answered after ~1 second, the next one is started in parallel and
  whichever answers first wins. A slow or overloaded free tier no longer makes dispatch wait.
- **One time limit per request** instead of one per provider: a request can no longer stack 4 s + 4 s + 4 s timeouts while
  failing over. A provider that errors is skipped instantly.
- **Gemini 3 "thinking" set to minimal** (low on Pro models) — dispatch needs a short answer now, not deep reasoning.
  Models that reject the setting are detected and sent the old way automatically.
- Provider order, keys and cooldowns are cached for 15 seconds (cleared instantly on any change) instead of being
  re-read from the database on every request; usage statistics are written after the reply, not before it.
- Shorter limits: questions 5 s (was 6 s), AI announcement wording 1.8 s (was 3 s).

### 🎙️ Voice
- Speech-to-text is the only step that runs one clip at a time: understanding and answering now run alongside it, so
  officers no longer queue behind someone else's AI lookup. Each officer's own transmissions stay in order.
- Voice AI understanding is capped at 4.5 s; the Discord log post no longer delays the spoken reply.
- End of speech is detected up to 50 ms sooner; "go ahead" after a lone "Dispatch" comes after 0.9 s (was 1.2 s).

### 💬 Text dispatch
- The dispatch channel starts working on a message at the same time as it shows "typing…", and `/dispatch ask` starts
  before Discord's "thinking" reply goes out.
- AI fallback for text is capped at 4.5 s (was 6 s).

### 🚨 New calls & database
- New 911 calls are never held more than 2 s for AI wording (was 3.5 s); the instant template is used otherwise.
- SQLite now runs with `synchronous = NORMAL` (crash-safe in WAL mode), so commits stop waiting on a full disk flush.

## 🐝 Hive Dispatch | ERLC — Public Release · v6.0.0 (2026-11-28)

The full public release. **Everything from v5 keeps working**: settings, data and commands are preserved. New tables are
added automatically on first start (migration `007_v6_release.sql` only adds tables and columns). Still **100% free**.

> After updating: `pip install -r requirements.txt` (security updates for aiohttp and cryptography), `git pull`, restart the bot.
> **Action needed only if** you set `ERLC_SERVER_KEY` in `.env`: add `ERLC_SERVER_KEY_GUILD_ID=<your server id>` (security fix),
> or save the key on the dashboard (Settings → Integrations & ER:LC API).

### 🔐 Dashboard access control
- Custom permission groups with granular permissions, linked to Discord roles (live: lose the role, lose the access),
  templates (Moderator Panel only, Trial Moderator, Moderator, Administrator, Management), people added directly.
- Dashboard owners: the Discord server owner plus co-owners they choose. Owner-only security settings.
- Staff join codes: per group, expiring, single- or multi-use, revocable, shown once, redeemed at `/#/join` or `/join-staff`.
- Nobody can grant a permission they don't have; join codes never hand out permission management or the ER:LC key.

### 🛡️ Moderator Panel (new)
- A separate staff surface: overview, moderate (Discord + in-game, with presets), player & member lookup, Discord cases,
  in-game records, active punishments, moderation log, member reports, ban appeals, live server + console, staff activity, my shift.
- Staff can have the Moderator Panel without the dashboard; the server refuses every dashboard route for them.

### 🎮 ER:LC
- Server console fixed and rebuilt: separate rate-limit buckets, commands wait for ER:LC's 5-second window, history (↑/↓),
  output log, loading and cooldown indicators, clear output, and the real reason when a command is refused.
- “ER:LC API Error” spam fixed: an empty server is no longer an error, short blips aren't reported, every problem says
  whether ER:LC, the connection or Hive Dispatch caused it, and repeats are de-duplicated.
- New ER:LC API card: masked key, source, test, replace, remove, clear fix instructions.
- ER:LC automations: auto shifts, in-game mod-call alerts, kill-log and mod-call log categories.

### 🧭 Discord management
- Discord settings page: bot permission check, automatic roles (toggle, deleted-role and role-position handling),
  welcome & goodbye, rules channel (`{rules}`), staff roles, moderation notifications, command permission overview.
- One-click logging: up to five private channels (general, moderation, member, application, system), existing ones reused.
- Voice page: join/move, leave, mute, deafen, listening, status. The /voice commands still work.

### 📝 Community
- Applications answered in DMs, one question at a time (back / skip / cancel / submit, progress saved, 24 h expiry), or
  the form, or the applicant's choice. Up to 30 questions. Optional duplicate blocking.
- Ban appeals on the website for banned members; reviewed in the Moderator Panel; approving unbans.
- Punishment presets, weekly report, setup health check, "What's new" page.

### 🤖 Bot
- New `/help`: built from the live command list, 11 categories, permissions, options, examples, limitations, pages.
- Mentioning the bot shows a short getting-started card (invite, dashboard, /help) — at most once a minute per channel.
- Update announcements to server owners: drafted automatically, **sent only after a developer approves** with
  `/hive-updates send` + confirmation; one DM per owner, opt-out on the dashboard, full history.
- `/join-staff`, `/mod-panel`.

### 🎨 Dashboard look
- Same layout and identity, with more purposeful colour: a hue per navigation section, accent strips on key cards,
  livelier buttons, stat tiles and notifications, and honey-amber for the Moderator Panel.

### 🛠️ Security
- See **docs/V6_RELEASE.md** for the full audit, feature comparison, test report and remaining risks.

## 🐝 Hive Dispatch | ERLC — Rename · v5.0.1 (2026-11-27)

Pulse Dispatch | ERLC is now **Hive Dispatch | ERLC**. Same bot, same logo, same data and settings.
- New name everywhere: embeds and footers, `/help`, `/bot-info`, the guide, the dashboard, sign-in pages and docs.
- The assistant is now **Hive** (`/ask`, "Ask Hive" in the dashboard). New verification codes start with `hive`;
  codes handed out before the update still work.
- `/logs create` now suggests `#hive-logs`. An existing `#pulse-logs` channel keeps working, rename it if you like.
- Netlify: the environment variables are now `HIVE_BOT_URL` and `HIVE_PROXY_SECRET`. The old `PULSE_*` names keep
  working, so nothing breaks if you don't change them.

## 🚀 Hive Dispatch | ERLC — Platform Overhaul · v5.0.0 (2026-11-27)

Hive Dispatch becomes a complete ER:LC management platform. **Everything from v4 keeps working**: settings, data,
commands and integrations are preserved. New tables are added automatically on first start (migration `005_platform.sql`
only adds tables and columns). Still **100% free**: no premium tiers, no paid unlocks, no artificial limits.

> After updating: `git pull`, restart the bot. On Netlify the new dashboard deploys automatically from GitHub.
> New permissions (Settings → Permissions): `erlc.view`, `erlc.moderate`, `erlc.ban`, `erlc.command`. Their defaults
> follow your existing groups (team / moderators / management / admins), so most servers need no changes.

### 🖥️ Completely redesigned dashboard (dark mode only)
- New design system: professional sidebar with icons and collapsible groups, sticky top bar with breadcrumbs, consistent
  spacing and typography, statistic cards, clean SVG charts with gradients, better tables, modern toasts, skeleton
  loading, empty states with guidance, tooltips and smooth (reduced-motion aware) animations. Light mode is removed.
- Uses the screen well from phones to ultra-wide monitors: 12-column grid, content max width, tables become cards on
  phones, slide-in menu, bottom-sheet dialogs on mobile.
- **Command palette** (Ctrl K / ⌘K or `/`): jump to any page, run quick actions (start shift, moderate a player,
  create a BOLO…) and search players, members, staff, incidents, BOLOs, cases and applications.
- **Notification center** drawer with All / Unread, mark-as-read and links. First-visit onboarding.
- Customizable overview: choose which numbers and panels you see and reorder them (saved per user).

### ⚡ No more full-page refreshing (the root cause is fixed)
- The ER:LC loop sent a "still connected" event after every poll, and every page rebuilt itself on every event, so the
  page was wiped and redrawn every few seconds. Poll heartbeats are no longer sent to the browser, and pages now
  subscribe only to the events that matter to them.
- Pages update their own data regions in place. Scroll position, current route, tab, open menus/modals and anything
  you're typing are preserved. Updates pause while you type and while the tab is hidden; identical requests are shared.
- A session that expires shows a banner instead of reloading the app and losing your work.

### 🎮 ER:LC live management
- The same single poll now also asks for the documented `Staff`, `JoinLogs`, `Queue`, `ModCalls`, `CommandLogs` and
  `KillLogs` sections. If ER:LC refuses them they're switched off for 15 minutes and 911 polling carries on.
- **Live server** page: live player list (team, callsign, location, in-game staff from the API's permission field, BOLO
  flags), player count, server status, joins & leaves, join log, kill log, command log, mod calls, server staff and the
  ER:LC ban list. **Server console** to run commands (`erlc.command`, audited).
- Joins/leaves are detected by comparing the real player list between polls; the first poll after start-up is only a
  baseline. **Players** directory remembers everyone seen in your server.
- Nothing is invented: unavailable sections and connection problems are shown as such.

### 🚔 Moderation center
- One place for in-game and Discord moderation: statistics, actions over time, top moderators, latest actions, quick
  player lookup.
- **In-game records** against Roblox players: warning, kick, ban, temporary ban, unban and notes. Optionally carried out
  in-game (`:pm`, `:kick`, `:ban`, `:unban`) with the result stored on the record — a failed command is recorded
  honestly. Temporary bans lift themselves (and send `:unban` if the ban was sent in-game).
- **Player profiles**: records, private notes, sessions (joins/leaves), BOLOs, linked Discord account and its cases.
- **Active punishments**, **staff moderation records** and the existing Discord cases and member reports.
- Discord: `/ingame warn | kick | ban | tempban | unban | note | lookup | players`.

### 👁️ BOLO board
- Priorities (low → critical), types (player, person, vehicle, other), linked Roblox player, notes/updates, search,
  filters, pagination, close with reason, reopen, full history and the staff member who created it.
- Authorized staff are notified about new BOLOs, and when a player with an active BOLO **joins the server**.
  A BOLO is information only: it never bans or kicks anyone.

### 👥 Staff management
- **Staff overview**: on shift / available / on leave / inactive, hours (7 and 30 days), shifts, moderation actions.
- **Shifts** page with a live timer, start/end, who's on shift now, leaderboard and history. Duplicate shifts are
  impossible (checked in the database) and shifts left running end automatically after the configured limit.
- **Leave (LOA)**: request leave and cancel it from the dashboard; reviewers approve or deny with one click.

### 📰 Activity & overview
- **Activity feed**: player joins/leaves, moderation, shifts, BOLOs, sessions, applications, verification and admin
  actions — recorded even when that log category doesn't post to Discord — with filters, search, timestamps and
  pagination. You only see categories your permissions allow.
- Overview adds players in-game, in-game staff, active BOLOs, unread notifications, a 14-day activity trend, my shift,
  and Discord / ER:LC / database / dashboard API health.

### 🔐 Security & reliability
- Every new route is permission-checked on the server, scoped to one server and audit-logged; in-game commands are
  validated (single line, Roblox username rules) so nothing can be injected into a command.
- 17 new automated tests (permissions, unauthorized access, persistence, join/leave detection, BOLO alerts, temp-ban
  expiry, sync-loop fallback, server isolation).

## ⚡ No-bio verification (2026-11-27)
- **Verify** now works like Bloxlink/Melonly: members already verified with **Bloxlink** or **RoVer** are verified in
  one click (and automatically when they join). Add the server API keys on **Verification → Settings**, with a
  **Test** button.
- No Roblox OAuth app? **Verify** sends members to Bloxlink/RoVer (official Roblox sign-in) and an **I'm done** button checks them.
- Otherwise members get a big **Sign in with Roblox** button. The profile code is only a backup and can be turned off.
- Keys can go straight in `.env` (`ROVER_API_KEY`, `BLOXLINK_API_KEY`); no dashboard step needed.
- Guide: **docs/ROBLOX_VERIFICATION.md**.

## 🌐 Dashboard on Netlify (2026-11-27)
- The web dashboard can now be hosted on **Netlify** (`netlify.toml` + an edge function that forwards sign-in and data
  requests to the bot through a tunnel). One address for staff, same sign-in, permissions and live updates.
- New `DASHBOARD_PROXY_SECRET`: when set, the bot only answers dashboard requests that came through your Netlify site.
- Live updates fall back to refreshing every 20 seconds if a host cuts the connection.
- Guide: **docs/NETLIFY.md**.

## 🖥️ Hive Dispatch | ERLC — Command Center Update · v4.0.0 (2026-11-27)

The biggest update yet: Hive Dispatch grows from a dispatch bot into a full ER:LC community platform with a web
dashboard. **Everything from v3 keeps working** (settings, panels, incidents, units, keys and commands). New database
tables are added automatically on first start.

> Setup: add `DISCORD_CLIENT_SECRET` (and a redirect) for the dashboard — see **docs/DASHBOARD.md**.
> Roblox verification works with no setup — see **docs/ROBLOX_VERIFICATION.md**.
> Give the bot **Manage Roles, Manage Nicknames, Moderate Members, Kick Members, Ban Members** for the new features.

### 🖥️ Web dashboard (served by the bot itself)
- Sign in with Discord; you only see servers and sections your roles allow, checked on the server for every request.
- **Dashboard** with a status band and panels you can choose and reorder; **Analytics** (today → 90 days or custom,
  12 metrics from recorded data only); live **Activity feed**.
- **Dispatch center**: live incidents (priority-coloured), create/edit incidents, assign/clear units, notes,
  priorities, custom incident statuses, unit status changes, backups, BOLOs. Updates arrive live.
- Incident history, units, dispatch settings (dispatcher behaviour, departments, unit statuses, incident statuses).
- Members, verification, applications (review + drag-free form builder), sessions, staff, shifts, leave requests,
  moderation, automations, scheduled messages, log viewer with CSV export, audit log, log routing, embed builder with
  live preview, welcome/leave messages, announcements, slash command list, appearance, AI providers (write-only keys),
  dispatcher personality, AI usage, channels, ER:LC key, permissions matrix, notifications, integration status, sessions.
- Notifications bell, **Ask Hive**, light/dark mode, searchable collapsible navigation, mobile layout
  (tables become cards), keyboard accessible, reduced-motion aware. A red/blue light bar pulses during critical incidents.
- Security: HttpOnly hashed sessions, CSRF tokens + origin checks, strict CSP, rate limits, write-only secrets,
  per-server isolation, audit logging.

### ✅ Roblox verification
- **Profile code** method (no setup): random word phrase in the Roblox *About* section, checked through the public
  Roblox Users API. **Sign in with Roblox** (official OAuth 2.0 + PKCE) optional.
- Verified/unverified roles, nickname formats, minimum account age, banned-account check, DM on success, persistent
  **Verify** panel, staff link/unlink/sync/lookup, full verification history and logs. One Roblox account per member per server.

### 👥 Staff, shifts & sessions
- Staff directory and profiles, rank ladder with automatic rank roles, promote/demote, departments, confidential notes,
  history, leave requests with approval (leave starts/ends on its dates), inactivity alerts.
- Shifts with types, notes, on-duty role, auto-close after N hours, leaderboard.
- Sessions: schedule, announce (with Join/Leave buttons), reminders with role ping and DMs, participants.

### 📝 Applications
- Custom forms with 6 answer types (short, long, multiple choice, dropdown, yes/no, required confirmation), up to
  25 questions, role restrictions, cooldowns, require-verification, approval role, review channel.
- 7 ready-made templates (Staff, Police, Sheriff, Fire, EMS, Dispatch, Civilian) that start closed.
- Review workflow: under review, request more information (applicant answers with `/application respond`), approve,
  deny, archive, internal notes, DM results. `/apply` is a step-by-step wizard in Discord.

### 🛡️ Moderation
- `/warn`, `/timeout`, `/kick`, `/ban` (even users who left), `/unban`, `/history`, `/case view|revoke|edit`,
  `/report-member`. Numbered cases with evidence, outcome and source.
- Role-hierarchy checks, confirmation for kicks/bans, DM before the action, appeal info, automatic escalation after N warnings.
- A failed Discord action is stored as a **failed** case with the reason — never shown as a success.

### ⚙️ Automation, notifications, embeds
- Event automations (18 triggers, 7 actions, conditions, placeholders, templates) with duplicate protection,
  loop protection and visible failures. Scheduled (repeating) messages.
- Central notifications with per-permission visibility, read/unread state, dedupe and optional Discord channels.
- Embed templates with Discord's limits enforced, link buttons, 8 presets; welcome/leave messages with auto-roles.

### 🧠 Hive Assistant (`/ask` and "Ask Hive")
- Recognises intents in any phrasing ("show active calls", "are there any incidents right now?", "who's on shift?",
  "start my shift", "am I verified?") and answers from live data in under a millisecond — no AI request.
- Respects the asker's permissions; actions (close incident, start/end shift) always ask for confirmation.
- Only conversational questions go to the AI, grounded in the real situation and told never to invent facts.

### 📋 Logging
- 13 new log categories: member joins/leaves, role changes, verification, moderation, applications, staff, shifts,
  sessions, automations, commands, security, dashboard, system errors (noisy ones start off).
- `/logs toggle|route|view` use autocomplete now (there are more than 25 categories); `/logs settings` has two menus.

### 🧩 Other
- New permission groups: Management, Moderator, Department Leader, Staff Member (plus ~35 new permissions).
- New commands: `/verify`, `/verification`, `/profile`, `/member`, `/staff`, `/shift`, `/session`, `/apply`,
  `/application`, `/warn`, `/timeout`, `/kick`, `/ban`, `/unban`, `/history`, `/case`, `/report-member`, `/ask`,
  `/server-info`, `/bot-info`, `/announcement`, `/dashboard web` (67 top-level commands in total).
- Command usage tracking, member directory mirror, incident dispatcher + custom status fields.
- Tests: 46 new tests for the platform services and dashboard API (permissions, server isolation, honest failures).

## 🔒 Close all incidents (2026-11-26)
- **New `/incident-close-all`.** Closes every active incident at once (asks for confirmation, needs the same
  permission as `/incident-close`). Assigned units are cleared and all queued radio traffic for those calls
  (repeats, 911 reads, escalations) is cancelled, so the dispatcher stops repeating old calls. Calls still listed
  in-game are not re-opened. An optional `reason` is saved in each incident's history.

## 🎙️ Busy voice channel fix (2026-11-25)
- **Dispatch keeps answering in crowded calls.** Speech-to-text used to handle every clip from everyone in one line,
  so with many people talking, officers' "Dispatch, …" clips waited too long and were silently dropped.
  - Registered officers are now transcribed before everyone else.
  - One person talking non-stop can only have 3 clips waiting, so they can't block the channel.
  - Chatter is screened on its first 2.5 s only (the wake word is at the start), so the backlog clears faster.
  - Bigger queue (60 clips) and a slightly longer wait before a clip counts as outdated (10 s).
- **Talking over the dispatcher works.** Listening no longer switches off while the dispatcher speaks (in a busy
  channel it is speaking a lot). The *Half-duplex (echo guard)* setting now only ignores clips that repeat what the
  dispatcher just said.
- **Faster replies.** Repeated dispatcher lines are cached and start playing instantly; the dispatcher voice is
  loaded at startup instead of on the first reply; end of a transmission is detected sooner (0.5 s of silence);
  the fast speech pass skips an extra voice-detection step; a quiet channel never needs two passes per command.
- **Fastest replies yet.** Replies are rendered with the radio effect in memory and played directly, so no FFmpeg
  program has to start for every reply; finished transmissions are cached, so repeated lines play instantly.
  End of a transmission is detected after 0.4 s of silence, and speech-to-text uses more CPU cores.
- **Talk like a real radio.** Say "Dispatch" and pause - the next thing you say is taken as the command (no second
  "Dispatch" needed). If you say nothing more, dispatch answers "*callsign*, go ahead."
- **Clearer diagnostics.** `/voice diagnose` and the Voice panel show the speech queue: heard, answered, ignored
  (no wake word), dropped (too busy), echo ignored and the last thing heard.
- **Listening can't silently die** from one bad voice packet any more (busy calls produce more of them).

## 🦃 Hive Dispatch | ERLC — Thanksgiving Update · v3.0.0 (2026-11-26)

A major upgrade focused on speed, understanding, free AI, professional logging and a realistic dispatch experience.
Everything that worked before still works: existing settings, panels, incidents, units, keys and commands are kept.

### ⚡ Speed
- New **local natural-language engine**: reports and officer traffic are understood in well under a millisecond, with
  no AI request at all. AI is only consulted when the local engine cannot interpret a message.
- New calls are announced immediately from the instant local assessment; the AI assessment runs in the background.
- Response cache for repeated AI requests; per-guild settings and encrypted keys are cached in memory.
- New database indexes (incidents, assignments, AI usage, logs).
- Each request is handled independently: 40 simultaneous callers are processed in a few hundred milliseconds.
- Fixed a slow memory leak: secret redaction patterns were added again every time a stored key was read.

### 🧠 Smarter dispatch recognition
- Word-order independent: *“We have a vehicle crash at the bank”*, *“At the bank there's a crash involving a vehicle”*,
  *“Vehicle accident, bank location”*, *“Send police to the bank, there's been an accident”* and
  *“Need EMS at the bank for a crash”* are all understood as the same incident.
- Synonyms, informal language, common misspellings (*acident, colision, ambulence, jewlery…*), abbreviations
  (*mva, gsw, pd, ems, veh, @, p214*) and incident 10-codes (*10-50, 10-71, 10-80…*).
- Location extraction (*“at the bank”*, *“bank location”*, *“the old warehouse on 5th street”*, *“postal 214”*).
- Department requests (*“send police”*, *“need EMS”*) and injuries automatically add EMS and raise the priority.
- **Follow-up questions**: *“there's a fire!”* → *“What is the location?”* → the next answer completes the call.
- **Duplicate protection**: a report matching an active incident (same kind of call, same place) is merged into it.
- Officer requests in any order: *“available show me”*, *“me attach incident 104 to”*.
- Server-specific incident categories (`/settings category-add`).
- New plain-language **`#dispatch` channel**; `/dispatch ask` now also accepts emergency reports.

### 🤖 Free AI provider system (15 providers)
- Groq, Cerebras, Google Gemini, **OpenRouter**, Mistral, SambaNova, NVIDIA NIM, GitHub Models, Cloudflare Workers AI,
  Cohere, Hugging Face, Ollama, Together AI, DeepSeek and any custom OpenAI-compatible endpoint.
- Honest cost labels: 🟢 free tier · 🟡 small credits / trial · 🔴 paid · 🖥️ local. Paid services are never called free.
- Per-server API keys entered privately in Discord (`/ai-provider key`), encrypted, never displayed or logged.
- **Automatic mode**, preferred provider, manual order, per-provider models (`/ai-model`), automatic failover
  (`/ai-failover`), live connection status and the currently active provider (`/ai-status`). No restart needed.
- Retired models are replaced automatically; HTML/odd provider errors can no longer break a request.

### 🖥️ Optional dashboards
- `/setup run` presets: **Dispatch Only**, **Dispatch + Logs**, **Full Dispatch System**, **Custom**.
- `/dashboard status|enable|disable|preset`. Servers set up before this update keep all their panels.

### 📋 Professional logging
- 14 event types: 911 calls, incidents, AI responses, unit assignments, status changes, backup requests, priority changes,
  BOLOs, closures, failed dispatch requests, administrative changes, AI provider failures, radio traffic, ER:LC connection.
- Choose an existing channel or auto-create a private `#hive-logs`; enable/disable each type; route types to their own channels.
- Every record is stored, so `/logs view` works even without a log channel.
- All dispatch messages and logs are clean, colour-coded embeds with timestamps and the *Hive Dispatch | ERLC* footer.

### 🎙️ Realistic dispatch
- Varied, professional radio phrasing that never repeats the same sentence back-to-back, built only from real incident facts.
- Response styles: professional, concise, detailed. Optional agency name on the radio.
- *“911 CALL RECEIVED”* cards with incident, location, priority, status and the dispatcher's broadcast.

### 🚓 Units
- New default statuses **Busy (10-6)** and **Returning to Station (10-19)**, added once to existing servers (if you
  delete them they stay deleted). New *specialized* department type (SWAT, K9, air…).
- `/unit-register`, `/unit-status`, `/unit-assign` (with reassignment), `/unit-unassign`, `/unit-list`, `/available-units`.
- Optional callsign rules (`/settings callsign-format`).

### ⚙️ Commands & customization
- New: `/incident-view` `/incident-update` `/incident-close` `/priority` `/broadcast` `/unit-*` `/available-units`
  `/settings …` `/dashboard …` `/logs …` `/departments …` `/permissions …` `/reset-settings` `/ai-status`
  `/ai-provider …` `/ai-test` `/ai-model` `/ai-failover` `/about` `/statistics` `/ping` `/version`, and a new `/help`.
- Autocomplete, dropdowns, buttons and confirmation prompts; permissions enforced everywhere.
- Per-server: response style, agency name, dispatch channel, follow-ups, duplicate window, approval threshold, embed
  accent/compact/footer note, callsign rule, incident categories, departments, statuses, permissions, logging, dashboards.

### 📊 Statistics
- `/statistics`: 911 calls, incidents, open/closed, average time to first unit (24 h and all-time), units available/assigned,
  incidents by priority and by department. Category details are only shown to authorised staff.

### 🎮 ER:LC & 🔐 security
- ER:LC connection changes are logged; error messages point to `/settings erlc-key`; status shown in `/settings view`.
- The bot never pings anyone unless a message explicitly allows a role mention.
- Anything that looks like an API key is redacted from Discord messages, logs and stored errors.

### Limitations (and what was done instead)
- **In-game robberies, pursuits, shootings** are not exposed by the official ER:LC API, so they can never be marked
  verified. Reports from Discord are labelled **UNVERIFIED**; only API calls are verified.
- **Under one second**: local recognition answers in milliseconds. When a message genuinely needs AI, the reply time is
  the provider's network latency (usually 0.3–2 s), so the AI step runs in the background wherever possible.
- **In-game 911 calls are not merged** with each other: each one is a separate record in the ER:LC API. Duplicate merging
  applies to reports typed in Discord.
- **Priority levels** stay the five standard levels (Low → Critical) so every server's data stays comparable. Servers can
  set the supervisor-approval threshold and per-category priorities instead of renaming levels.
- **Ollama / custom endpoint URLs** can only be set in `.env` by the bot owner. Allowing any Discord admin to point the bot
  at an arbitrary URL would let them make the host PC send requests into its own network.
- The `#dispatch` channel needs Discord's **Message Content Intent** enabled in the Developer Portal.
- Free-tier limits are set by each provider and change often; the numbers shown were checked in November 2026.

Developed by Drone Hive Studios | Developer @ndrone40
