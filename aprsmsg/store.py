import sqlite3
from datetime import datetime, timezone
from pathlib import Path


class MessageStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY,
                    direction TEXT NOT NULL CHECK(direction IN ('sent','received')),
                    from_call TEXT NOT NULL,
                    to_call TEXT NOT NULL,
                    text TEXT NOT NULL,
                    message_id TEXT,
                    packet TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    acknowledged INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(direction, from_call, to_call, message_id, text)
                )
            """)

    def _connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def save_received(self, from_call, to_call, text, message_id, packet):
        with self._connect() as db:
            db.execute("""
                INSERT OR IGNORE INTO messages
                    (direction, from_call, to_call, text, message_id, packet, received_at)
                VALUES ('received', ?, ?, ?, ?, ?, ?)
            """, (from_call, to_call, text, message_id, packet, self._now()))

    def save_sent(self, from_call, to_call, text, message_id, packet):
        with self._connect() as db:
            db.execute("""
                INSERT OR REPLACE INTO messages
                    (direction, from_call, to_call, text, message_id, packet, received_at, acknowledged)
                VALUES ('sent', ?, ?, ?, ?, ?, ?, 0)
            """, (from_call, to_call, text, message_id, packet, self._now()))

    def mark_ack(self, from_call, to_call, message_id, rejected=False):
        with self._connect() as db:
            db.execute("""
                UPDATE messages SET acknowledged = ?
                WHERE direction='sent' AND from_call=? AND to_call=? AND message_id=?
            """, (-1 if rejected else 1, to_call, from_call, message_id))

    def list_messages(self, limit=100):
        with self._connect() as db:
            rows = db.execute("SELECT * FROM messages ORDER BY id ASC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def find_sent(self, message_id):
        with self._connect() as db:
            row = db.execute("""
                SELECT * FROM messages WHERE direction='sent' AND message_id=? ORDER BY id DESC LIMIT 1
            """, (message_id,)).fetchone()
        return dict(row) if row else None
