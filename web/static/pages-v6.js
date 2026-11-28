/* Hive Dispatch | ER:LC — v6.0 "Public Release" dashboard pages.
 * Same toolkit as app.js (h, api, card, form…). Every action calls a permission-checked server route;
 * nothing here decides access on its own. Secrets are never sent back by the server, so nothing here can show one. */
"use strict";

const MASK = "••••••••••••••••";
const sourceLabel = { dashboard: "Saved on the dashboard (encrypted)", env: "From the bot's .env file (this server only)" };
const v6StatusPill = (st) => ({
  connected: pill("Connected", "ok"), server_empty: pill("Server empty", "info"), retrying: pill("Retrying", "warn"),
  error: pill("Error", "bad"), rate_limited: pill("Rate limited", "warn"), not_configured: pill("Not set up", "off"),
  disabled: pill("Monitoring off", "off"), starting: pill("Starting", "info"),
}[st] || pill(st || "Unknown", "off"));

function v6EmbedPreview(e) {
  // A read-only, Discord-like rendering of an embed (text only, never HTML).
  return h("div", { class: "embed-prev", style: `--embed:#${(e.color || 0xF2B233).toString(16).padStart(6, "0")}` },
    e.title ? h("b", { class: "ep-title" }, e.title) : null, e.description ? h("div", { class: "ep-desc" }, e.description) : null,
    e.fields?.length ? h("div", { class: "ep-fields" }, e.fields.map((f) => h("div", { class: "ep-field" + (f.inline ? " inline" : "") }, h("b", null, f.name), h("span", null, f.value)))) : null,
    e.footer?.text ? h("small", { class: "ep-foot" }, e.footer.text) : null);
}

// ============================================================================ Integrations & ER:LC API key
function erlcKeyCard(k, reload) {
  const st = k.status || {};
  const light = !k.configured ? "off" : ["connected", "server_empty"].includes(st.status) ? "ok" : st.status === "retrying" ? "warn" : "bad";
  const replace = () => {
    const f = form([{ key: "key", label: "ER:LC server key", type: "password", placeholder: "Paste the key here",
      help: "In ER:LC: open your private server → Settings → ER:LC API → copy the API key. It's tested before it's saved and can never be shown again." }]);
    modal({ title: k.configured ? "Replace the ER:LC API key" : "Add your ER:LC API key", body: h("div", null,
      callout("The key lets Hive Dispatch read your private server (players, 911 calls, logs) and run console commands. Hive Dispatch encrypts it and never shows it to anyone — including you — after you save it.", "info", "lock"), f.el),
      actions: [{ label: "Cancel", ghost: true }, { label: "Test & save", primary: true, icon: "key", onClick: async () => {
        const r = await act(() => api("/settings/erlc-key", { method: "POST", body: f.get() }), (x) => x.message); reload(); return r ? undefined : true; } }] });
  };
  const test = async (btn) => {
    btn.disabled = true; btn.classList.add("busy");
    try { const r = await api("/settings/erlc-key/test", { method: "POST", body: {} }); toast(r.message, !r.ok); reload(); }
    catch (e) { toast(e.message, true); } finally { btn.disabled = false; btn.classList.remove("busy"); }
  };
  const testBtn = h("button", { class: "btn", type: "button", disabled: !k.configured, onclick: (e) => test(e.currentTarget) }, icon("refresh"), "Test connection");
  const bad = st.kind === "bad_key";
  return card({ title: "ER:LC API", icon: "key", sub: "Private server connection", cls: "card-accent-cyan",
    actions: [h("span", { class: "row" }, dot(light), v6StatusPill(k.configured ? st.status : "not_configured"))],
    body: h("div", null,
      h("p", { class: "muted" }, "Your private server's API key connects Hive Dispatch to ER:LC: live players, in-game 911 calls, logs, the server console and in-game moderation."),
      h("div", { class: "key-row" }, h("span", { class: "key-ico" }, icon("lock")), h("div", { class: "grow" }, h("div", { class: "key-mask num" }, `API Key: ${k.configured ? MASK : "not set"}`),
        h("small", { class: "muted" }, k.configured ? `${sourceLabel[k.source] || ""}${k.updated_at ? " · changed " : ""}` : "No key saved yet.", k.updated_at ? when(k.updated_at) : null)),
        h("div", { class: "row wrap" }, h("button", { class: "btn primary", type: "button", onclick: replace }, icon("key"), k.configured ? "Replace key" : "Add key"), testBtn,
          k.source === "dashboard" ? h("button", { class: "btn ghost", type: "button", onclick: async () => {
            if (!(await confirmDialog("Remove the ER:LC API key?", "Hive Dispatch stops reading your private server until a new key is added.", "Remove key"))) return;
            await act(() => api("/settings/erlc-key", { method: "DELETE" }), "Key removed."); reload(); } }, icon("trash"), "Remove") : null)),
      k.configured && st.detail && st.status !== "connected" ? callout(st.detail, st.status === "server_empty" ? "info" : bad ? "bad" : "warn") : null,
      bad ? callout(h("span", null, h("b", null, "How to fix an invalid key: "), "the key changes whenever someone regenerates it in-game. Join your private server → Settings → ER:LC API → copy the current key → Replace key here."), "bad", "info") : null,
      h("dl", { class: "facts" }, h("dt", null, "Server"), h("dd", null, k.server_name || "—"), h("dt", null, "Players"), h("dd", null, k.players !== null && k.players !== undefined ? `${k.players}/${k.max_players ?? "?"}` : "—"),
        h("dt", null, "Last success"), h("dd", null, when(k.last_success_at)), h("dt", null, "Public app key"), h("dd", null, k.global_key ? pill("Set", "ok") : pill("Not needed for one server", "off")))) });
}
page("settings/integrations", "Integrations", async (el) => {
  const [d, k] = await Promise.all([api("/settings/integrations"), can("admin.erlc") ? api("/settings/erlc-api").catch(() => null) : null]);
  const e = d.erlc;
  const reload = () => renderPage(S.path);
  clear(el, head("Integrations", "Connect ER:LC, and see what each integration can and can't do."),
    k ? erlcKeyCard(k, reload) : callout("Only people with “Manage the ER:LC API key” can see or change the ER:LC API key settings.", "info", "lock"),
    h("div", { class: "panels", style: "margin-top:18px" },
      h("div", { class: "span-7" }, panel("ER:LC capabilities", h("div", null, h("dl", { class: "facts" },
        h("dt", null, "Status"), h("dd", null, e.connected ? pill("Connected", "ok") : e.configured ? pill("Not connected", "warn") : pill("Not set up", "off")),
        h("dt", null, "Rate limit left"), h("dd", null, e.rate_limit_remaining ?? "—"), e.last_error ? [h("dt", null, "Last error"), h("dd", null, e.last_error)] : null),
        table([{ label: "Capability", key: "name" }, { label: "Available", render: (c) => yes(c.available, "Yes", "No") }, { label: "How", key: "how" }], e.capabilities)))),
      h("div", { class: "span-5" }, panel("Roblox verification", h("dl", { class: "facts" }, h("dt", null, "Profile code"), h("dd", null, pill("Always available", "ok")),
        h("dt", null, "Sign in with Roblox"), h("dd", null, d.roblox.oauth_ready ? pill("Ready", "ok") : d.roblox.oauth_configured ? pill("Needs DASHBOARD_PUBLIC_URL", "warn") : pill("Not set up", "off")))),
        panel("AI providers", h("p", null, `${d.ai.providers_ready} of ${d.ai.providers_total} ready`)),
        panel("Dashboard address", h("dl", { class: "facts" }, h("dt", null, "Public"), h("dd", null, d.dashboard.public_url || "Not set (this PC only)"), h("dt", null, "On the bot's PC"), h("dd", null, d.dashboard.local_url))))));
});

