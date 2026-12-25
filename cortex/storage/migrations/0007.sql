-- What the camera saw of somebody at work, five minutes at a time, if they have switched that on.
-- Where something is NULL, nobody can tell.
CREATE TABLE estimate_seen (
    start_unix_ms INTEGER PRIMARY KEY CHECK(start_unix_ms >= 0 AND start_unix_ms % 300000 = 0),
    -- The camera was open for so long, and there was enough light.
    looked_seconds INTEGER NOT NULL CHECK(looked_seconds BETWEEN 1 AND 600),
    -- In hundredths: for how much of that somebody was there, and for how much of that they looked at
    -- a screen.
    there INTEGER NOT NULL CHECK(there BETWEEN 0 AND 100),
    at_screen INTEGER CHECK(at_screen BETWEEN 0 AND 100),
    -- So many a minute, in tenths.
    pulse INTEGER CHECK(pulse > 0),
    breathing INTEGER CHECK(breathing > 0),
    -- For how much of the time their eyes were closed, blinks and all, in thousandths.
    eyes_closed INTEGER CHECK(eyes_closed BETWEEN 0 AND 1000)
) STRICT;

-- Somebody can also say that a stretch was as usual.
CREATE TABLE estimate_said_anew (
    start_unix_ms INTEGER NOT NULL CHECK(start_unix_ms >= 0),
    end_unix_ms INTEGER NOT NULL CHECK(end_unix_ms > start_unix_ms),
    answer TEXT NOT NULL CHECK(answer IN ('hard', 'usual', 'easy', 'not one thing')),
    said_at_unix_ms INTEGER NOT NULL CHECK(said_at_unix_ms >= 0),
    PRIMARY KEY(start_unix_ms, end_unix_ms, answer)
) STRICT;
INSERT INTO estimate_said_anew SELECT * FROM estimate_said;
DROP TABLE estimate_said;
ALTER TABLE estimate_said_anew RENAME TO estimate_said;
