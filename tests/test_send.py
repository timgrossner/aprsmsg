import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aprsmsg.client import AprsClient
from aprsmsg.store import MessageStore


class FakeApp:
    def __init__(self):
        self.sent = []

    def use_monitor(self, monitor):
        self.monitor = monitor

    def send_unproto(self, *args, **kwargs):
        self.sent.append((args, kwargs))

    def start(self, host, port):
        pass

    @property
    def enable_monitoring(self):
        return True

    @enable_monitoring.setter
    def enable_monitoring(self, value):
        pass

    def register_callsigns(self, callsign):
        pass

    def stop(self):
        pass


class ClientSendTests(unittest.TestCase):
    def test_sends_aprs_message_over_agwpe_and_persists_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = FakeApp()
            store = MessageStore(Path(tmp) / "messages.sqlite3")
            with patch("aprsmsg.client.pe.app.Application", return_value=app):
                client = AprsClient("graywolf.local", 8000, "N0CALL", 0, store)
                client.send("W1ABC", "Hello", via=["WIDE1-1"], message_id="42")
            self.assertEqual(app.sent, [((0, "N0CALL", "APRS", ":W1ABC    :Hello{42"), {"via": ["WIDE1-1"]})])
            row = store.list_messages()[0]
            self.assertEqual(row["direction"], "sent")
            self.assertEqual(row["message_id"], "42")


if __name__ == "__main__":
    unittest.main()