// ============================================================================ Access & join codes
function groupEditor(d, g, done) {
  const mine = new Set(d.my_permissions), chosen = new Set(g?.permissions || []);
  const top = form([{ key: "name", label: "Group name", max: 40, placeholder: "Trial Moderator" }, { key: "color", label: "Colour", type: "color", half: true },
    { key: "description", label: "Description", max: 200, optional: true, half: true },
    { key: "role_ids", label: "Linked Discord roles", type: "roles", help: "Members with any of these roles get this group automatically, and lose it as soon as the role is removed. Hold Ctrl (⌘) to pick several." }],
  { name: g?.name || "", color: g?.color || "#3CC8F0", description: g?.description || "", role_ids: g?.role_ids || [] });
  const sections = h("div", { class: "perm-sections" }, d.sections.map((sec) => h("fieldset", { class: "perm-sec" }, h("legend", null, sec.name),
    sec.permissions.map((p) => {
      const locked = p.owner_only || (!d.is_owner && !mine.has(p.key));
      const cb = h("input", { type: "checkbox", checked: chosen.has(p.key), disabled: locked, onchange: (e) => { if (e.target.checked) chosen.add(p.key); else chosen.delete(p.key); } });
      return h("label", { class: "check perm" + (locked ? " locked" : ""), title: p.owner_only ? "Only dashboard owners have this." : locked ? "You can only grant permissions you have yourself." : p.key },
        cb, h("span", { class: "switch", "aria-hidden": "true" }), h("span", null, p.description, h("small", null, h("code", null, p.key), p.owner_only ? " · owner only" : p.join_code_forbidden ? " · never given by join codes" : "")));
    }))));
  modal({ title: g ? `Edit ${g.name}` : "New permission group", wide: true, body: h("div", null, top.el, h("h3", null, "Permissions"),
    callout("Give each group only what it needs. You can only grant permissions you have yourself; owner-only permissions can't be put in a group.", "info", "shield"), sections),
    actions: [{ label: "Cancel", ghost: true }, { label: "Save group", primary: true, onClick: async () => {
      const body = { ...top.get(), permissions: [...chosen] };
      await act(() => api(g ? `/access/groups/${g.id}` : "/access/groups", { method: g ? "PUT" : "POST", body }), "Group saved."); done(); } }] });
}
function codeCreator(d, done) {
  const groups = Object.fromEntries(d.groups.map((g) => [g.id, `${g.name} (${g.permissions.length} permissions)`]));
  if (!d.groups.length) return toast("Create a permission group first — the code gives people that group.", true);
  const f = form([{ key: "group_id", label: "Gives this permission group", type: "select", options: groups },
    { key: "label", label: "Label (only you see it)", max: 60, optional: true, placeholder: "New moderators — December" },
    { key: "expires_hours", label: "Expires after", type: "select", options: { 1: "1 hour", 24: "24 hours", 168: "7 days", 720: "30 days", never: "Never" }, half: true, default: "168" },
    { key: "max_uses", label: "Can be used", type: "select", options: { 1: "Once (single use)", 5: "5 times", 10: "10 times", 25: "25 times", unlimited: "Unlimited" }, half: true, default: "1" }]);
  modal({ title: "Create a staff join code", body: h("div", null, callout("Staff redeem the code after signing in (or with /join-staff in Discord). It never grants dashboard ownership, permission management or the ER:LC key.", "info", "door"), f.el),
    actions: [{ label: "Cancel", ghost: true }, { label: "Create code", primary: true, onClick: async () => {
      const r = await act(() => api("/access/codes", { method: "POST", body: f.get() }));
      done();
      const joinUrl = `${location.origin}/#/join`;
      modal({ title: "Your new join code", size: "narrow", body: h("div", { class: "code-reveal" },
        callout("Copy it now: for security it's stored scrambled and can't be shown again.", "warn", "lock"),
        h("div", { class: "code-big num" }, r.code), h("button", { class: "btn primary", onclick: () => copyText(r.code, "Code copied.") }, icon("copy"), "Copy code"),
        h("p", { class: "muted small" }, `Gives “${r.group}”. ${r.max_uses ? `Can be used ${r.max_uses === 1 ? "once" : r.max_uses + " times"}.` : "Unlimited uses."} ${r.expires_at ? "Expires " : "Never expires."}`, r.expires_at ? when(r.expires_at) : null),
        h("p", { class: "small" }, "Staff join at ", h("code", null, joinUrl), " or run ", h("code", null, `/join-staff code:${r.code}`), " in Discord. They must be in your Discord server.")),
        actions: [{ label: "Done", primary: true }] });
    } }] });
}
page("settings/access", "Access & join codes", async (el, args) => {
  const d = await api("/access");
  let tab = args[0] || "groups";
  const reload = () => renderPage(S.path);
  const box = h("div");
  const groupsTab = () => h("div", null,
    h("div", { class: "toolbar" }, h("button", { class: "btn primary", onclick: () => groupEditor(d, null, reload) }, icon("plus"), "New group"),
      menuButton("From a template", d.templates.map((t) => ({ label: `${t.name} — ${t.description}`, icon: "wand", onClick: () => act(() => api("/access/groups/template", { method: "POST", body: { template: t.name } }), `${t.name} group created.`).then(reload) })), "wand")),
    d.groups.length ? h("div", { class: "group-grid" }, d.groups.map((g) => h("section", { class: "group-card", style: `--gc:${g.color || "#3CC8F0"}` },
      h("header", null, h("span", { class: "gc-dot" }), h("b", null, g.name), h("span", { class: "grow" }), pill(`${g.permissions.length} permissions`, "info")),
      g.description ? h("p", { class: "muted small" }, g.description) : null,
      h("div", { class: "chips" }, g.role_ids.length ? g.role_ids.map((r) => h("span", { class: "chip static" }, "@" + (S.meta.roles.find((x) => x.id === r)?.name || r))) : h("span", { class: "muted small" }, "No linked roles"),
        g.member_count ? h("span", { class: "chip static" }, icon("user"), `${g.member_count} added directly`) : null),
      h("div", { class: "chips perm-chips" }, g.permissions.slice(0, 8).map((p) => h("code", null, p)), g.permissions.length > 8 ? h("span", { class: "muted small" }, `+${g.permissions.length - 8} more`) : null),
      h("footer", null, h("button", { class: "btn sm", onclick: () => groupEditor(d, g, reload) }, icon("edit"), "Edit"),
        h("button", { class: "btn sm ghost", onclick: async () => { if (await confirmDialog(`Delete ${g.name}?`, "People in it lose its permissions and its join codes stop working.", "Delete group")) { await act(() => api(`/access/groups/${g.id}`, { method: "DELETE" }), "Group deleted."); reload(); } } }, icon("trash"), "Delete")))))
      : emptyState("No custom groups yet", "Create groups like “Trial Moderator” or “Moderator Panel only”, link Discord roles, and hand out join codes.", h("button", { class: "btn primary", onclick: () => groupEditor(d, null, reload) }, "Create a group"), "lock"));
  const membersTab = () => h("div", null,
    h("div", { class: "toolbar" }, h("button", { class: "btn", disabled: !d.groups.length, onclick: () => {
      const f = form([{ key: "user_id", label: "Member", type: "member" }, { key: "group_id", label: "Group", type: "select", options: Object.fromEntries(d.groups.map((g) => [g.id, g.name])) }]);
      modal({ title: "Give someone a group", body: f.el, actions: [{ label: "Cancel", ghost: true }, { label: "Add", primary: true, onClick: async () => { await act(() => api("/access/members", { method: "POST", body: f.get() }), "Access given."); reload(); } }] });
    } }, icon("plus"), "Add person")),
    table([{ label: "Member", render: (m) => who(m.user_id, m.user?.name || m.display_name || m.username, m.user?.avatar || m.avatar_url) },
      { label: "Group", render: (m) => h("span", { class: "row" }, h("span", { class: "gc-dot", style: `--gc:${m.color || "#3CC8F0"}` }), m.group_name) },
      { label: "How", render: (m) => m.source === "join_code" ? pill("Join code", "info") : pill("Added", "off") }, { label: "Since", render: (m) => when(m.added_at) },
      { label: "", cls: "actions", render: (m) => h("button", { class: "btn sm ghost", onclick: async () => { if (await confirmDialog("Remove this access?", `${m.user?.name || m.user_id} loses the ${m.group_name} group.`, "Remove")) { await act(() => api(`/access/members/${m.user_id}?group_id=${m.group_id}`, { method: "DELETE" }), "Access removed."); reload(); } } }, "Remove") }],
    d.members, { empty: emptyState("Nobody added directly", "People who redeem a join code or are added here appear in this list. Role-linked access comes from Discord roles.", null, "users") }));
  const codesTab = () => h("div", null,
    h("div", { class: "toolbar" }, h("button", { class: "btn primary", onclick: () => codeCreator(d, reload) }, icon("plus"), "Create join code"), h("small", { class: "muted" }, "Codes are shown once, when they're created.")),
    table([{ label: "Code", render: (c) => h("span", null, h("code", null, c.display), c.label ? h("small", { class: "muted", style: "display:block" }, c.label) : null) }, { label: "Gives", key: "group_name" },
      { label: "Uses", render: (c) => `${c.uses} / ${c.max_uses ?? "∞"}` }, { label: "Expires", render: (c) => c.expires_at ? when(c.expires_at) : "Never" },
      { label: "Status", render: (c) => pill({ active: "Active", revoked: "Revoked", expired: "Expired", used_up: "Used up" }[c.status], c.status === "active" ? "ok" : "off") },
      { label: "Redeemed by", render: (c) => c.redeemed_by.length ? c.redeemed_by.slice(0, 3).map((u) => h("code", null, u)) : "—" },
      { label: "", cls: "actions", render: (c) => c.status === "active" ? h("button", { class: "btn sm danger", onclick: async () => { if (await confirmDialog("Revoke this code?", "Nobody can use it any more. People who already joined keep their access.", "Revoke")) { await act(() => api(`/access/codes/${c.id}/revoke`, { method: "POST", body: {} }), "Code revoked."); reload(); } } }, "Revoke") : null }],
    d.codes, { empty: emptyState("No join codes yet", "Create a code, share it with a new staff member, and they get the group's permissions after signing in.", null, "door") }));
  const ownersTab = () => {
    const picker = memberPicker("");
    return h("div", null, callout("Dashboard owners have every permission, including owner-only security settings. Only the Discord server owner can choose co-owners.", "info", "lock"),
      h("dl", { class: "facts" }, h("dt", null, "Server owner"), h("dd", null, d.guild_owner_id ? h("code", null, d.guild_owner_id) : "—"),
        h("dt", null, "Co-owners"), h("dd", null, d.co_owners.length ? d.co_owners.map((u) => h("span", { class: "chip static" }, d.co_owner_names[u]?.name || u,
          d.is_guild_owner ? h("button", { class: "chip-x", "aria-label": "Remove", onclick: async () => { await act(() => api("/access/owners", { method: "PUT", body: { user_ids: d.co_owners.filter((x) => x !== u) } }), "Co-owner removed."); reload(); } }, icon("x")) : null)) : "None")),
      d.is_guild_owner ? h("div", { class: "ask", style: "margin-top:12px" }, picker, h("button", { class: "btn", onclick: async () => {
        const id = picker.getValue(); if (!id) return toast("Pick a member first.", true);
        await act(() => api("/access/owners", { method: "PUT", body: { user_ids: [...d.co_owners, id] } }), "Co-owner added."); reload(); } }, icon("plus"), "Add co-owner")) : h("p", { class: "muted small" }, "Only the Discord server owner can change this."));
  };
  const activityTab = async () => {
    const a = await api("/access/activity");
    return table([{ label: "When", render: (r) => when(r.at) }, { label: "Who", render: (r) => who(r.actor_id, r.actor?.name, r.actor?.avatar) }, { label: "What", render: (r) => h("code", null, r.action) }, { label: "Target", key: "target" }],
      a.items, { empty: emptyState("No access changes yet", null, null, "list") });
  };
  const draw = async () => {
    swap(box, skeleton("rows"));
    try { swap(box, { groups: groupsTab, members: membersTab, codes: codesTab, owners: ownersTab }[tab]?.() || await activityTab()); } catch (e) { swap(box, errorBox(e)); }
  };
  clear(el, head("Access & join codes", "Custom permission groups linked to Discord roles, people given access directly, staff join codes and dashboard owners. Built-in role groups are still under Settings → Permissions."),
    card({ body: h("div", null, tabs([["groups", "Groups", d.groups.length], ["members", "People", d.members.length], ["codes", "Join codes", d.codes.filter((c) => c.status === "active").length], ["owners", "Owners"], ["activity", "Activity"]], tab, (k) => { tab = k; draw(); }), box) }));
  draw();
});

