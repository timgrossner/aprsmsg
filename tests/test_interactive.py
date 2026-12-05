import unittest
from unittest.mock import patch

from prompt_toolkit.document import Document
from prompt_toolkit.completion import CompleteEvent
from prompt_toolkit.formatted_text import ANSI
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput
from prompt_toolkit.application import create_app_session

from aprsmsg.interactive import APRSCompleter, handle_interactive_line
from aprsmsg.store import MessageStore


class FakeClient:
    def __init__(self):
        self.sent = []
        self.host = "graywolf.local"
        self.tcp_port = 8000
        self.agw_port = 0

    def send(self, destination, text, **kwargs):
        message_id = kwargs.get("message_id", str(len(self.sent) + 42))
        self.sent.append((destination, text, kwargs, message_id))
        return message_id


class InteractiveCommandTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        self.tmp = tempfile.TemporaryDirectory()
        self.store = MessageStore(Path(self.tmp.name) / "messages.sqlite3")
        self.client = FakeClient()
        self.state = {"target": None, "reply_to": None}

    def tearDown(self):
        self.tmp.cleanup()

    def test_command_lines_never_fall_through_as_transmitted_text(self):
        for line in ("/help", "/commands", "/status", "/unknown stuff", "/to", "/msg N0CALL"):
            handle_interactive_line(line, self.client, self.store, "KF0TIM", self.state)
        self.assertEqual(self.client.sent, [])

    def test_to_then_plain_text_sends_and_sets_target(self):
        handle_interactive_line("/to w1abc", self.client, self.store, "KF0TIM", self.state)
        handle_interactive_line("hello radio", self.client, self.store, "KF0TIM", self.state)
        self.assertEqual(self.client.sent[0][0:2], ("W1ABC", "hello radio"))
        self.assertTrue(self.client.sent[0][3])
        self.assertEqual(self.state["target"], "W1ABC")

    def test_explicit_message_and_reply_send_to_expected_station(self):
        self.state["reply_to"] = "K0XYZ"
        handle_interactive_line("/msg W1ABC hello there", self.client, self.store, "KF0TIM", self.state)
        handle_interactive_line("/reply thanks", self.client, self.store, "KF0TIM", self.state)
        self.assertEqual([(x[0], x[1]) for x in self.client.sent],
                         [("W1ABC", "hello there"), ("K0XYZ", "thanks")])
        self.assertTrue(all(call[3] for call in self.client.sent))

    def test_invalid_or_unaddressed_input_does_not_send(self):
        handle_interactive_line("hello", self.client, self.store, "KF0TIM", self.state)
        handle_interactive_line("/msg invalid! body", self.client, self.store, "KF0TIM", self.state)
        self.assertEqual(self.client.sent, [])

    def test_quit_requests_exit_without_transmitting(self):
        should_quit = handle_interactive_line("/quit", self.client, self.store, "KF0TIM", self.state)
        self.assertTrue(should_quit)
        self.assertEqual(self.client.sent, [])

    def test_tab_completion_lists_and_completes_commands_and_recipients(self):
        completer = APRSCompleter(lambda: ["W1ABC", "K0XYZ"])
        with create_pipe_input() as inp:
            with create_app_session(input=inp, output=DummyOutput()):
                commands = [c.text for c in completer.get_completions(
                    Document("/", 1), CompleteEvent(completion_requested=True))]
                self.assertIn("/help", commands)
                recipients = [c.text for c in completer.get_completions(
                    Document("/to W", 5), CompleteEvent(completion_requested=True))]
                self.assertIn("W1ABC", recipients)


if __name__ == "__main__":
    unittest.main()
