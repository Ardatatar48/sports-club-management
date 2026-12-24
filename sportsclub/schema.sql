-- The eight tables of the system. Dates are ISO text (YYYY-MM-DD), times HH:MM.

-- One admin account only, so the id is always 1.
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY CHECK (id = 1),
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS members (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name   TEXT NOT NULL,
    email       TEXT NOT NULL UNIQUE COLLATE NOCASE,
    phone       TEXT NOT NULL,
    birth_date  TEXT,
    joined_on   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS trainers (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name   TEXT NOT NULL,
    specialty   TEXT NOT NULL,
    email       TEXT NOT NULL UNIQUE COLLATE NOCASE,
    phone       TEXT NOT NULL
);

-- A session with a member_id is a private training: only that member sees it,
-- and it is removed with them. Other sessions are for the whole club.
CREATE TABLE IF NOT EXISTS training_sessions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    title         TEXT NOT NULL,
    session_date  TEXT NOT NULL,
    start_time    TEXT NOT NULL,
    end_time      TEXT NOT NULL,
    trainer_id    INTEGER REFERENCES trainers (id),
    status        TEXT NOT NULL DEFAULT 'Scheduled'
                  CHECK (status IN ('Scheduled', 'Cancelled')),
    member_id     INTEGER REFERENCES members (id) ON DELETE CASCADE,
    advice        TEXT NOT NULL DEFAULT '',
    CHECK (end_time > start_time)
);

CREATE TABLE IF NOT EXISTS membership_plans (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    name           TEXT NOT NULL UNIQUE COLLATE NOCASE,
    period         TEXT NOT NULL CHECK (period IN ('Monthly', '3-Month', 'Yearly')),
    duration_days  INTEGER NOT NULL CHECK (duration_days IN (30, 90, 365)),
    price          REAL NOT NULL CHECK (price >= 0)
);

-- A member has at most one membership; renewing moves its end date.
-- Active / Expired is not stored: it is worked out from end_date, so it can
-- never be out of date.
CREATE TABLE IF NOT EXISTS memberships (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    member_id   INTEGER NOT NULL UNIQUE REFERENCES members (id) ON DELETE CASCADE,
    plan_id     INTEGER NOT NULL REFERENCES membership_plans (id),
    start_date  TEXT NOT NULL,
    end_date    TEXT NOT NULL
);

-- Logins for members and trainers. Each one belongs to exactly one person and
-- is removed with them. The admin is not here, but in users.
CREATE TABLE IF NOT EXISTS accounts (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    username       TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash  TEXT NOT NULL,
    member_id      INTEGER UNIQUE REFERENCES members (id) ON DELETE CASCADE,
    trainer_id     INTEGER UNIQUE REFERENCES trainers (id) ON DELETE CASCADE,
    CHECK ((member_id IS NULL) != (trainer_id IS NULL))
);

-- A member asks a trainer for a private training. Accepting the request adds
-- the session to training_sessions.
CREATE TABLE IF NOT EXISTS training_requests (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    member_id     INTEGER NOT NULL REFERENCES members (id) ON DELETE CASCADE,
    trainer_id    INTEGER NOT NULL REFERENCES trainers (id) ON DELETE CASCADE,
    title         TEXT NOT NULL,
    session_date  TEXT NOT NULL,
    start_time    TEXT NOT NULL,
    end_time      TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'Pending'
                  CHECK (status IN ('Pending', 'Accepted', 'Declined')),
    -- What Qwen made of the title: the sport, and the club's lesson for it.
    -- No sport means it was not asked; a sport without a lesson, that no trainer teaches it.
    sport         TEXT,
    lesson        TEXT,
    forwarded_by  INTEGER REFERENCES trainers (id),
    -- 1 while the member has not closed the notice about the forwarding.
    notice_open   INTEGER NOT NULL DEFAULT 0,
    CHECK (end_time > start_time)
);