// ============================================================================ Discord management
page("discord", "Discord settings", async (el) => {
  const d = await api("/discord");
  const reload = () => renderPage(S.path);
  const w = d.welcome;
  const missing = d.bot ? d.bot.permissions.filter((p) => !p.ok) : [];
  const botCard = card({ title: "Bot permissions", icon: "bot", sub: d.bot ? `Highest role: @${d.bot.top_role}` : "Discord not connected", cls: missing.length ? "card-accent-amber" : "card-accent-green",
    body: d.bot ? h("div", null, missing.length ? callout(`Missing ${missing.length} permission(s). Server Settings → Roles → the Hive Dispatch role.`, "warn") : callout("Everything Hive Dispatch uses is allowed.", "ok", "checkCircle"),
      h("div", { class: "perm-list" }, d.bot.permissions.map((p) => h("div", { class: "perm-item" + (p.ok ? "" : " bad"), title: `Used to ${p.why}` }, dot(p.ok ? "ok" : "bad"), h("span", null, p.label), h("small", { class: "muted" }, p.why)))))
      : emptyState("Discord isn't connected", "Start the bot to see its permissions.", null, "bot") });
  const ar = d.auto_roles;
  const arRoles = roleSelect(ar.roles.map((r) => r.id), { multiple: true });
  const arOn = h("input", { type: "checkbox", checked: ar.enabled });
  const autoCard = card({ title: "Automatic roles", icon: "users", sub: "Given to every new member", body: h("div", null,
    h("label", { class: "check" }, arOn, h("span", { class: "switch" }), h("span", null, "Give these roles when someone joins", h("small", null, "Up to 5 roles. They must be below the bot's highest role."))),
    h("label", { class: "field" }, h("span", null, "Roles"), arRoles),
    ar.roles.filter((r) => !r.exists || !r.assignable).map((r) => callout(!r.exists ? `Role ${r.id} was deleted — new members don't get it. Pick a replacement.` : `@${r.name} is above the bot's role, so the bot can't give it.`, "warn")),
    h("div", { class: "form-actions" }, h("button", { class: "btn primary", onclick: async () => { await act(() => api("/discord/autoroles", { method: "PUT", body: { enabled: arOn.checked, role_ids: [...arRoles.selectedOptions].map((o) => o.value) } }), "Automatic roles saved."); reload(); } }, icon("check"), "Save"))) });
  const wf = form([{ key: "enabled", label: "Send a welcome message", type: "check" }, { key: "channel_id", label: "Welcome channel", type: "channel", half: true },
    { key: "rules_channel_id", label: "Rules channel", type: "channel", half: true, help: "Use {rules} in messages to link it." },
    { key: "message", label: "Welcome message", type: "textarea", max: 1500, help: "Placeholders: {user} {user_name} {server} {member_count} {rules} {roblox}" },
    { key: "dm", label: "Also DM the welcome message", type: "check" },
    { key: "leave_enabled", label: "Send a goodbye message", type: "check" }, { key: "leave_channel_id", label: "Goodbye channel", type: "channel" },
    { key: "leave_message", label: "Goodbye message", type: "textarea", max: 1500, help: "Placeholders: {user_name} {user} {user_id}" }], w);
  const welcomeCard = card({ title: "Welcome & goodbye", icon: "message", body: h("div", null, wf.el, h("div", { class: "form-actions" },
    h("a", { class: "btn ghost", href: `#/g/${S.gid}/welcome` }, "Use an embed template"), h("button", { class: "btn primary", onclick: async () => { await act(() => api("/discord/welcome", { method: "PUT", body: wf.get() }), "Welcome settings saved."); reload(); } }, icon("check"), "Save"))) });
  const mn = d.moderation_notifications;
  const mnOn = h("input", { type: "checkbox", checked: mn.enabled }), mnCh = channelSelect(mn.channel_id, { label: "Dashboard bell only" });
  const modCard = card({ title: "Moderation notifications", icon: "bell", body: h("div", null, h("label", { class: "check" }, mnOn, h("span", { class: "switch" }), h("span", null, "Notify staff about important moderation events", h("small", null, "New ban appeals, mod-call alerts, automatic actions."))),
    h("label", { class: "field" }, h("span", null, "Also post them in"), mnCh),
    h("div", { class: "form-actions" }, h("button", { class: "btn primary", onclick: async () => { await act(() => api("/discord/moderation-notifications", { method: "PUT", body: { enabled: mnOn.checked, channel_id: mnCh.value || null } }), "Saved."); reload(); } }, icon("check"), "Save"))) });
  const staffCard = card({ title: "Staff roles", icon: "badge", sub: "Built-in permission groups", body: h("div", null,
    h("p", { class: "muted small" }, "Members with these Discord roles get the matching built-in group. For custom groups and join codes use Access & join codes."),
    d.staff_roles.map((g) => { const rs = roleSelect(g.roles, { multiple: true }); rs.disabled = !d.can_edit_staff_roles;
      return h("div", { class: "staff-role-row" }, h("b", null, g.label), h("div", { class: "fill" }, rs), d.can_edit_staff_roles ? h("button", { class: "btn sm", onclick: () => act(() => api(`/settings/permissions/groups/${g.key}`, { method: "PUT", body: { roles: [...rs.selectedOptions].map((o) => o.value) } }), `${g.label} roles saved.`) }, "Save") : null); }),
    h("div", { class: "row wrap", style: "margin-top:8px" }, can("admin.permissions") ? link("settings/access", "Custom groups & join codes →") : null)) });
  const logCard = card({ title: "Logging", icon: "logs", body: h("div", null, h("dl", { class: "facts" }, h("dt", null, "Main log channel"), h("dd", null, d.logging.main_channel_id ? `#${S.meta.channels.find((c) => c.id === d.logging.main_channel_id)?.name || d.logging.main_channel_id}` : pill("Not set", "warn")),
    d.logging.buckets.map((b) => [h("dt", null, b.name), h("dd", null, b.channel_id ? `#${S.meta.channels.find((c) => c.id === b.channel_id)?.name || b.channel_id}` : "—")])),
    h("a", { class: "btn", href: `#/g/${S.gid}/logs/settings` }, icon("zap"), "Set up logging channels")) });
  const v = d.verification;
  const verCard = card({ title: "Member verification", icon: "checkCircle", body: h("div", null, h("p", { class: "muted" }, "Roblox verification, verified roles and nicknames."),
    v ? h("dl", { class: "facts" }, Object.entries(v).filter(([k, x]) => typeof x === "boolean").slice(0, 5).map(([k, x]) => [h("dt", null, k.replace(/_/g, " ")), h("dd", null, yes(x))])) : null,
    h("a", { class: "btn", href: `#/g/${S.gid}/verification` }, "Open verification settings")) });
  const cmdCard = card({ title: "Bot command permissions", icon: "command", flush: true, body: table([{ label: "Commands", render: (c) => h("code", null, c.command) }, { label: "Needs", render: (c) => h("code", null, c.permission) },
    { label: "Groups", render: (c) => c.groups.length ? h("span", { class: "small" }, c.groups.slice(0, 3).join(", ") + (c.groups.length > 3 ? ` +${c.groups.length - 3}` : "")) : h("span", { class: "muted" }, "See note") }], d.command_permissions),
    footer: h("small", { class: "muted" }, "Commands check the same permissions as the dashboard, so nobody can use Discord to get around them. Change them in Settings → Permissions or with custom groups.") });
  clear(el, head("Discord settings", "Configure how Hive Dispatch works in your Discord server."),
    h("div", { class: "grid" }, h("div", { class: "col-7" }, autoCard, welcomeCard, cmdCard), h("div", { class: "col-5" }, botCard, staffCard, modCard, logCard, verCard)));
});

