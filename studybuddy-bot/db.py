"""SQLite: hồ sơ nhóm, bộ nhớ hội thoại AI theo kênh, giới hạn lượt hỏi."""
import sqlite3
from datetime import date

DB_PATH = "studybuddy.db"
_conn = sqlite3.connect(DB_PATH)
_conn.row_factory = sqlite3.Row
_conn.executescript("""
CREATE TABLE IF NOT EXISTS groups (
    channel_id INTEGER PRIMARY KEY,
    name       TEXT,
    subject    TEXT DEFAULT '',
    goal       TEXT DEFAULT '',
    schedule   TEXT DEFAULT '',
    language   TEXT DEFAULT 'English',
    notes      TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS memory (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id INTEGER,
    role       TEXT,          -- 'user' | 'assistant'
    content    TEXT
);
CREATE TABLE IF NOT EXISTS usage (
    user_id INTEGER, day TEXT, count INTEGER,
    PRIMARY KEY (user_id, day)
);
""")
_conn.commit()

PROFILE_FIELDS = ("subject", "goal", "schedule", "language", "notes")


def get_group(channel_id: int, default_name: str = "") -> dict:
    row = _conn.execute("SELECT * FROM groups WHERE channel_id=?", (channel_id,)).fetchone()
    if row is None:
        _conn.execute("INSERT INTO groups(channel_id, name) VALUES (?, ?)", (channel_id, default_name))
        _conn.commit()
        return get_group(channel_id)
    return dict(row)


def update_group(channel_id: int, **fields):
    fields = {k: v for k, v in fields.items() if k in PROFILE_FIELDS and v is not None}
    if not fields:
        return
    sets = ", ".join(f"{k}=?" for k in fields)
    _conn.execute(f"UPDATE groups SET {sets} WHERE channel_id=?", (*fields.values(), channel_id))
    _conn.commit()


def add_memory(channel_id: int, role: str, content: str):
    _conn.execute("INSERT INTO memory(channel_id, role, content) VALUES (?, ?, ?)", (channel_id, role, content))
    _conn.commit()


def recent_memory(channel_id: int, limit: int) -> list[dict]:
    rows = _conn.execute(
        "SELECT role, content FROM memory WHERE channel_id=? ORDER BY id DESC LIMIT ?",
        (channel_id, limit)).fetchall()
    msgs = [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]
    # API yêu cầu tin đầu tiên là của user
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    return msgs


def clear_memory(channel_id: int):
    _conn.execute("DELETE FROM memory WHERE channel_id=?", (channel_id,))
    _conn.commit()


def use_quota(user_id: int, limit: int) -> int | None:
    """Trừ 1 lượt. Trả về số lượt còn lại, hoặc None nếu đã hết."""
    today = date.today().isoformat()
    row = _conn.execute("SELECT count FROM usage WHERE user_id=? AND day=?", (user_id, today)).fetchone()
    used = row["count"] if row else 0
    if used >= limit:
        return None
    _conn.execute("INSERT OR REPLACE INTO usage(user_id, day, count) VALUES (?, ?, ?)", (user_id, today, used + 1))
    _conn.commit()
    return limit - used - 1
