import secrets
import threading
import time
from queue import Queue

import pe.app
import pe.monitor
import pe.tocsin

from .aprs import format_ack, format_message, parse_message, valid_callsign
from .store import MessageStore


class AprsMonitor(pe.monitor.Monitor):
    def __init__(self, callsign, app, store):
        self.callsign = valid_callsign(callsign)
        self.app = app
        self.store = store
        self.events = Queue()
        self.stations = set()
        self._stations_lock = threading.Lock()

    def recent_stations(self):
        with self._stations_lock:
            live = set(self.stations)
        live.discard(self.callsign)
        persisted = self.store.recent_stations()
        return persisted + sorted(live - set(persisted))

    def _remember(self, *calls):
        with self._stations_lock:
            self.stations.update(call.upper() for call in calls if call)

    def _recent_peer(self, destination):
        self._remember(destination)

    def monitored_own(self, port, call_from, call_to, text, data):
        self._remember(call_to)

    def monitored_connected(self, port, call_from, call_to, text, data):
        self._remember(call_from, call_to)

    def monitored_supervisory(self, port, call_from, call_to, text):
        self._remember(call_from, call_to)

    def monitored_unproto(self, port, call_from, call_to, text, data):
        raw = data.decode("utf-8", "replace") if isinstance(data, (bytes, bytearray)) else str(data)
        source = call_from.upper()
        self._remember(source)
        parsed = parse_message(raw)
        if not parsed:
            return
        if parsed["kind"] in ("ack", "rej"):
            sent = self.store.find_sent(parsed["message_id"])
            if sent and sent["to_call"] == source and sent["from_call"] == parsed["addressee"]:
                self.store.mark_ack(parsed["addressee"], source, parsed["message_id"],
                                    rejected=parsed["kind"] == "rej")
                self.events.put((parsed["kind"], source, parsed["message_id"]))
            return
        if parsed["addressee"] != self.callsign:
            return
        self.store.save_received(source, self.callsign, parsed["text"],
                                 parsed["message_id"], raw)
        self.events.put(("message", source, parsed["text"], parsed["message_id"]))
        if parsed["message_id"]:
            ack = format_ack(source, parsed["message_id"])
            self.app.send_unproto(port, self.callsign, "APRS", ack)


class AprsRegistrationHandler(pe.handler.ReceiveHandler):
    def __init__(self, client):
        self.client = client

    def callsign_registered(self, callsign, success):
        if callsign == self.client.callsign:
            if success:
                self.client._registered_callsigns.add(callsign)
            else:
                self.client._registration_error = f"AGWPE rejected callsign {callsign}"
            self.client._registration_event.set()


class AprsClient:
    def __init__(self, host, tcp_port, callsign, agw_port, store):
        self.host = host
        self.tcp_port = tcp_port
        self.callsign = valid_callsign(callsign)
        self.agw_port = agw_port
        self.store = store
        self.app = pe.app.Application()
        self.monitor = AprsMonitor(self.callsign, self.app, store)
        self.app.use_monitor(self.monitor)
        self._started = False
        self._ready_event = threading.Event()
        self._ready_error = None
        self._registered_callsigns = set()
        self._registration_event = threading.Event()
        self._registration_error = None
        self.app.use_custom_handler(AprsRegistrationHandler(self))

    def connect(self, ready_timeout=10):
        ready_signal = pe.tocsin.signal(pe.SIG_ENGINE_READY)
        ready_signal.listen(self._on_ready)
        try:
            self.app.start(self.host, self.tcp_port)
            self._started = True
        except Exception:
            ready_signal.receivers.remove(self._on_ready)
            raise
        if not self._ready_event.wait(ready_timeout):
            ready_signal.receivers.remove(self._on_ready)
            self.close()
            raise TimeoutError("AGWPE initialization timed out waiting for version and port info")
        ready_signal.receivers.remove(self._on_ready)
        if self._ready_error:
            self.close()
            raise RuntimeError(f"AGWPE initialization failed: {self._ready_error}")
        self.app.enable_monitoring = True
        self._registration_event.clear()
        self._registration_error = None
        try:
            self.app.register_callsigns(self.callsign)
            if not self._registration_event.wait(ready_timeout):
                raise TimeoutError(f"timed out registering callsign {self.callsign}")
            if self._registration_error:
                raise RuntimeError(self._registration_error)
        except Exception:
            self.close()
            raise

    def _on_ready(self, *unused):
        self._ready_event.set()

    def close(self):
        if self._started:
            self.app.stop()
            self._started = False

    def send(self, destination, text, via=None, message_id=None):
        destination = valid_callsign(destination)
        if message_id is None:
            for _ in range(10):
                candidate = str(secrets.randbelow(99999) + 1)
                if not self.store.find_sent(candidate):
                    message_id = candidate
                    break
            else:
                raise RuntimeError("could not allocate a unique APRS message ID")
        packet = format_message(destination, text, message_id)
        self.app.send_unproto(self.agw_port, self.callsign, "APRS", packet,
                              via=via or None)
        self.store.save_sent(self.callsign, destination, text, message_id, packet)
        self.monitor._recent_peer(destination)
        return message_id

    def events(self):
        return self.monitor.events

    def recent_stations(self):
        return self.monitor.recent_stations()