// ============================================================================ Log routing + one-click setup
{
  const original = PAGES["logs/settings"];
  page("logs/settings", "Log routing", async (el, args) => {
    const inner = h("div");
    const setup = await api("/logs/setup").catch(() => null);
    if (original) await original.fn(inner, args);
    if (!setup) return clear(el, ...inner.childNodes);
    const picks = setup.buckets.map((b) => ({ b, cb: h("input", { type: "checkbox", checked: true }) }));
    const btn = h("button", { class: "btn primary lg", disabled: !setup.can_manage_channels, onclick: async () => {
      btn.disabled = true; btn.classList.add("busy");
      try {
        const r = await api("/logs/setup", { method: "POST", body: { buckets: picks.filter((p) => p.cb.checked).map((p) => p.b.key) } });
        modal({ title: r.ok ? "Logging channels are ready" : "Logging set up partly", size: "narrow", body: h("div", null,
          r.error ? callout(r.error, "warn") : callout(`${r.created} created, ${r.reused} already existed and were reused. Every log category now goes to the right channel.`, "ok", "checkCircle"),
          h("ul", null, r.channels.map((c) => h("li", null, h("b", null, `#${c.name}`), c.created ? " — new" : " — existing")))), actions: [{ label: "Done", primary: true, onClick: () => { S.meta = null; route(); } }] });
      } catch (e) { toast(e.message, true); } finally { btn.disabled = !setup.can_manage_channels; btn.classList.remove("busy"); }
    } }, icon("zap"), "Set Up Logging Channels");
    const setupCard = card({ title: "One-click logging setup", icon: "zap", sub: `Creates at most ${setup.max_channels} private channels`, cls: "card-accent-violet", body: h("div", null,
      h("p", { class: "muted" }, "Creates (or reuses, if they already exist) these channels, visible to the bot and your staff roles only, and routes every log category to the right one. You can still change any route below."),
      h("div", { class: "bucket-grid" }, picks.map(({ b, cb }) => h("label", { class: "bucket" }, h("span", { class: "row" }, cb, h("b", null, `#${b.name}`), b.exists ? pill("Exists", "ok") : pill("New", "info")),
        h("small", { class: "muted" }, b.categories.map((c) => c.label).join(" · "))))),
      setup.can_manage_channels ? null : callout("The bot needs the Manage Channels permission to create channels.", "warn"),
      h("div", { class: "form-actions" }, btn)) });
    clear(el, setupCard, h("div", { style: "height:18px" }), ...inner.childNodes);
  });
}

