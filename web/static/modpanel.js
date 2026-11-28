/* Hive Dispatch | ER:LC — Moderator Panel (v6.0) and the public join-code / ban-appeal pages.
 * Every request goes to /api/g/<id>/mp/... — the only routes Moderator-Panel-only staff can reach. */
"use strict";

const MP_ACT = { warn: "Warning", timeout: "Timeout", kick: "Kick", ban: "Ban", unban: "Unban", note: "Note" };
const GAME_ACT = { warn: "In-game warning", kick: "Kick from server", ban: "Ban from server", tempban: "Temporary ban", unban: "Unban", note: "Note" };
const MP_NEED = { warn: "mod.warn", note: "mod.warn", timeout: "mod.timeout", kick: "mod.kick", ban: "mod.ban", unban: "mod.ban" };
const GAME_NEED = { warn: "erlc.moderate", note: "erlc.moderate", kick: "erlc.moderate", ban: "erlc.ban", tempban: "erlc.ban", unban: "erlc.ban" };
const actPill = (a) => pill((MP_ACT[a] || GAME_ACT[a] || a), { ban: "bad", tempban: "bad", kick: "warn", timeout: "warn", warn: "warn", unban: "ok", note: "off" }[a] || "info");

function mpMemberPicker() {
  // Member search through the Moderator Panel's own route (works without dashboard access).
  const list = h("datalist", { id: "mpm" + Math.random().toString(36).slice(2) });
  const inp = h("input", { type: "text", list: list.id, placeholder: "Search members or paste a user ID", autocomplete: "off" });
  inp.addEventListener("input", debounce(async () => {
    if (inp.value.length < 2 || idOf(inp.value)) return;
    try { const d = await api(`/mp/members?q=${encodeURIComponent(inp.value)}`); clear(list, d.items.map((m) => h("option", { value: `${m.display_name || m.username} (${m.user_id})` }, m.roblox_username ? `Roblox: ${m.roblox_username}` : ""))); }
    catch { /* convenience only */ }
  }, 250));
  const wrap = h("span", { class: "picker" }, inp, list);
  wrap.getValue = () => idOf(inp.value);
  return wrap;
}
function mpPlayerPicker(value = "") {
  const list = h("datalist", { id: "mpp" + Math.random().toString(36).slice(2) });
  const inp = h("input", { type: "text", list: list.id, placeholder: "Roblox username or user ID", value, autocomplete: "off", maxlength: 40 });
  inp.addEventListener("input", debounce(async () => {
    if (!can("erlc.view") || inp.value.length < 2) return;
    try { const d = await api(`/mp/players?q=${encodeURIComponent(inp.value)}`); clear(list, d.items.slice(0, 12).map((p) => h("option", { value: p.username }, p.online ? "In-game now" : `Roblox ${p.roblox_id}`))); }
    catch { /* convenience only */ }
  }, 250));
  const wrap = h("span", { class: "picker" }, inp, list);
  wrap.getValue = () => inp.value.trim();
  return wrap;
}

