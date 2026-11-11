"""SQLite cho StudyBuddy: người dùng, nhóm, thành viên, buổi học, điểm danh, sự kiện, bộ nhớ AI, lượt hỏi.

Mỗi nhóm có id riêng trong database; kênh Discord chỉ là thuộc tính của nhóm (channel_id).
Phiên bản schema lưu trong PRAGMA user_version. Khi mở database cũ, file được sao lưu rồi chuyển dữ liệu sang.
"""
import json
import os
import shutil
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Việt Nam không đổi giờ theo mùa nên dùng độ lệch cố định UTC+7 (không cần cài thêm thư viện múi giờ).
VN_TZ = timezone(timedelta(hours=7))
SCHEMA_VERSION = 1

# Database nằm cạnh file này, dù bot được chạy từ thư mục nào (quan trọng khi chạy trên VPS).
DB_PATH = Path(os.getenv("STUDYBUDDY_DB", Path(__file__).with_name("studybuddy.db")))

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id      INTEGER PRIMARY KEY,           -- Discord user id
    display_name TEXT,
    created_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS groups (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    name             TEXT NOT NULL,             -- G-001 ...
    level            TEXT,                      -- 'High School' | 'University'
    channel_id       INTEGER UNIQUE,            -- kênh chat của nhóm
    voice_channel_id INTEGER,
    role_id          INTEGER,
    owner_id         INTEGER,                   -- trưởng nhóm
    subject          TEXT NOT NULL DEFAULT '',
    goal             TEXT NOT NULL DEFAULT '',
    schedule         TEXT NOT NULL DEFAULT '',
    language         TEXT NOT NULL DEFAULT 'English',
    notes            TEXT NOT NULL DEFAULT '',
    status           TEXT NOT NULL DEFAULT 'active',   -- creating | active | archived | failed
    created_at       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memberships (
    group_id  INTEGER NOT NULL REFERENCES groups(id),
    user_id   INTEGER NOT NULL REFERENCES users(user_id),
    role      TEXT NOT NULL DEFAULT 'member',  -- leader | member
    joined_at TEXT NOT NULL,
    left_at   TEXT,                             -- NULL = vẫn trong nhóm
    PRIMARY KEY (group_id, user_id)
);
CREATE TABLE IF NOT EXISTS sessions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id     INTEGER NOT NULL REFERENCES groups(id),
    scheduled_at TEXT,                          -- giờ đã hẹn (nếu có)
    started_at   TEXT,
    ended_at     TEXT
);
CREATE TABLE IF NOT EXISTS attendance (
    session_id INTEGER NOT NULL REFERENCES sessions(id),
    user_id    INTEGER NOT NULL REFERENCES users(user_id),
    rsvp       TEXT,                            -- yes | no | NULL
    minutes    INTEGER NOT NULL DEFAULT 0,      -- số phút có mặt trong phòng voice
    PRIMARY KEY (session_id, user_id)
);
CREATE TABLE IF NOT EXISTS events (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    ts       TEXT NOT NULL,
    type     TEXT NOT NULL,                     -- group_created, member_added, ai_question, ...
    user_id  INTEGER,
    group_id INTEGER,
    data     TEXT                               -- JSON thêm
);
CREATE TABLE IF NOT EXISTS memory (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id   INTEGER NOT NULL REFERENCES groups(id),
    role       TEXT NOT NULL,                   -- 'user' | 'assistant'
    content    TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS usage (
    user_id INTEGER NOT NULL,
    day     TEXT NOT NULL,                      -- ngày theo giờ Việt Nam
    count   INTEGER NOT NULL,
    PRIMARY KEY (user_id, day)
);
CREATE INDEX IF NOT EXISTS idx_memory_group ON memory(group_id, id);
CREATE INDEX IF NOT EXISTS idx_events_type  ON events(type, ts);
CREATE INDEX IF NOT EXISTS idx_members_user ON memberships(user_id);
"""

PROFILE_FIELDS = ("subject", "goal", "schedule", "language", "notes")


def now() -> str:
    return datetime.now(VN_TZ).isoformat(timespec="seconds")


def today() -> str:
    return datetime.now(VN_TZ).date().isoformat()


# ───────────────────────── khởi tạo & chuyển dữ liệu ─────────────────────────
def _columns(conn, table: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def _migrate_v0(conn) -> None:
    """Database cũ: groups dùng channel_id làm khoá chính, memory gắn theo channel_id."""
    backup = DB_PATH.with_name(f"{DB_PATH.stem}.backup-{datetime.now(VN_TZ):%Y%m%d-%H%M%S}.db")
    shutil.copy2(DB_PATH, backup)
    print(f"[db] Đã sao lưu database cũ: {backup.name}")

    conn.executescript("""
        ALTER TABLE groups RENAME TO groups_v0;
        ALTER TABLE memory RENAME TO memory_v0;
        ALTER TABLE usage  RENAME TO usage_v0;
    """)
    conn.executescript(SCHEMA)
    ts = now()
    for g in conn.execute("SELECT * FROM groups_v0 ORDER BY name").fetchall():
        cur = conn.execute(
            "INSERT INTO groups(name, channel_id, subject, goal, schedule, language, notes, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (g["name"], g["channel_id"], g["subject"] or "", g["goal"] or "", g["schedule"] or "",
             g["language"] or "English", g["notes"] or "", ts))
        conn.execute(
            "INSERT INTO memory(group_id, role, content, created_at)"
            " SELECT ?, role, content, ? FROM memory_v0 WHERE channel_id=? ORDER BY id",
            (cur.lastrowid, ts, g["channel_id"]))
    conn.execute("INSERT INTO usage SELECT user_id, day, count FROM usage_v0")
    conn.executescript("DROP TABLE groups_v0; DROP TABLE memory_v0; DROP TABLE usage_v0;")
    print("[db] Đã chuyển dữ liệu sang schema mới. Thông tin role/voice/level của nhóm cũ sẽ được bổ sung khi bot khởi động.")


def _connect() -> sqlite3.Connection:
    is_new = not DB_PATH.exists()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version < SCHEMA_VERSION:
        with conn:  # lỗi giữa chừng khi chuyển dữ liệu: khôi phục từ file .backup-*.db
            if not is_new and "channel_id" in _columns(conn, "groups") and "id" not in _columns(conn, "groups"):
                _migrate_v0(conn)
            else:
                conn.executescript(SCHEMA)
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    return conn


_conn = _connect()


# ───────────────────────── người dùng & sự kiện ─────────────────────────
def upsert_user(user_id: int, display_name: str) -> None:
    _conn.execute(
        "INSERT INTO users(user_id, display_name, created_at) VALUES (?, ?, ?)"
        " ON CONFLICT(user_id) DO UPDATE SET display_name=excluded.display_name",
        (user_id, display_name, now()))
    _conn.commit()


def log_event(type_: str, user_id: int | None = None, group_id: int | None = None, **data) -> None:
    """Ghi lại mọi hành động quan trọng – nguồn số liệu để đo retention khi pilot."""
    _conn.execute("INSERT INTO events(ts, type, user_id, group_id, data) VALUES (?, ?, ?, ?, ?)",
                  (now(), type_, user_id, group_id, json.dumps(data, ensure_ascii=False) if data else None))
    _conn.commit()


# ───────────────────────── nhóm ─────────────────────────
def group_by_channel(channel_id: int) -> dict | None:
    """Nhóm đang hoạt động gắn với kênh này, hoặc None nếu kênh không phải kênh nhóm."""
    row = _conn.execute("SELECT * FROM groups WHERE channel_id=? AND status='active'", (channel_id,)).fetchone()
    return dict(row) if row else None


def groups_missing_discord_info() -> list[dict]:
    """Nhóm chuyển từ database cũ còn thiếu role/voice/level."""
    rows = _conn.execute("SELECT * FROM groups WHERE status='active' AND (role_id IS NULL OR level IS NULL)")
    return [dict(r) for r in rows]


def reserve_group(level: str, owner_id: int) -> dict:
    """Giữ chỗ cho nhóm mới (trạng thái 'creating') và đặt tên G-xxx.

    Số thứ tự = số lớn nhất trong các nhóm đang hoạt động/đang tạo + 1, nên lần tạo thất bại
    hay nhóm đã xoá không làm nhảy số. id trong database vẫn tăng dần và không bao giờ dùng lại.
    """
    top = _conn.execute("SELECT MAX(CAST(SUBSTR(name, 3) AS INTEGER)) FROM groups"
                        " WHERE status IN ('active', 'creating') AND name LIKE 'G-%'").fetchone()[0]
    name = f"G-{(top or 0) + 1:03d}"
    cur = _conn.execute("INSERT INTO groups(name, level, owner_id, status, created_at) VALUES (?, ?, ?, 'creating', ?)",
                        (name, level, owner_id, now()))
    _conn.commit()
    return {"id": cur.lastrowid, "name": name}


def active_groups() -> list[dict]:
    return [dict(r) for r in _conn.execute("SELECT * FROM groups WHERE status='active'")]


def activate_group(group_id: int, channel_id: int, voice_channel_id: int, role_id: int) -> None:
    _conn.execute("UPDATE groups SET channel_id=?, voice_channel_id=?, role_id=?, status='active' WHERE id=?",
                  (channel_id, voice_channel_id, role_id, group_id))
    _conn.commit()


def set_group_discord_info(group_id: int, **fields) -> None:
    allowed = {k: v for k, v in fields.items() if k in ("level", "role_id", "voice_channel_id") and v is not None}
    if allowed:
        sets = ", ".join(f"{k}=?" for k in allowed)
        _conn.execute(f"UPDATE groups SET {sets} WHERE id=?", (*allowed.values(), group_id))
        _conn.commit()


def set_group_status(group_id: int, status: str) -> None:
    _conn.execute("UPDATE groups SET status=? WHERE id=?", (status, group_id))
    _conn.commit()


def update_group(group_id: int, **fields) -> None:
    fields = {k: v for k, v in fields.items() if k in PROFILE_FIELDS and v is not None}
    if not fields:
        return
    sets = ", ".join(f"{k}=?" for k in fields)
    _conn.execute(f"UPDATE groups SET {sets} WHERE id=?", (*fields.values(), group_id))
    _conn.commit()


def get_group(group_id: int) -> dict | None:
    row = _conn.execute("SELECT * FROM groups WHERE id=?", (group_id,)).fetchone()
    return dict(row) if row else None


# ───────────────────────── thành viên ─────────────────────────
def add_member(group_id: int, user_id: int, display_name: str, role: str = "member") -> bool:
    """Thêm (hoặc thêm lại) thành viên. Trả về False nếu người đó đang ở trong nhóm rồi."""
    upsert_user(user_id, display_name)
    row = _conn.execute("SELECT left_at FROM memberships WHERE group_id=? AND user_id=?", (group_id, user_id)).fetchone()
    if row and row["left_at"] is None:
        return False
    _conn.execute(
        "INSERT INTO memberships(group_id, user_id, role, joined_at) VALUES (?, ?, ?, ?)"
        " ON CONFLICT(group_id, user_id) DO UPDATE SET role=excluded.role, joined_at=excluded.joined_at, left_at=NULL",
        (group_id, user_id, role, now()))
    _conn.commit()
    return True


def active_member_count(group_id: int) -> int:
    return _conn.execute("SELECT COUNT(*) FROM memberships WHERE group_id=? AND left_at IS NULL",
                         (group_id,)).fetchone()[0]


# ───────────────────────── bộ nhớ AI ─────────────────────────
def add_memory(group_id: int, role: str, content: str) -> None:
    _conn.execute("INSERT INTO memory(group_id, role, content, created_at) VALUES (?, ?, ?, ?)",
                  (group_id, role, content, now()))
    _conn.commit()


def recent_memory(group_id: int, limit: int) -> list[dict]:
    rows = _conn.execute("SELECT role, content FROM memory WHERE group_id=? ORDER BY id DESC LIMIT ?",
                         (group_id, limit)).fetchall()
    msgs = [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]
    while msgs and msgs[0]["role"] != "user":  # API yêu cầu tin đầu tiên là của user
        msgs.pop(0)
    return msgs


def clear_memory(group_id: int) -> None:
    _conn.execute("DELETE FROM memory WHERE group_id=?", (group_id,))
    _conn.commit()


# ───────────────────────── lượt hỏi AI ─────────────────────────
def quota_left(user_id: int, limit: int) -> int:
    """Số lượt còn lại hôm nay (giờ Việt Nam). Chỉ xem, không trừ."""
    row = _conn.execute("SELECT count FROM usage WHERE user_id=? AND day=?", (user_id, today())).fetchone()
    return max(limit - (row["count"] if row else 0), 0)


def consume_quota(user_id: int) -> None:
    """Trừ 1 lượt. Chỉ gọi sau khi AI đã trả lời thành công."""
    _conn.execute("INSERT INTO usage(user_id, day, count) VALUES (?, ?, 1)"
                  " ON CONFLICT(user_id, day) DO UPDATE SET count = count + 1", (user_id, today()))
    _conn.commit()
