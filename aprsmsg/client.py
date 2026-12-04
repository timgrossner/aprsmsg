import re
from queue import Queue

import pe.app
import pe.monitor

from .aprs import format_ack, format_message, parse_message, valid_callsign
from .store import MessageStore


class AprsMonitor(pe.monitor.Monitor):
    def __init__(self, callsign, app, store):
        self.callsign = valid_callsign(callsign)
        self.app = app
        self.store = store
        self.events = Queue()

    def monitored_unproto(self, port, call_from, call_to, text, data):
        raw = data.decode("utf-8", "replace") if isinstance(data, (bytes, bytearray)) else str(data)
        parsed = parse_message(raw)
        if not parsed:
            return
        source = call_from.upper()
        if parsed["kind"] in ("ack", "rej"):
            sent = self.store.find_sent(parsed["message_id"])
            if sent and sent["to_call"] == source and sent["from_call"] == parsed["addressee"]:
                self.store.mark_ack(source, parsed["addressee"], parsed["message_id"],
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

    def connect(self):
        self.app.start(self.host, self.tcp_port)
        self.app.enable_monitoring = True
        self.app.register_callsigns(self.callsign)

    def close(self):
        self.app.stop()

    def send(self, destination, text, via=None, message_id="1"):
        destination = valid_callsign(destination)
        packet = format_message(destination, text, message_id)
        self.app.send_unproto(self.agw_port, self.callsign, "APRS", packet,
                              via=via or None)
        self.store.save_sent(self.callsign, destination, text, message_id, packet)

    def events(self):
        return self.monitor.events
