import unittest

from aprsmsg.client import AprsMonitor
from aprsmsg.store import MessageStore


class FakeApp:
    def __init__(self):
        self.sent = []

    def send_unproto(self, port, source, destination, info, via=None):
        self.sent.append((port, source, destination, info, via))


class MonitorTests(unittest.TestCase):
    def test_records_incoming_message_and_sends_ack_for_numbered_message(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            store = MessageStore(Path(tmp) / "messages.sqlite3")
            app = FakeApp()
            monitor = AprsMonitor("N0CALL", app, store)
            monitor.monitored_unproto(0, "W1ABC", "APRS", "", b":N0CALL   :Hi{42")
            self.assertEqual(app.sent, [(0, "N0CALL", "APRS", ":W1ABC    :ack42", None)])
            row = store.list_messages()[0]
            self.assertEqual(row["from_call"], "W1ABC")
            self.assertEqual(row["text"], "Hi")

    def test_updates_sent_message_acknowledgement(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            store = MessageStore(Path(tmp) / "messages.sqlite3")
            store.save_sent("N0CALL", "W1ABC", "hello", "42", ":W1ABC    :hello{42")
            monitor = AprsMonitor("N0CALL", FakeApp(), store)
            monitor.monitored_unproto(0, "W1ABC", "APRS", "", b":N0CALL   :ack42")
            self.assertEqual(store.list_messages()[0]["acknowledged"], 1)

    def test_ignores_messages_not_addressed_to_this_station(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            store = MessageStore(Path(tmp) / "messages.sqlite3")
            app = FakeApp()
            monitor = AprsMonitor("N0CALL", app, store)
            monitor.monitored_unproto(0, "W1ABC", "APRS", "", b":OTHER   :Private text{1")
            self.assertEqual(store.list_messages(), [])
            self.assertEqual(app.sent, [])


if __name__ == "__main__":
    unittest.main()
