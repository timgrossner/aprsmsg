import tempfile
import unittest
from pathlib import Path

from aprsmsg.store import MessageStore


class MessageStoreTests(unittest.TestCase):
    def test_saves_and_lists_received_messages_oldest_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MessageStore(Path(tmp) / "messages.sqlite3")
            store.save_received("W1ABC", "N0CALL", "Hello", "12", "raw packet")
            store.save_received("K0XYZ", "N0CALL", "Second", None, "other packet")
            rows = store.list_messages()
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["from_call"], "W1ABC")
            self.assertEqual(rows[0]["text"], "Hello")
            self.assertEqual(rows[0]["message_id"], "12")
            self.assertEqual(rows[1]["from_call"], "K0XYZ")

    def test_duplicate_received_message_is_not_saved_twice(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MessageStore(Path(tmp) / "messages.sqlite3")
            store.save_received("W1ABC", "N0CALL", "Hello", "12", "raw")
            store.save_received("W1ABC", "N0CALL", "Hello", "12", "raw")
            self.assertEqual(len(store.list_messages()), 1)

    def test_saves_and_lists_sent_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MessageStore(Path(tmp) / "messages.sqlite3")
            store.save_sent("N0CALL", "W1ABC", "Hello", "12", ":W1ABC    :Hello{12")
            row = store.list_messages()[0]
            self.assertEqual(row["direction"], "sent")
            self.assertEqual(row["to_call"], "W1ABC")


if __name__ == "__main__":
    unittest.main()