// ---------------------------------------------------------------------------- action form (Discord or in-game)
function mpActionForm(scope, pre = {}, done) {
  const ACTS = scope === "discord" ? MP_ACT : GAME_ACT, NEED = scope === "discord" ? MP_NEED : GAME_NEED;
  const allowed = Object.keys(ACTS).filter((a) => can(NEED[a]));
  if (!allowed.length) return callout("Your permissions don't include any actions of this kind.", "info", "lock");
  const target = scope === "discord" ? mpMemberPicker() : mpPlayerPicker(pre.player || "");
  const action = sel(Object.fromEntries(allowed.map((a) => [a, ACTS[a]])), pre.action && allowed.includes(pre.action) ? pre.action : allowed[0]);
  const reason = h("textarea", { rows: 3, maxlength: 500, placeholder: "What happened? This is saved on the record." });
  const duration = h("input", { type: "text", placeholder: scope === "discord" ? "10m, 1h, 1d (max 28d)" : "12h, 3d, 2w" });
  const evidence = h("input", { type: "text", maxlength: 500, placeholder: "Clip or screenshot links (optional)" });
  const execute = h("input", { type: "checkbox", checked: true });
  const durWrap = h("label", { class: "field half" }, h("span", null, "Duration"), duration);
  const exeWrap = scope === "ingame" ? h("label", { class: "check" }, execute, h("span", { class: "switch" }), h("span", null, "Also carry it out in-game", h("small", null, "Sends the matching command (:pm, :kick, :ban, :unban) through the ER:LC API. The result is saved on the record."))) : null;
  const sync = () => { durWrap.style.display = ["timeout", "tempban"].includes(action.value) ? "" : "none"; if (exeWrap) exeWrap.style.display = action.value === "note" ? "none" : ""; };
  action.addEventListener("change", sync);
  const presets = (S.meta.presets || []).filter((p) => p.scope === scope && allowed.includes(p.action));
  const presetRow = presets.length ? h("div", { class: "chips preset-chips" }, h("small", { class: "muted" }, "Presets:"), presets.map((p) => h("button", { class: "chip", type: "button", onclick: () => {
    action.value = p.action; reason.value = p.reason; duration.value = p.duration || ""; sync(); } }, p.name))) : null;
  const submit = h("button", { class: "btn primary", type: "button" }, icon("gavel"), "Submit");
  submit.addEventListener("click", async () => {
    const a = action.value, who_ = target.getValue();
    if (!who_) return toast(scope === "discord" ? "Pick a member first." : "Enter a Roblox username first.", true);
    const heavy = ["kick", "ban", "tempban"].includes(a);
    if (heavy && !(await confirmDialog(`${ACTS[a]}?`, `${ACTS[a]} ${scope === "discord" ? "this member" : who_}. This is recorded and can't be undone from here (except by revoking).`, ACTS[a]))) return;
    const body = scope === "discord" ? { action: a, user_id: who_, reason: reason.value, duration: duration.value, evidence: evidence.value, confirm: heavy }
      : { action: a, player: who_, reason: reason.value, duration: duration.value, evidence: evidence.value, execute: execute.checked, confirm: heavy };
    submit.disabled = true; submit.classList.add("busy");
    try {
      const r = await api(scope === "discord" ? "/mp/cases" : "/mp/records", { method: "POST", body });
      const extra = scope === "ingame" && r.in_game === "failed" ? ` — in-game: ${r.in_game_detail}` : "";
      toast(`${ACTS[a]} recorded as #${r.number}${extra}`, !!extra);
      reason.value = ""; evidence.value = ""; done && done(r);
    } catch (e) { toast(e.message, true); } finally { submit.disabled = false; submit.classList.remove("busy"); }
  });
  sync();
  return h("div", { class: "form" }, h("label", { class: "field" }, h("span", null, scope === "discord" ? "Member" : "Roblox player"), target),
    h("label", { class: "field half" }, h("span", null, "Action"), action), durWrap, presetRow, h("label", { class: "field" }, h("span", null, "Reason"), reason),
    h("label", { class: "field" }, h("span", null, "Evidence"), evidence), exeWrap, h("div", { class: "form-actions" }, submit));
}

// ---------------------------------------------------------------------------- pages
page("mp", "Overview", async (el) => {
  const d = await api("/mp/overview");
  const st = d.stats;
  const recent = [...(st?.recent?.discord || []).map((r) => ({ ...r, scope: "Discord" })), ...(st?.recent?.in_game || []).map((r) => ({ ...r, scope: "In-game" }))]
    .sort((a, b) => (b.created_at || "").localeCompare(a.created_at || "")).slice(0, 10);
  clear(el, head(`Welcome, ${S.meta.user.name}`, "Your moderation tools for this server."),
    h("div", { class: "stats" },
      stat({ label: "My actions today", value: fmtNum(d.my_actions_today), ico: "gavel", tone: "t-accent" }),
      stat({ label: "Staff on shift", value: fmtNum(d.on_shift), ico: "clock", tone: "t-good", onClick: can("shift.self") ? () => go("mp/shift") : null }),
      d.players !== null ? stat({ label: "Players in-game", value: fmtNum(d.players), sub: `${fmtNum(d.staff_in_game)} in-game staff`, ico: "gamepad", onClick: () => go("mp/live") }) : null,
      d.open_reports !== null ? stat({ label: "Open reports", value: fmtNum(d.open_reports), ico: "alert", tone: d.open_reports ? "t-warn" : "", onClick: () => go("mp/reports") }) : null,
      d.open_appeals !== null ? stat({ label: "Open appeals", value: fmtNum(d.open_appeals), ico: "scale", tone: d.open_appeals ? "t-warn" : "", onClick: () => go("mp/appeals") }) : null),
    h("div", { class: "grid", style: "margin-top:18px" },
      h("div", { class: "col-7" }, card({ title: "Recent actions", icon: "activity", flush: true, body: table([{ label: "#", render: (r) => h("b", { class: "num" }, `#${r.number}`) }, { label: "Where", key: "scope" },
        { label: "Action", render: (r) => actPill(r.action) }, { label: "Target", render: (r) => r.roblox_username || r.target_name || r.target_id }, { label: "Reason", render: (r) => h("span", { class: "clip" }, r.reason) },
        { label: "When", render: (r) => when(r.created_at) }], recent, { empty: emptyState("No actions yet", "Moderation actions show up here.", null, "gavel") }) })),
      h("div", { class: "col-5" }, can("shift.self") ? card({ title: "My shift", icon: "clock", body: d.my_shift ? h("div", null, h("p", null, "On shift for ", ticker(d.my_shift.started_at), ` · ${d.my_shift.shift_type}`),
        h("button", { class: "btn danger", onclick: () => act(() => api("/mp/shift/end", { method: "POST", body: {} }), "Shift ended.").then(() => renderPage(S.path)) }, icon("stop"), "End shift"))
        : h("div", null, h("p", { class: "muted" }, "You're off shift."), h("a", { class: "btn primary", href: `#/g/${S.gid}/mp/shift` }, icon("play"), "Start a shift")) }) : null,
        card({ title: "Quick actions", icon: "zap", body: h("div", { class: "quick" }, [["mp/moderate", "gavel", "Moderate someone"], ["mp/lookup", "search", "Look someone up"],
          can("erlc.view") ? ["mp/live", "server", "Live server"] : null, can("mod.view") ? ["mp/logs", "logs", "Moderation log"] : null].filter(Boolean)
          .map(([p, i, t]) => h("a", { class: "quick-item", href: `#/g/${S.gid}/${p}` }, icon(i), h("span", null, t)))) }))));
});

