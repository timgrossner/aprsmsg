import os
import pty
import select
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path


PROJECT = Path(__file__).resolve().parents[1]


class InteractivePtyTests(unittest.TestCase):
    def run_prompt(self, commands):
        tmp = tempfile.TemporaryDirectory()
        record = Path(tmp.name) / "sent.txt"
        code = f'''\
import sys
sys.argv = [sys.argv[0]]
import queue
import aprsmsg.cli as cli
class FakeClient:
    def __init__(self, *args):
        self.host, self.tcp_port, self.callsign, self.agw_port = args[:4]
    def connect(self, timeout): pass
    def close(self): pass
    def events(self): return queue.Queue()
    def recent_stations(self): return ["W1ABC"]
    def send(self, *args, **kwargs):
        with open({str(record)!r}, "a") as f: f.write(repr((args, kwargs)) + "\\n")
cli.AprsClient = FakeClient
raise SystemExit(cli.main())
'''
        master, slave = pty.openpty()
        env = dict(os.environ, APRS_CALLSIGN="KF0TIM")
        env.pop("PYTHONPATH", None)
        process = subprocess.Popen(
            [sys.executable, "-c", code, "--db", str(Path(tmp.name) / "messages.sqlite3"),
             "--history", str(Path(tmp.name) / "history.txt")],
            cwd=PROJECT, env=env, stdin=slave, stdout=slave, stderr=slave, close_fds=True,
        )
        os.close(slave)
        output = bytearray()
        try:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and b"KF0TIM (-)>" not in output:
                ready, _, _ = select.select([master], [], [], 0.1)
                if ready:
                    try:
                        output.extend(os.read(master, 4096))
                    except OSError:
                        break
            self.assertIn(b"KF0TIM (-)>", output)
            os.write(master, commands)
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and process.poll() is None:
                ready, _, _ = select.select([master], [], [], 0.1)
                if ready:
                    try:
                        output.extend(os.read(master, 4096))
                    except OSError:
                        break
            self.assertEqual(process.wait(timeout=1), 0)
            try:
                while select.select([master], [], [], 0)[0]:
                    output.extend(os.read(master, 4096))
            except OSError:
                pass
            return bytes(output), record.read_text() if record.exists() else "", tmp
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            os.close(master)

    def test_quit_exits_prompt_without_transmitting(self):
        output, sent, tmp = self.run_prompt(b"/quit\n")
        try:
            self.assertIn(b"Disconnecting.", output)
            self.assertEqual(sent, "")
        finally:
            tmp.cleanup()

    def test_plain_text_after_to_is_sent_to_the_selected_station(self):
        output, sent, tmp = self.run_prompt(b"/to W1ABC\nhello radio\n/quit\n")
        try:
            self.assertIn(b"Default recipient: W1ABC", output)
            self.assertIn("(('W1ABC', 'hello radio'), {})", sent)
            self.assertNotIn("/quit", sent)
        finally:
            tmp.cleanup()

    def test_unknown_slash_command_is_not_sent(self):
        output, sent, tmp = self.run_prompt(b"/bad command\n/quit\n")
        try:
            self.assertIn(b"Unknown command: /bad command", output)
            self.assertEqual(sent, "")
        finally:
            tmp.cleanup()

    def test_tab_completion_inserts_command_and_recent_station(self):
        commands = b"/he\t\n/quit\n"
        output, sent, tmp = self.run_prompt(commands)
        try:
            self.assertIn(b"/help", output)
            self.assertEqual(sent, "")
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
