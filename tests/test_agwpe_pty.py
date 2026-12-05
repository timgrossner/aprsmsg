import os
import pty
import queue
import select
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from aprsmsg.aprs import parse_message
from aprsmsg.store import MessageStore


PROJECT = Path(__file__).resolve().parents[1]
HEADER = struct.Struct("@BxxxBxBx10s10sIxxxx")


def recv_exact(sock, size):
    chunks = bytearray()
    while len(chunks) < size:
        part = sock.recv(size - len(chunks))
        if not part:
            raise EOFError("AGWPE client disconnected")
        chunks.extend(part)
    return bytes(chunks)


def send_frame(sock, port, kind, call_from="", call_to="", payload=b"", pid=0):
    header = HEADER.pack(port, ord(kind), pid, call_from.encode(), call_to.encode(), len(payload))
    sock.sendall(header + payload)


def recv_frame(sock):
    header = HEADER.unpack(recv_exact(sock, HEADER.size))
    size = header[5]
    return {
        "port": header[0],
        "kind": chr(header[1]),
        "pid": header[2],
        "from": header[3].decode().rstrip("\0"),
        "to": header[4].decode().rstrip("\0"),
        "payload": recv_exact(sock, size),
    }


class FakeAgwpe:
    """Small loopback AGWPE peer for client/protocol integration tests."""

    def __init__(self):
        self.listener = socket.socket()
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(1)
        self.listener.settimeout(3)
        self.port = self.listener.getsockname()[1]
        self.frames = queue.Queue()
        self.errors = queue.Queue()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        try:
            conn, _ = self.listener.accept()
            with conn:
                conn.settimeout(2)
                monitor_enabled = False
                registered = False
                injected = False
                while not self.stop.is_set():
                    ready, _, _ = select.select([conn], [], [], 0.1)
                    if not ready:
                        continue
                    request = recv_frame(conn)
                    self.frames.put(request)
                    kind = request["kind"]
                    if kind == "R":
                        send_frame(conn, 0, "R", payload=struct.pack("H2xH2x", 1, 0))
                    elif kind == "G":
                        send_frame(conn, 0, "G", payload=b"0;Loopback test port\x00")
                    elif kind == "g":
                        send_frame(conn, request["port"], "g", payload=bytes(12))
                    elif kind == "m":
                        monitor_enabled = True
                    elif kind == "X":
                        registered = True
                        send_frame(conn, 0, "X", call_from=request["from"], payload=b"\x01")
                    elif kind == "M":
                        message = parse_message(request["payload"].decode("ascii"))
                        if message:
                            self.frames.put({"event": "decoded", **message})
                            if message["kind"] == "message":
                                ack = f":KF0TIM   :ack{message['message_id']}".encode("ascii")
                                wire = f" Len={len(ack)} \r".encode("ascii") + ack
                                send_frame(conn, 0, "U", "W1ABC", "APRS", wire)
                    if monitor_enabled and registered and not injected:
                        injected = True
                        info = b":KF0TIM   :Testing inbound{42"
                        wire = f"W1ABC>APRS,TCPIP* UI Len={len(info)} \r".encode("ascii") + info
                        send_frame(conn, 0, "U", "W1ABC", "APRS", wire)
        except (OSError, EOFError) as exc:
            if not self.stop.is_set():
                self.errors.put(exc)
        except Exception as exc:
            self.errors.put(exc)
        finally:
            self.listener.close()

    def next_frame(self, timeout=3):
        try:
            return self.frames.get(timeout=timeout)
        except queue.Empty as exc:
            if not self.errors.empty():
                raise AssertionError(f"fake AGWPE peer failed: {self.errors.get()}") from exc
            raise AssertionError("timed out waiting for AGWPE frame") from exc

    def close(self):
        self.stop.set()
        try:
            self.listener.close()
        except OSError:
            pass
        self.thread.join(timeout=2)


class AprsmsgAgwpePtyTests(unittest.TestCase):
    def test_interactive_session_receives_decodes_acks_replies_and_stays_live(self):
        peer = FakeAgwpe()
        temp = tempfile.TemporaryDirectory()
        master, slave = pty.openpty()
        env = dict(os.environ, APRS_CALLSIGN="KF0TIM")
        env.pop("PYTHONPATH", None)
        process = subprocess.Popen(
            [sys.executable, "-m", "aprsmsg.cli", "--host", "127.0.0.1",
             "--tcp-port", str(peer.port), "--message-timeout", "3",
             "--db", str(Path(temp.name) / "messages.sqlite3"),
             "--history", str(Path(temp.name) / "history.txt")],
            cwd=PROJECT, env=env, stdin=slave, stdout=slave, stderr=slave, close_fds=True,
        )
        os.close(slave)
        output = bytearray()

        def wait_output(needle, timeout=5):
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline and needle not in output:
                ready, _, _ = select.select([master], [], [], 0.1)
                if ready:
                    try:
                        output.extend(os.read(master, 8192))
                    except OSError:
                        break
            self.assertIn(needle, output)

        try:
            wait_output(b"KF0TIM (-)>")
            wait_output(b"[W1ABC] Testing inbound")
            auto_ack = peer.next_frame()
            while auto_ack["kind"] != "M":
                auto_ack = peer.next_frame()
            self.assertEqual(auto_ack["payload"], b":W1ABC    :ack42")
            os.write(master, b"/reply Replying from aprsmsg\n")
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline and "queued APRS message" not in output.decode("utf-8", "replace").lower():
                ready, _, _ = select.select([master], [], [], 0.1)
                if ready:
                    try:
                        output.extend(os.read(master, 8192))
                    except OSError:
                        break
            self.assertIn(b"Queued APRS message to W1ABC. (ID ", output)
            decoded = None
            send_deadline = time.monotonic() + 5
            while time.monotonic() < send_deadline:
                try:
                    frame = peer.next_frame(timeout=1)
                except AssertionError:
                    continue
                if frame.get("event") == "decoded" and frame.get("kind") == "message":
                    decoded = frame
                    break
            self.assertIsNotNone(decoded)
            self.assertEqual(decoded["addressee"], "W1ABC")
            self.assertEqual(decoded["kind"], "message")
            self.assertEqual(decoded["text"], "Replying from aprsmsg")
            wait_output(b"W1ABC ACK ")
            os.write(master, b"/quit\n")
            deadline = time.monotonic() + 4
            while time.monotonic() < deadline and process.poll() is None:
                ready, _, _ = select.select([master], [], [], 0.1)
                if ready:
                    try:
                        output.extend(os.read(master, 8192))
                    except OSError:
                        break
            self.assertEqual(process.wait(timeout=1), 0)
            rows = MessageStore(Path(temp.name) / "messages.sqlite3").list_messages()
            received = [row for row in rows if row["direction"] == "received"]
            sent = [row for row in rows if row["direction"] == "sent"]
            self.assertEqual([(row["from_call"], row["text"], row["message_id"]) for row in received],
                             [("W1ABC", "Testing inbound", "42")])
            self.assertEqual(len(sent), 1)
            self.assertEqual(sent[0]["text"], "Replying from aprsmsg")
            self.assertEqual(sent[0]["acknowledged"], 1)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            os.close(master)
            peer.close()
            temp.cleanup()


if __name__ == "__main__":
    unittest.main()