page("mp/moderate", "Moderate", async (el, args) => {
  let tab = args[0] === "ingame" || !canAny("mod.warn", "mod.timeout", "mod.kick", "mod.ban") ? "ingame" : "discord";
  const box = h("div");
  const draw = () => swap(box, mpActionForm(tab, {}, () => {}));
  const items = [];
  if (canAny("mod.warn", "mod.timeout", "mod.kick", "mod.ban")) items.push(["discord", "Discord member"]);
  if (canAny("erlc.moderate", "erlc.ban")) items.push(["ingame", "In-game player"]);
  clear(el, head("Moderate", "Warn, time out, kick or ban. Every action is recorded with your name and checked against your permissions."),
    h("div", { class: "grid" }, h("div", { class: "col-8" }, card({ body: h("div", null, items.length > 1 ? tabs(items, tab, (k) => { tab = k; draw(); }) : null, box) })),
      h("div", { class: "col-4" }, card({ title: "Tips", icon: "info", body: h("ul", { class: "plain-list" }, h("li", null, "Pick a preset to fill in a consistent reason."),
        h("li", null, "You can't moderate someone whose highest role is the same as or above yours."), h("li", null, "In-game actions need at least one player in the private server."),
        can("mod.view") ? h("li", null, "See everything that happened in ", link("mp/logs", "the moderation log"), ".") : null) }))));
  draw();
});

