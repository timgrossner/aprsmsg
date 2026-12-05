import tempfile
import unittest
from pathlib import Path

from aprsmsg.store import MessageStore


class MessageStoreTests(unittest.TestCase):
    def test_recent_stations_returns_unique_other_callsigns_most_recent_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MessageStore(Path(tmp) / "messages.sqlite3")
            store.save_received("W1ABC", "N0CALL", "one", "1", "raw1")
            store.save_received("K0XYZ", "N0CALL", "two", "2", "raw2")
            store.save_sent("N0CALL", "W1ABC", "three", "3", "raw3")
            self.assertEqual(store.recent_stations(), ["W1ABC", "K0XYZ"])

    def test_list_messages_can_filter_peer(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MessageStore(Path(tmp) / "messages.sqlite3")
            store.save_received("W1ABC", "N0CALL", "one", None, "raw1")
            store.save_received("K0XYZ", "N0CALL", "two", None, "raw2")
            self.assertEqual(len(store.list_messages(peer="W1ABC")), 1)

    def test_find_message_uses_local_display_number(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MessageStore(Path(tmp) / "messages.sqlite3")
            store.save_received("W1ABC", "N0CALL", "one", "7", "raw1")
            self.assertEqual(store.find_message(1)["text"], "one")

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
