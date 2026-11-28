-- Hive Dispatch v6.0 "Public Release": dashboard access control, Moderator Panel join codes, DM applications,
-- ban appeals and update announcements. Only adds tables and columns: nothing existing is changed or dropped.

-- ---------------------------------------------------------------- custom permission groups
CREATE TABLE IF NOT EXISTS access_groups (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id     INTEGER NOT NULL,
    name         TEXT NOT NULL,
    description  TEXT,
    color        TEXT,
    permissions  TEXT NOT NULL DEFAULT '[]',   -- JSON list of permission keys
    role_ids     TEXT NOT NULL DEFAULT '[]',   -- JSON list of linked Discord role IDs (synced live from Discord)
    position     INTEGER NOT NULL DEFAULT 0,
    created_by   INTEGER,
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE (guild_id, name COLLATE NOCASE)
);

-- People given a group directly (by a join code or by an owner) rather than through a Discord role.
CREATE TABLE IF NOT EXISTS access_members (
    guild_id     INTEGER NOT NULL,
    user_id      INTEGER NOT NULL,
    group_id     INTEGER NOT NULL REFERENCES access_groups(id) ON DELETE CASCADE,
    source       TEXT NOT NULL DEFAULT 'manual',  -- manual | join_code
    code_id      INTEGER,
    added_by     INTEGER,
    added_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY (guild_id, user_id, group_id)
);
CREATE INDEX IF NOT EXISTS idx_access_members_user ON access_members(guild_id, user_id);

-- Staff join codes. Only a SHA-256 hash is stored; the code itself is shown once, when it is created.
CREATE TABLE IF NOT EXISTS staff_join_codes (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id     INTEGER NOT NULL,
    code_hash    TEXT NOT NULL UNIQUE,
    hint         TEXT NOT NULL,                -- last 4 characters, to tell codes apart
    group_id     INTEGER NOT NULL REFERENCES access_groups(id) ON DELETE CASCADE,
    label        TEXT,
    max_uses     INTEGER,                      -- NULL = unlimited, 1 = single use
    uses         INTEGER NOT NULL DEFAULT 0,
    expires_at   TEXT,
    revoked_at   TEXT,
    revoked_by   INTEGER,
    created_by   INTEGER,
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_join_codes_guild ON staff_join_codes(guild_id, id);

CREATE TABLE IF NOT EXISTS staff_join_redemptions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    code_id      INTEGER NOT NULL,
    guild_id     INTEGER NOT NULL,
    user_id      INTEGER NOT NULL,
    redeemed_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_join_redemptions ON staff_join_redemptions(guild_id, code_id);

-- ---------------------------------------------------------------- applications answered in DMs
ALTER TABLE application_forms ADD COLUMN answer_mode TEXT NOT NULL DEFAULT 'form';   -- form | dm | both
ALTER TABLE application_forms ADD COLUMN block_duplicates INTEGER NOT NULL DEFAULT 1;
ALTER TABLE applications ADD COLUMN method TEXT NOT NULL DEFAULT 'form';              -- form | dm | dashboard

CREATE TABLE IF NOT EXISTS application_dm_sessions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id     INTEGER NOT NULL,
    form_id      INTEGER NOT NULL,
    user_id      INTEGER NOT NULL,
    step         INTEGER NOT NULL DEFAULT 0,
    answers      TEXT NOT NULL DEFAULT '{}',
    role_ids     TEXT NOT NULL DEFAULT '[]',
    status       TEXT NOT NULL DEFAULT 'active',  -- active | submitted | cancelled | expired | failed
    application_number INTEGER,
    started_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
-- A DM has no server attached, so a person can only answer one DM application at a time.
CREATE UNIQUE INDEX IF NOT EXISTS idx_dm_app_active ON application_dm_sessions(user_id) WHERE status = 'active';

-- ---------------------------------------------------------------- ban appeals
CREATE TABLE IF NOT EXISTS ban_appeals (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id     INTEGER NOT NULL,
    number       INTEGER NOT NULL,
    user_id      INTEGER NOT NULL,
    username     TEXT,
    ban_reason   TEXT,
    answers      TEXT NOT NULL DEFAULT '[]',
    status       TEXT NOT NULL DEFAULT 'open',    -- open | approved | denied
    reviewer_id  INTEGER,
    decision_note TEXT,
    unban_result TEXT,
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    decided_at   TEXT,
    UNIQUE (guild_id, number)
);
CREATE INDEX IF NOT EXISTS idx_appeals_user ON ban_appeals(guild_id, user_id);

-- ---------------------------------------------------------------- update announcements (never sent without approval)
CREATE TABLE IF NOT EXISTS update_announcements (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    version      TEXT NOT NULL UNIQUE,
    title        TEXT NOT NULL,
    summary      TEXT NOT NULL DEFAULT '[]',     -- JSON list of bullet points
    footer       TEXT,
    status       TEXT NOT NULL DEFAULT 'draft',  -- draft | sending | sent | cancelled
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    approved_by  INTEGER,
    approved_at  TEXT,
    finished_at  TEXT
);

CREATE TABLE IF NOT EXISTS update_deliveries (
    announcement_id INTEGER NOT NULL REFERENCES update_announcements(id) ON DELETE CASCADE,
    owner_id     INTEGER NOT NULL,
    guild_ids    TEXT NOT NULL DEFAULT '[]',
    status       TEXT NOT NULL,                  -- sent | dm_closed | failed | opted_out
    error        TEXT,
    at           TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY (announcement_id, owner_id)
);