async function mpMemberModal(uid) {
  const p = await api(`/mp/members/${uid}`);
  const m = p.member;
  modal({ title: m.display_name || m.username || uid, wide: true, body: h("div", null,
    h("div", { class: "profile-head" }, avatar(m.display_name || m.username, m.avatar_url, "lg"), h("div", null, h("b", null, m.display_name || m.username), h("div", { class: "muted small" }, `@${m.username || "?"} · ${uid}`),
      p.roblox ? h("div", { class: "small" }, "Roblox: ", h("b", null, p.roblox.roblox_username)) : h("div", { class: "small muted" }, "Not verified with Roblox"))),
    h("h3", null, "Moderation history"), table([{ label: "#", render: (c) => `#${c.number}` }, { label: "Action", render: (c) => actPill(c.action) }, { label: "Reason", key: "reason" },
      { label: "Status", render: (c) => pill(c.status, c.status === "active" ? "warn" : "off") }, { label: "When", render: (c) => when(c.created_at) }], p.cases || [], { empty: emptyState("Clean record", null, null, "checkCircle") }),
    p.notes ? [h("h3", null, "Staff notes"), p.notes.length ? h("ul", { class: "notes" }, p.notes.map((n) => h("li", null, n.note, h("small", { class: "muted" }, " · ", when(n.created_at))))) : h("p", { class: "muted" }, "No notes.")] : null),
    actions: [{ label: "Close", ghost: true }, canAny("mod.warn", "mod.ban") ? { label: "Moderate", primary: true, icon: "gavel", onClick: () => go("mp/moderate") } : null].filter(Boolean) });
}
async function mpPlayerModal(key) {
  const p = await api(`/mp/player/${encodeURIComponent(key)}`);
  const noteBox = h("textarea", { rows: 2, maxlength: 1000, placeholder: "Add a private staff note about this player" });
  modal({ title: p.player?.username || key, wide: true, body: h("div", null,
    h("dl", { class: "facts" }, h("dt", null, "Roblox ID"), h("dd", null, p.player?.roblox_id ? h("code", null, p.player.roblox_id) : "—"), h("dt", null, "Online"), h("dd", null, yes(p.player?.online, "In-game", "Offline")),
      h("dt", null, "Sessions"), h("dd", null, fmtNum(p.player?.sessions)), h("dt", null, "Linked Discord"), h("dd", null, p.discord ? p.discord.name : "—")),
    h("h3", null, "In-game records"), table([{ label: "#", render: (r) => `#${r.number}` }, { label: "Action", render: (r) => actPill(r.action) }, { label: "Reason", key: "reason" },
      { label: "By", render: (r) => r.moderator?.name || r.moderator_id }, { label: "When", render: (r) => when(r.created_at) }], p.records, { empty: emptyState("No records", null, null, "checkCircle") }),
    h("h3", null, "Staff notes"), (p.notes || []).length ? h("ul", { class: "notes" }, p.notes.map((n) => h("li", null, n.note, h("small", { class: "muted" }, ` · ${n.author?.name || ""} `, when(n.created_at))))) : h("p", { class: "muted" }, "No notes."),
    p.can?.["erlc.moderate"] ? h("div", { class: "ask" }, noteBox, h("button", { class: "btn", onclick: async () => { if (!noteBox.value.trim()) return; await act(() => api(`/mp/player/${encodeURIComponent(key)}/notes`, { method: "POST", body: { note: noteBox.value } }), "Note added."); noteBox.value = ""; } }, "Add note")) : null),
    actions: [{ label: "Close", ghost: true }] });
}

page("mp/lookup", "Player & member lookup", async (el) => {
  const out = h("div");
  const run = async (q) => {
    if (q.trim().length < 2) return swap(out, emptyState("Search for someone", "Type a Discord name, a user ID or a Roblox username.", null, "search"));
    swap(out, skeleton("rows"));
    const [m, p] = await Promise.all([can("mod.view") ? api(`/mp/members?q=${encodeURIComponent(q)}`).catch(() => ({ items: [] })) : { items: [] },
      can("erlc.view") ? api(`/mp/players?q=${encodeURIComponent(q)}`).catch(() => ({ items: [] })) : { items: [] }]);
    swap(out, h("div", { class: "grid" },
      can("mod.view") ? h("div", { class: "col-6" }, card({ title: "Discord members", icon: "users", flush: true, body: table([{ label: "Member", render: (x) => who(x.user_id, x.display_name || x.username, x.avatar_url) },
        { label: "Roblox", key: "roblox_username" }, { label: "", render: (x) => x.left_at ? pill("Left", "off") : null }], m.items, { onRow: (x) => mpMemberModal(x.user_id), empty: emptyState("No members found", null, null, "users") }) })) : null,
      can("erlc.view") ? h("div", { class: "col-6" }, card({ title: "ER:LC players", icon: "gamepad", flush: true, body: table([{ label: "Player", render: (x) => h("span", { class: "row" }, h("b", null, x.username), x.online ? pill("In-game", "ok") : null) },
        { label: "Roblox ID", render: (x) => h("code", null, x.roblox_id) }, { label: "Last seen", render: (x) => when(x.last_seen) }], p.items, { onRow: (x) => mpPlayerModal(x.roblox_id || x.username), empty: emptyState("No players found", "Players appear after they've joined your server while Hive Dispatch was watching.", null, "gamepad") }) })) : null));
  };
  clear(el, head("Player & member lookup", "Moderation history, notes and linked accounts in one place."), card({ body: h("div", null, searchBox("Discord name, user ID or Roblox username", run), out) }));
  run("");
});

