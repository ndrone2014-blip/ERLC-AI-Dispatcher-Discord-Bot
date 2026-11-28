-- v6.1 "Speed" update: indexes for the queries dispatch runs on every request.
CREATE INDEX IF NOT EXISTS idx_ai_usage_at ON ai_usage(at);
CREATE INDEX IF NOT EXISTS idx_ai_usage_guild_at ON ai_usage(guild_id, at);
CREATE INDEX IF NOT EXISTS idx_announcements_played ON announcements(guild_id, kind, status, played_at);
