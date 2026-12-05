import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from aprsmsg.client import AprsClient, AprsMonitor
from aprsmsg.store import MessageStore


class FakeApp:
    def __init__(self):
        self.sent = []

    def send_unproto(self, port, source, destination, info, via=None):
        self.sent.append((port, source, destination, info, via))


class AprsClientLifecycleTests(unittest.TestCase):
    def test_waits_until_engine_initialization_completes_before_monitoring_and_registering(self):
        import pe

        class StubApp:
            def __init__(self):
                self.events = []
                self.monitor = None
                self.engine = object()
                self._monitoring = False

            def use_monitor(self, monitor):
                self.monitor = monitor

            def use_custom_handler(self, handler):
                self.custom_handler = handler

            def start(self, host, port):
                self.events.append(("start", host, port))
                callback = signal.return_value.listen.call_args.args[0]
                threading.Timer(0.01, callback).start()

            @property
            def enable_monitoring(self):
                return self._monitoring

            @enable_monitoring.setter
            def enable_monitoring(self, value):
                self.events.append(("monitor", value))
                self._monitoring = value

            def register_callsigns(self, callsign):
                self.events.append(("register", callsign))
                self.registered = callsign
                self.custom_handler.callsign_registered(callsign, True)

            def is_callsign_registered(self, callsign):
                return getattr(self, "registered", None) == callsign

            def stop(self):
                self.events.append(("stop",))

            def send_unproto(self, *args, **kwargs):
                self.events.append(("send", args, kwargs))

        with tempfile.TemporaryDirectory() as tmp:
            store = MessageStore(Path(tmp) / "messages.sqlite3")
            app = StubApp()
            with patch("aprsmsg.client.pe.app.Application", return_value=app):
                client = AprsClient("graywolf.local", 8000, "N0CALL", 0, store)
                with patch("aprsmsg.client.pe.tocsin.signal") as signal:
                    callback_holder = {}
                    signal.return_value.listen.side_effect = lambda callback: callback_holder.setdefault("callback", callback)
                    def send_ready(*unused):
                        threading.Timer(0.01, callback_holder["callback"]).start()
                    app.start = lambda host, port: (app.events.append(("start", host, port)), send_ready())
                    client.connect()
                    self.assertEqual(app.events[:1], [("start", "graywolf.local", 8000)])
                    signal.assert_called_once_with(pe.SIG_ENGINE_READY)
                    signal.return_value.listen.assert_called_once()
                    self.assertFalse(any(callback == callback_holder["callback"]
                                         for callback in signal.return_value.receivers))
                    self.assertEqual(app.events[1:], [("monitor", True), ("register", "N0CALL")])
                    client.close()
                client.close()
            self.assertEqual(app.events[-1], ("stop",))
            self.assertEqual(sum(event[0] == "stop" for event in app.events), 1)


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