function mpListPage(path, title, desc, endpoint, cols, opts = {}) {
  page(path, title, async (el) => {
    const q = { q: "", page: 1, ...(opts.query || {}) };
    const out = h("div");
    const load = async () => {
      try {
        const d = await api(`${endpoint}?${new URLSearchParams(q)}`);
        swap(out, table(cols, d.items, { onRow: opts.onRow, empty: emptyState(opts.empty || "Nothing here yet", null, null, opts.icon || "list") }), pager(d, (p) => { q.page = p; load(); }));
      } catch (e) { swap(out, errorBox(e)); }
    };
    clear(el, head(title, desc), card({ body: h("div", null, opts.filters ? opts.filters(q, load) : null, opts.search === false ? null : searchBox("Search", (v) => { q.q = v; q.page = 1; load(); }), out) }));
    load();
    S.refresh = load;
  });
}
mpListPage("mp/cases", "Discord cases", "Every Discord moderation action, newest first.", "/mp/cases",
  [{ label: "#", render: (c) => h("b", { class: "num" }, `#${c.number}`) }, { label: "Action", render: (c) => actPill(c.action) }, { label: "Member", render: (c) => c.target_name || c.target_id },
   { label: "Reason", render: (c) => h("span", { class: "clip" }, c.reason) }, { label: "Status", render: (c) => pill(c.status, c.status === "active" ? "warn" : "off") }, { label: "When", render: (c) => when(c.created_at) },
   { label: "", cls: "actions", render: (c) => c.status === "active" && can("mod.timeout") && ["timeout", "ban", "warn"].includes(c.action) ? h("button", { class: "btn sm ghost", onclick: async () => {
     if (await confirmDialog(`Revoke case #${c.number}?`, c.action === "ban" ? "This unbans the member." : c.action === "timeout" ? "This removes the timeout." : "The warning stops counting.", "Revoke")) { await act(() => api(`/mp/cases/${c.number}/revoke`, { method: "POST", body: { reason: "Revoked from the Moderator Panel" } }), "Revoked."); S.refresh && S.refresh(); } } }, "Revoke") : null }],
  { icon: "message", onRow: (c) => mpMemberModal(c.target_id) });
mpListPage("mp/records", "In-game records", "Warnings, kicks and bans against Roblox players.", "/mp/records",
  [{ label: "#", render: (r) => h("b", { class: "num" }, `#${r.number}`) }, { label: "Action", render: (r) => actPill(r.action) }, { label: "Player", render: (r) => r.roblox_username },
   { label: "Reason", render: (r) => h("span", { class: "clip" }, r.reason) }, { label: "In-game", render: (r) => r.in_game === "sent" ? pill("Sent", "ok") : r.in_game === "failed" ? pill("Failed", "bad") : pill("Not sent", "off") },
   { label: "Status", render: (r) => pill(r.status, r.status === "active" ? "warn" : "off") }, { label: "When", render: (r) => when(r.created_at) }],
  { icon: "gavel", onRow: (r) => mpPlayerModal(r.roblox_id || r.roblox_username) });
mpListPage("mp/logs", "Moderation log", "Everything moderation-related that happened, from Discord and in-game.", "/mp/logs",
  [{ label: "When", render: (i) => when(i.at) }, { label: "What", render: (i) => h("b", null, i.title) }, { label: "Details", render: (i) => h("span", { class: "clip" }, i.body) }, { label: "By", render: (i) => i.actor ? who(i.actor_id, i.actor.name, i.actor.avatar) : null }],
  { icon: "logs" });

page("mp/active", "Active punishments", async (el) => {
  const d = await api("/mp/active");
  const rows = [...(d.discord || []).map((x) => ({ ...x, scope: "Discord" })), ...(d.in_game || []).map((x) => ({ ...x, scope: "In-game" }))];
  clear(el, head("Active punishments", "Timeouts, bans and temporary bans that are still in force."),
    card({ flush: true, body: table([{ label: "Where", key: "scope" }, { label: "Action", render: (r) => actPill(r.action) }, { label: "Who", render: (r) => r.roblox_username || r.target_name || r.target_id },
      { label: "Reason", render: (r) => h("span", { class: "clip" }, r.reason) }, { label: "Ends", render: (r) => r.expires_at ? when(r.expires_at) : "Permanent" }], rows, { empty: emptyState("Nothing active", null, null, "checkCircle") }) }));
});

