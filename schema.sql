-- ExamPace database schema (SQLite)

CREATE TABLE IF NOT EXISTS users (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    username    TEXT NOT NULL UNIQUE,
    hash        TEXT NOT NULL,
    daily_hours REAL NOT NULL DEFAULT 4 CHECK (daily_hours >= 0.5 AND daily_hours <= 12)
);

CREATE TABLE IF NOT EXISTS courses (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    code       TEXT NOT NULL,
    title      TEXT,
    units      INTEGER NOT NULL CHECK (units BETWEEN 1 AND 6),
    exam_date  TEXT NOT NULL,               -- YYYY-MM-DD
    difficulty INTEGER NOT NULL CHECK (difficulty BETWEEN 1 AND 5),
    confidence INTEGER NOT NULL CHECK (confidence BETWEEN 1 AND 5)
);

CREATE TABLE IF NOT EXISTS sessions (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    course_id INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    date      TEXT NOT NULL,                -- YYYY-MM-DD
    minutes   INTEGER NOT NULL CHECK (minutes > 0 AND minutes % 15 = 0),
    status    TEXT NOT NULL DEFAULT 'planned' CHECK (status IN ('planned', 'done', 'missed'))
);

CREATE INDEX IF NOT EXISTS idx_sessions_user_date ON sessions (user_id, date);
CREATE INDEX IF NOT EXISTS idx_courses_user ON courses (user_id);
