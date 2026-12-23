CREATE TABLE estimate_fives (
    start_unix_ms INTEGER PRIMARY KEY CHECK(start_unix_ms >= 0 AND start_unix_ms % 300000 = 0),
    undivided INTEGER NOT NULL CHECK(undivided BETWEEN 1 AND 100),
    -- Most of it went to mail, chat, a film or a game.
    aside INTEGER NOT NULL CHECK(aside IN (0, 1))
) STRICT;

CREATE TABLE estimate_pieces (
    start_unix_ms INTEGER NOT NULL CHECK(start_unix_ms >= 0),
    end_unix_ms INTEGER NOT NULL CHECK(end_unix_ms >= start_unix_ms),
    known_seconds INTEGER NOT NULL CHECK(known_seconds >= 0),
    thing_digest TEXT NOT NULL,
    -- Of one that still goes on: until when somebody may come back to it, and the work that
    -- their tools belong to. 0 and empty once it is over.
    open_until_unix_ms INTEGER NOT NULL CHECK(open_until_unix_ms >= 0),
    home_digest TEXT NOT NULL,
    PRIMARY KEY(start_unix_ms, end_unix_ms)
) STRICT;

CREATE TABLE estimate_hard (
    start_unix_ms INTEGER NOT NULL CHECK(start_unix_ms >= 0),
    end_unix_ms INTEGER NOT NULL CHECK(end_unix_ms >= start_unix_ms),
    fact TEXT NOT NULL CHECK(fact IN ('same error', 'failed attempts')),
    number INTEGER NOT NULL CHECK(number > 0),
    open INTEGER NOT NULL CHECK(open IN (0, 1)),
    PRIMARY KEY(start_unix_ms, end_unix_ms, fact, number)
) STRICT;

CREATE TABLE estimate_said (
    start_unix_ms INTEGER NOT NULL CHECK(start_unix_ms >= 0),
    end_unix_ms INTEGER NOT NULL CHECK(end_unix_ms > start_unix_ms),
    answer TEXT NOT NULL CHECK(answer IN ('hard', 'easy', 'not one thing')),
    said_at_unix_ms INTEGER NOT NULL CHECK(said_at_unix_ms >= 0),
    PRIMARY KEY(start_unix_ms, end_unix_ms, answer)
) STRICT;

-- What versions up to 0.6 measured of somebody with the camera, and nobody reads any more.
DROP TABLE active_calibration;
DROP TABLE calibration_profiles;
DROP TABLE analytics_events;