page("mp/reports", "Member reports", async (el) => {
  const d = await api("/mp/reports");
  const resolve = (r, status) => async () => { await act(() => api(`/mp/reports/${r.number}`, { method: "POST", body: { status, resolution: status === "resolved" ? "Handled in the Moderator Panel" : "No action needed" } }), "Report updated."); renderPage(S.path); };
  clear(el, head("Member reports", "Reports members sent privately with /report-member."),
    card({ flush: true, body: table([{ label: "#", render: (r) => `#${r.number}` }, { label: "Reported", render: (r) => h("code", null, r.target_id) }, { label: "Reason", render: (r) => h("span", { class: "clip" }, r.reason) },
      { label: "When", render: (r) => when(r.created_at) }, { label: "", cls: "actions", render: (r) => r.status === "open" ? h("span", { class: "row" }, h("button", { class: "btn sm", onclick: resolve(r, "resolved") }, "Resolve"), h("button", { class: "btn sm ghost", onclick: resolve(r, "dismissed") }, "Dismiss")) : pill(r.status, "off") }],
    d.items, { empty: emptyState("No open reports", null, null, "checkCircle") }) }));
});

page("mp/appeals", "Ban appeals", async (el, args) => {
  let status = "open";
  const out = h("div");
  const open = async (n) => {
    const a = await api(`/mp/appeals/${n}`);
    const note = h("textarea", { rows: 2, maxlength: 1000, placeholder: "Note for the member (optional, sent in the decision DM)" });
    const decide = (decision) => async () => { await act(() => api(`/mp/appeals/${n}/decide`, { method: "POST", body: { decision, note: note.value } }), (r) => decision === "approved" ? `Approved — ${r.unban_result}` : "Appeal denied."); load(); };
    modal({ title: `Ban appeal #${a.number}`, wide: true, body: h("div", null, h("dl", { class: "facts" }, h("dt", null, "Member"), h("dd", null, `${a.username || ""} (${a.user_id})`), h("dt", null, "Ban reason"), h("dd", null, a.ban_reason || "—"),
      h("dt", null, "Submitted"), h("dd", null, when(a.created_at)), h("dt", null, "Status"), h("dd", null, pill(a.status, a.status === "open" ? "warn" : a.status === "approved" ? "ok" : "bad"))),
      a.answers.map((x) => h("div", { class: "qa" }, h("b", null, x.question), h("p", null, x.answer))),
      a.history?.length ? [h("h3", null, "Earlier cases"), table([{ label: "#", render: (c) => `#${c.number}` }, { label: "Action", render: (c) => actPill(c.action) }, { label: "Reason", key: "reason" }, { label: "When", render: (c) => when(c.created_at) }], a.history)] : null,
      a.status === "open" ? note : h("p", { class: "muted" }, a.decision_note || "", a.unban_result ? ` · ${a.unban_result}` : "")),
      actions: a.status === "open" ? [{ label: "Close", ghost: true }, { label: "Deny", danger: true, onClick: decide("denied") }, can("mod.ban") ? { label: "Approve & unban", primary: true, onClick: decide("approved") } : null].filter(Boolean) : [{ label: "Close" }] });
  };
  const load = async () => {
    try {
      const d = await api(`/mp/appeals?status=${status}`);
      swap(out, table([{ label: "#", render: (a) => `#${a.number}` }, { label: "Member", render: (a) => a.username || a.user_id }, { label: "Ban reason", render: (a) => h("span", { class: "clip" }, a.ban_reason) },
        { label: "Status", render: (a) => pill(a.status, a.status === "open" ? "warn" : a.status === "approved" ? "ok" : "bad") }, { label: "When", render: (a) => when(a.created_at) }], d.items,
        { onRow: (a) => open(a.number), empty: emptyState(status === "open" ? "No open appeals" : "Nothing here", "Banned members appeal on the website when appeals are switched on (dashboard → Moderation → Ban appeals).", null, "scale") }));
    } catch (e) { swap(out, errorBox(e)); }
  };
  clear(el, head("Ban appeals", "Review appeals from banned members. Approving unbans them through Discord."),
    card({ body: h("div", null, chips([["open", "Open"], ["approved", "Approved"], ["denied", "Denied"], ["all", "All"]], status, (k) => { status = k; load(); }), out) }));
  load(); S.refresh = load;
  if (args[0]) open(args[0]);
});