// ============================================================================ Voice management
page("voice", "Voice", async (el) => {
  const v = await api("/voice");
  if (!v.available) return clear(el, head("Voice", ""), emptyState("Voice isn't available", "The bot's voice system isn't running.", null, "mic"));
  const reload = () => renderPage(S.path);
  const run = async (btn, path, body, ok) => {
    btn.disabled = true; btn.classList.add("busy");
    try { const r = await api(path, { method: "POST", body: body || {} }); toast(r.warning || r.message || ok, !!r.warning); reload(); }
    catch (e) { toast(e.message, true); btn.disabled = false; btn.classList.remove("busy"); }
  };
  const chSel = h("select", { "aria-label": "Voice channel" }, v.channels.map((c) => h("option", { value: c.id, selected: c.id === (v.channel?.id || v.configured_channel_id), disabled: !c.can_join },
    `🔊 ${c.name}${c.members ? ` (${c.members})` : ""}${c.can_join ? "" : " — no permission"}${c.can_join && !c.can_speak ? " — can't speak" : ""}`)));
  const light = (on, label, kind) => h("div", { class: "vlight" + (on ? " on" : ""), style: `--vl:var(--${kind})` }, h("span", { class: "vl-dot" }), h("span", null, label));
  const big = (ico, label, active, onclick, danger) => h("button", { class: "vbtn" + (active ? " active" : "") + (danger ? " danger" : ""), type: "button", onclick, "aria-pressed": active ? "true" : "false" }, icon(ico), h("span", null, label));
  clear(el, head("Voice", "Control the dispatcher voice in your Discord voice channels. The /voice commands keep working too."),
    h("div", { class: "grid" },
      h("div", { class: "col-7" }, card({ title: "Connection", icon: "signal", cls: v.connected ? "card-accent-green" : "", body: h("div", null,
        h("div", { class: "vlights" }, light(v.connected, v.connected ? `Connected to ${v.channel.name}` : "Not connected", "green"), light(v.self_mute, "Muted", "amber"),
          light(v.self_deaf, "Deafened", "red"), light(v.listening && v.connected && !v.self_deaf, "Listening", "cyan")),
        h("div", { class: "ask", style: "margin-top:14px" }, chSel, h("button", { class: "btn primary", onclick: (e) => run(e.currentTarget, "/voice/join", { channel_id: chSel.value }, "Joined voice.") }, icon("mic"), v.connected ? "Move here" : "Join"),
          v.connected ? h("button", { class: "btn", onclick: (e) => run(e.currentTarget, "/voice/leave", {}, "Left voice.") }, icon("logout"), "Leave") : null),
        !v.channels.length ? callout("No voice channels found (or the bot can't see them).", "warn") : null,
        v.last_error && !v.connected ? callout(`Last voice error: ${v.last_error}`, "warn") : null) }),
        card({ title: "Controls", icon: "sliders", body: h("div", { class: "vbtns" },
          big(v.self_mute ? "micOff" : "mic", v.self_mute ? "Unmute" : "Mute", v.self_mute, (e) => run(e.currentTarget, "/voice/state", { mute: !v.self_mute }, v.self_mute ? "Unmuted." : "Muted — announcements go to the text log.")),
          big(v.self_deaf ? "headphonesOff" : "headphones", v.self_deaf ? "Undeafen" : "Deafen", v.self_deaf, (e) => run(e.currentTarget, "/voice/state", { deaf: !v.self_deaf }, v.self_deaf ? "Undeafened." : "Deafened — listening is off while deafened.")),
          big("signal", v.listening ? "Stop listening" : "Start listening", v.listening, (e) => run(e.currentTarget, "/voice/listen", { on: !v.listening }, v.listening ? "Stopped listening." : "Listening for radio traffic.")))
          , footer: h("small", { class: "muted" }, "Mute shows the bot as muted and stops its speech. Deafen stops Discord sending it any audio, so listening is paused.") })),
      h("div", { class: "col-5" }, card({ title: "About listening", icon: "info", body: h("div", null,
        v.listening_supported ? null : callout(v.listening_problem || "Speech recognition isn't available on the bot's PC, so listening can't start.", "warn"),
        h("ul", { class: "plain-list" }, h("li", null, "Listening lets officers talk to dispatch by voice. Speech is turned into text on the bot's own PC to recognise radio traffic", v.require_wake_word ? " that starts with the wake word (“Dispatch, …”)." : "."),
          h("li", null, "Hive Dispatch doesn't record or store audio. Recognised radio traffic can be posted to your Radio log category, like typed traffic."),
          h("li", null, "Tell your members that the dispatch channel is monitored before you turn listening on."))) }),
        card({ title: "Status", icon: "activity", body: h("dl", { class: "facts" }, h("dt", null, "State"), h("dd", null, pill(v.status, v.connected ? "ok" : "off")), h("dt", null, "Auto-reconnect"), h("dd", null, yes(v.autojoin)),
          h("dt", null, "Speech"), h("dd", null, v.speech_muted ? pill("Muted (text only)", "warn") : pill("On", "ok")), h("dt", null, "Wake word"), h("dd", null, v.require_wake_word ? "Required" : "Not required")) }))));
});

