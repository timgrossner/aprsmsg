import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


@contextmanager
def _database(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


class MessageStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with _database(self.path) as db:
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
        return _database(self.path)

    def close(self):
        """Retained for callers; database connections are closed per operation."""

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
            """, (-1 if rejected else 1, from_call, to_call, message_id))

    def list_messages(self, limit=100, peer=None):
        query = "SELECT * FROM messages"
        args = []
        if peer:
            query += " WHERE from_call=? OR to_call=?"
            args.extend((peer.upper(), peer.upper()))
        query += " ORDER BY id ASC LIMIT ?"
        args.append(limit)
        with self._connect() as db:
            rows = db.execute(query, args).fetchall()
        return [dict(row) for row in rows]

    def find_message(self, number):
        with self._connect() as db:
            row = db.execute("SELECT * FROM messages ORDER BY id ASC LIMIT 1 OFFSET ?",
                             (number - 1,)).fetchone()
        return dict(row) if row else None

    def recent_stations(self, limit=50):
        with self._connect() as db:
            rows = db.execute("""
                SELECT peer FROM (
                    SELECT to_call AS peer, MAX(id) AS latest_id
                    FROM messages WHERE direction='sent' GROUP BY to_call
                    UNION ALL
                    SELECT from_call AS peer, MAX(id) AS latest_id
                    FROM messages WHERE direction='received' GROUP BY from_call
                ) GROUP BY peer ORDER BY MAX(latest_id) DESC LIMIT ?
            """, (limit,)).fetchall()
        return [row["peer"] for row in rows]

    def find_sent(self, message_id):
        with self._connect() as db:
            row = db.execute("""
                SELECT * FROM messages WHERE direction='sent' AND message_id=? ORDER BY id DESC LIMIT 1
            """, (message_id,)).fetchone()
        return dict(row) if row else None
