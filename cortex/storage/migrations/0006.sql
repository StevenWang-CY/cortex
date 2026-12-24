-- What went to Claude, for a week: every word, who got it, what came back and what that cost. A row
-- is written before its request leaves. While 'came' is empty, nobody knows yet what became of it.
-- 'micros' is in millionths of a dollar, and 'at_most' says that nobody knows what it was exactly.
CREATE TABLE claude_requests (
    id TEXT PRIMARY KEY,
    at_unix_ms INTEGER NOT NULL CHECK(at_unix_ms >= 0),
    rule TEXT NOT NULL,
    receiver TEXT NOT NULL,
    model TEXT NOT NULL,
    words TEXT NOT NULL,
    was_read INTEGER NOT NULL CHECK(was_read IN (0, 1)),
    came TEXT NOT NULL DEFAULT '',
    answer TEXT NOT NULL DEFAULT '',
    micros INTEGER NOT NULL CHECK(micros >= 0),
    at_most INTEGER NOT NULL DEFAULT 1 CHECK(at_most IN (0, 1))
) STRICT;