page("mp/live", "Live server", async (el) => {
  const d = await api("/mp/live");
  const live = d.live || {};
  const players = h("div");
  const draw = (q = "") => swap(players, table([{ label: "Player", render: (p) => h("span", { class: "row" }, h("b", null, p.name), p.staff ? pill(p.permission, "info") : null, p.bolo ? pill(`BOLO #${p.bolo.number}`, "bad") : null) },
    { label: "Team", key: "team" }, { label: "Callsign", key: "callsign" }, { label: "", cls: "actions", render: (p) => canAny("erlc.moderate", "erlc.ban") ? h("button", { class: "btn sm", onclick: () => mpPlayerModal(p.roblox_id || p.name) }, "Open") : null }],
    (live.players || []).filter((p) => !q || p.name.toLowerCase().includes(q.toLowerCase()) || (p.callsign || "").toLowerCase().includes(q.toLowerCase())),
    { empty: emptyState(d.connection?.status === "server_empty" ? "Your private server is empty" : "No live data yet", "Players appear here as soon as ER:LC reports them.", null, "gamepad") }));
  draw();
  clear(el, head("Live server", live.server ? `${live.server} — live from the official ER:LC API.` : "Live players from the official ER:LC API."),
    h("div", { class: "stats" }, stat({ label: "Players", value: `${fmtNum(live.current_players)}${live.max_players ? "/" + live.max_players : ""}`, ico: "users" }),
      stat({ label: "In-game staff", value: fmtNum((live.staff_online || []).length), ico: "shield" }), stat({ label: "Connection", value: d.connection?.status === "connected" ? "Live" : d.connection?.status === "server_empty" ? "Empty" : "—", ico: "signal", tone: d.connection?.status === "connected" ? "t-good" : "" })),
    h("div", { class: "grid", style: "margin-top:18px" }, h("div", { class: d.can_command ? "col-8" : "col-12" }, card({ title: "Players", icon: "gamepad", body: h("div", null, searchBox("Search players or callsigns", draw), players) })),
      d.can_command ? h("div", { class: "col-4" }, consoleCard(d, "/mp/erlc/command")) : null));
  S.refresh = async () => { try { const n = await api("/mp/live"); Object.assign(live, n.live || {}); draw(); } catch { /* keep last */ } };
});

page("mp/staff", "Staff activity", async (el) => {
  const d = await api("/mp/staff");
  clear(el, head("Staff activity", "Who's on shift, and moderation actions per staff member (last 30 days)."),
    h("div", { class: "grid" }, h("div", { class: "col-5" }, card({ title: "On shift now", icon: "clock", flush: true, body: table([{ label: "Member", render: (s) => who(s.user_id, s.user?.name || s.display_name || s.username, s.user?.avatar) },
      { label: "Type", key: "shift_type" }, { label: "For", render: (s) => ticker(s.started_at, "dur") }], d.on_shift, { empty: emptyState("Nobody on shift", null, null, "clock") }) })),
      h("div", { class: "col-7" }, card({ title: "Moderation by staff", icon: "users", flush: true, body: table([{ label: "Staff", render: (r) => who(r.user_id, r.name, r.avatar) },
        { label: "Discord", render: (r) => fmtNum(Object.values(r.discord || {}).reduce((a, b) => a + b, 0)) }, { label: "In-game", render: (r) => fmtNum(Object.values(r.in_game || {}).reduce((a, b) => a + b, 0)) },
        { label: "Total", render: (r) => h("b", null, fmtNum(r.total)) }],
        d.items || [], { empty: emptyState("No actions in the last 30 days", null, null, "users") }) }))));
});

page("mp/shift", "My shift", async (el) => {
  const d = await api("/mp/shift");
  const me = d.me || {}, cur = me.current;
  const type = sel(Object.fromEntries((d.types || ["General"]).map((t) => [t, t])), (d.types || [])[0]);
  clear(el, head("My shift", "Track your time on duty."),
    h("div", { class: "grid" }, h("div", { class: "col-6" }, card({ title: cur ? "On shift" : "Off shift", icon: "clock", cls: cur ? "card-accent-green" : "", body: cur
      ? h("div", { class: "shift-now" }, h("div", { class: "shift-clock num" }, ticker(cur.started_at)), h("p", { class: "muted" }, cur.shift_type),
        h("button", { class: "btn danger lg", onclick: () => act(() => api("/mp/shift/end", { method: "POST", body: {} }), "Shift ended.").then(() => renderPage(S.path)) }, icon("stop"), "End shift"))
      : h("div", { class: "ask" }, type, h("button", { class: "btn primary", onclick: () => act(() => api("/mp/shift/start", { method: "POST", body: { type: type.value } }), "Shift started.").then(() => renderPage(S.path)) }, icon("play"), "Start shift")) })),
      h("div", { class: "col-6" }, card({ title: "My totals", icon: "chart", body: h("dl", { class: "facts" }, h("dt", null, "This week"), h("dd", null, me.week_text || "0m"), h("dt", null, "All time"), h("dd", null, me.total_text || "0m"), h("dt", null, "Shifts"), h("dd", null, fmtNum(me.count))) }))));
});