// ============================================================================ Setup health check
page("health", "Setup health check", async (el) => {
  const d = await api("/health-check");
  const ico = { ok: "checkCircle", warn: "alert", bad: "alert", info: "info" };
  const tone = d.score >= 90 ? "green" : d.score >= 60 ? "amber" : "red";
  clear(el, head("Setup health check", "Hive Dispatch checks your configuration and tells you what to fix.", h("button", { class: "btn", onclick: () => renderPage(S.path) }, icon("refresh"), "Check again")),
    h("div", { class: "grid" }, h("div", { class: "col-4" }, card({ body: h("div", { class: "score", style: `--score:${d.score};--tone:var(--${tone})` }, h("div", { class: "score-ring" }, h("b", { class: "num" }, `${d.score}%`)),
      h("p", null, d.problems ? `${d.problems} thing(s) to look at` : "Everything checked looks good."), h("small", { class: "muted" }, "Informational items don't count against the score.")) })),
    h("div", { class: "col-8" }, card({ flush: true, body: h("div", { class: "checks" }, d.items.map((i) => h("div", { class: `check-item ci-${i.status}` },
      h("span", { class: "ci-ico" }, icon(ico[i.status])), h("div", { class: "grow" }, h("b", null, i.title), h("p", null, i.detail), i.fix ? h("small", { class: "muted" }, i.fix) : null),
      i.link ? h("a", { class: "btn sm", href: `#/g/${S.gid}/${i.link}` }, "Fix", icon("chevronRight")) : null))) }))));
});

