-- What this Mac has written down about its link with others: who belongs, the sealed entries of
-- every Mac, and what they add up to. The keys are in the Keychain and not in here. Under
-- 'purses' stands what was used of the limits, also on a Mac that is linked to no other.
CREATE TABLE link_kept (
    name TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    value_sha256 TEXT NOT NULL CHECK(length(value_sha256) = 64)
) STRICT;