// ============================================================================ public pages (no server in the URL)
function publicShell(...kids) { document.body.classList.remove("mode-mp"); return gate(...kids); }
PUBLIC_PAGES.join = async (app) => {
  if (!S.me?.signed_in) return renderLogin(app);
  const inp = h("input", { type: "text", placeholder: "HIVE-XXXX-XXXX-XXXX", maxlength: 30, autocomplete: "off", spellcheck: "false", class: "code-input", "aria-label": "Join code" });
  const out = h("div");
  const go_ = async () => {
    if (!inp.value.trim()) return;
    clear(out, loading());
    try {
      const r = await fetch("/api/join", { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": S.me.csrf }, credentials: "same-origin", body: JSON.stringify({ code: inp.value }) });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.error || `Request failed (${r.status}).`);
      S.me = null; await fetch("/api/me", { credentials: "same-origin" }).then((x) => x.json()).then((x) => { S.me = x; });
      clear(out, callout(d.already ? `You already have the ${d.group} group in ${d.guild_name || "that server"}.` : `You joined ${d.guild_name || "the server"} as ${d.group}.`, "ok", "checkCircle"),
        h("div", { class: "row wrap", style: "justify-content:center;margin-top:12px" }, d.modpanel ? h("a", { class: "btn primary", href: `#/g/${d.guild_id}/mp` }, icon("shield"), "Open the Moderator Panel") : null,
          d.dashboard ? h("a", { class: "btn", href: `#/g/${d.guild_id}/dashboard` }, icon("home"), "Open the dashboard") : null));
    } catch (e) { clear(out, callout(e.message, "bad")); }
  };
  inp.addEventListener("keydown", (e) => { if (e.key === "Enter") go_(); });
  clear(app, publicShell(h("h1", null, "Join a staff team"), h("p", { class: "muted" }, "Enter the join code a server owner gave you. You must already be a member of their Discord server."),
    h("div", { class: "ask" }, inp, h("button", { class: "btn primary", onclick: go_ }, icon("door"), "Join")), out, h("a", { class: "btn ghost sm", href: "#/" }, icon("chevronLeft"), "Back to your servers")));
  inp.focus();
};
PUBLIC_PAGES.appeal = async (app, gid) => {
  if (!S.me?.signed_in) return renderLogin(app);
  let info;
  try { const r = await fetch(`/api/appeals/${gid}`, { credentials: "same-origin" }); info = await r.json(); if (!r.ok) throw new Error(info.error || "Couldn't load this appeal page."); }
  catch (e) { return clear(app, publicShell(errorBox(e))); }
  if (!info.available) return clear(app, publicShell(h("h1", null, "Ban appeals"), callout(info.reason, "info")));
  if (!info.banned) return clear(app, publicShell(h("h1", null, `Ban appeal · ${info.server}`), callout("You're not banned from this server, so there's nothing to appeal.", "ok", "checkCircle")));
  const fields = info.questions.map((q, i) => ({ q, el: h("textarea", { rows: 3, maxlength: 1500, "aria-label": q }) }));
  const out = h("div");
  const send = h("button", { class: "btn primary", onclick: async () => {
    send.disabled = true;
    try {
      const r = await fetch(`/api/appeals/${gid}`, { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": S.me.csrf }, credentials: "same-origin",
        body: JSON.stringify({ answers: Object.fromEntries(fields.map((f, i) => [String(i), f.el.value])) }) });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.error || `Request failed (${r.status}).`);
      clear(out, callout(`Appeal #${d.number} sent. Staff will review it and you'll get a DM with the decision (if your DMs are open).`, "ok", "checkCircle"));
    } catch (e) { clear(out, callout(e.message, "bad")); send.disabled = false; }
  } }, icon("scale"), "Send appeal");
  clear(app, publicShell(h("h1", null, `Ban appeal · ${info.server}`), h("p", { class: "muted" }, info.intro),
    info.ban_reason ? callout(`Ban reason: ${info.ban_reason}`, "warn") : null,
    info.last?.status === "open" ? callout(`Your appeal #${info.last.number} is still open.`, "info") : null,
    h("div", { class: "form appeal-form" }, fields.map((f) => h("label", { class: "field" }, h("span", null, f.q), f.el))), h("div", { class: "form-actions" }, send), out,
    h("p", { class: "gate-foot" }, `One appeal every ${info.cooldown_days} days. Be honest — staff can see your ban history.`)));
};