// ============================================================================ What's new
page("updates", "What's new", async (el) => {
  const d = await api("/updates");
  const toggle = h("input", { type: "checkbox", checked: d.update_dms, disabled: !d.can_change, onchange: async (e) => {
    try { await api("/updates/settings", { method: "PUT", body: { update_dms: e.target.checked } }); toast(e.target.checked ? "Update messages on." : "Update messages off."); }
    catch (err) { e.target.checked = !e.target.checked; toast(err.message, true); } } });
  clear(el, head("What's new", `You're on Hive Dispatch v${d.version}. 100% free, always.`),
    card({ title: "Update messages", icon: "bell", body: h("label", { class: "check" }, toggle, h("span", { class: "switch" }), h("span", null, "DM this server's owner when Hive Dispatch releases an update",
      h("small", null, d.can_change ? "At most one message per release, only after Hive Dispatch's developers approve it." : "Only a dashboard owner can change this."))) }),
    h("div", { class: "releases" }, d.releases.map((r, i) => h("section", { class: "release" + (i === 0 ? " latest" : "") }, h("header", null, h("b", null, `v${r.version}`), h("span", null, r.title), h("span", { class: "grow" }), h("small", { class: "muted" }, r.date), i === 0 ? pill("Current", "ok") : null),
      h("ul", null, (r.highlights || []).map((x) => h("li", null, x)))))));
});

// ============================================================================ Punishment presets
page("moderation/presets", "Punishment presets", async (el) => {
  const d = await api("/moderation/presets");
  const editable = can("mod.manage");
  let items = d.items.map((x) => ({ ...x }));
  const box = h("div");
  const ACT = { discord: { warn: "Warning", timeout: "Timeout", kick: "Kick", ban: "Ban", note: "Note" }, ingame: { warn: "In-game warning", kick: "In-game kick", ban: "In-game ban", tempban: "Temporary ban", note: "Note" } };
  const draw = () => swap(box, items.length ? items.map((p, i) => {
    const scope = sel({ discord: "Discord", ingame: "In-game (ER:LC)" }, p.scope); scope.disabled = !editable;
    const action = sel(ACT[p.scope] || ACT.discord, p.action); action.disabled = !editable;
    scope.addEventListener("change", () => { p.scope = scope.value; p.action = Object.keys(ACT[p.scope])[0]; draw(); });
    action.addEventListener("change", () => { p.action = action.value; draw(); });
    const inp = (k, ph, w) => h("input", { type: "text", value: p[k] || "", placeholder: ph, maxlength: k === "reason" ? 300 : 40, disabled: !editable, style: w ? `max-width:${w}` : null, oninput: (e) => { p[k] = e.target.value; } });
    return h("div", { class: "preset-row" }, inp("name", "Name, e.g. RDM", "180px"), scope, action, ["timeout", "tempban"].includes(p.action) ? inp("duration", "1h / 3d", "110px") : null, h("div", { class: "fill" }, inp("reason", "Reason text")),
      editable ? h("button", { class: "icon-btn", "aria-label": "Remove preset", onclick: () => { items.splice(i, 1); draw(); } }, icon("trash")) : null);
  }) : emptyState("No presets yet", "Presets fill in the action, reason and duration in one click in the Moderator Panel, so punishments stay consistent.", null, "list"));
  draw();
  clear(el, head("Punishment presets", "Reusable reasons and actions for consistent moderation. Used in the Moderator Panel."),
    card({ body: h("div", null, box, editable ? h("div", { class: "form-actions" }, h("button", { class: "btn", disabled: items.length >= 30, onclick: () => { items.push({ name: "", scope: "discord", action: "warn", reason: "" }); draw(); } }, icon("plus"), "Add preset"),
      h("button", { class: "btn primary", onclick: async () => { const r = await act(() => api("/moderation/presets", { method: "PUT", body: { items } }), "Presets saved."); items = r.items; draw(); } }, icon("check"), "Save presets"))
      : callout("Only people with “Manage moderation settings and punishment presets” can change these.", "info")) }));
});

// ============================================================================ Ban appeals (settings)
page("moderation/appeals", "Ban appeals", async (el) => {
  const d = await api("/appeals/settings");
  const f = form([{ key: "enabled", label: "Accept ban appeals on the website", type: "check", help: "Banned members sign in with Discord and fill in the questions below. Only people actually banned from this server can submit." },
    { key: "intro", label: "Message shown on the appeal page", type: "textarea", max: 400 },
    { key: "questions", label: "Questions (one per line, up to 10)", type: "lines" },
    { key: "cooldown_days", label: "Days between appeals from the same person", type: "number", min: 1, max: 90 }], d);
  clear(el, head("Ban appeals", "Let banned members appeal, and review appeals in the Moderator Panel.", can("modpanel.view") ? h("a", { class: "btn", href: `#/g/${S.gid}/mp/appeals` }, icon("scale"), "Review appeals") : null),
    h("div", { class: "grid" }, h("div", { class: "col-7" }, card({ title: "Appeal form", icon: "scale", body: h("div", null, f.el, h("div", { class: "form-actions" },
      h("button", { class: "btn primary", onclick: () => act(() => api("/appeals/settings", { method: "PUT", body: f.get() }), "Appeal settings saved.").then(() => renderPage(S.path)) }, icon("check"), "Save"))) })),
      h("div", { class: "col-5" }, card({ title: "Appeal link", icon: "external", body: d.link ? h("div", null, h("code", { class: "wrap-code" }, d.link), h("div", { class: "row", style: "margin-top:10px" }, h("button", { class: "btn", onclick: () => copyText(d.link, "Link copied.") }, icon("copy"), "Copy link")),
        h("p", { class: "muted small", style: "margin-top:10px" }, "When appeals are on, this link is added automatically to the DM members get when they're banned."))
        : callout("Appeal links need DASHBOARD_PUBLIC_URL set to an https:// address (your Netlify site).", "warn") }))));
});

// ============================================================================ ER:LC automations
page("erlc/automation", "ER:LC automations", async (el) => {
  const d = await api("/erlc/automation");
  const f = form([{ key: "auto_shift", label: "Start and end shifts automatically", type: "check", help: "When a staff member whose Discord is verified to their Roblox account joins your private server, a shift starts; it ends when they leave. Manual shifts are never touched." },
    { key: "auto_shift_type", label: "Shift type for automatic shifts", type: "select", options: Object.fromEntries([["", "First shift type"], ...d.shift_types.map((t) => [t, t])]) },
    { key: "modcall_alerts", label: "Alert staff about in-game mod calls", type: "check", help: "New unanswered in-game moderator calls appear in the dashboard bell (and optionally a channel)." },
    { key: "modcall_channel_id", label: "Also post mod calls in", type: "channel", half: true }, { key: "modcall_role_id", label: "Ping this role", type: "role", half: true }], d);
  clear(el, head("ER:LC automations", "Automations built only on what the official ER:LC API returns."),
    h("div", { class: "grid" }, h("div", { class: "col-7" }, card({ title: "Automations", icon: "zap", body: h("div", null, f.el, h("div", { class: "form-actions" },
      h("button", { class: "btn primary", onclick: () => act(() => api("/erlc/automation", { method: "PUT", body: f.get() }), "Automations saved.") }, icon("check"), "Save"))) })),
      h("div", { class: "col-5" }, card({ title: "Good to know", icon: "info", body: h("ul", { class: "plain-list" },
        h("li", null, "Auto shifts need staff to be in the Staff directory and verified with Roblox."), h("li", null, "ER:LC only reports mod calls and kill logs while the extra live sections are switched on and someone is in the server."),
        h("li", null, "Mod calls and kill logs can also go to log channels: Logging → Log routing (“In-game moderator calls”, “In-game kill log”).")) }))));
});

// ============================================================================ Weekly report
page("reports/weekly", "Weekly report", async (el) => {
  const d = await api("/reports/weekly");
  const f = form([{ key: "enabled", label: "Post a weekly report", type: "check" }, { key: "channel_id", label: "Channel", type: "channel" },
    { key: "weekday", label: "Day", type: "select", options: Object.fromEntries(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"].map((x, i) => [i, x])), half: true },
    { key: "hour", label: "Hour (UTC)", type: "number", min: 0, max: 23, half: true }], d);
  clear(el, head("Weekly report", "A once-a-week summary of your community, made only from recorded data."),
    h("div", { class: "grid" }, h("div", { class: "col-5" }, card({ title: "Schedule", icon: "calendar", body: h("div", null, f.el, h("div", { class: "form-actions" },
      h("button", { class: "btn ghost", onclick: () => act(() => api("/reports/weekly/send", { method: "POST", body: {} }), "Report posted.") }, "Send now"),
      h("button", { class: "btn primary", onclick: () => act(() => api("/reports/weekly", { method: "PUT", body: f.get() }), "Saved.") }, icon("check"), "Save"))) })),
      h("div", { class: "col-7" }, card({ title: "Preview (last 7 days)", icon: "eye", body: v6EmbedPreview(d.preview) }))));
});
