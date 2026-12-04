import unittest

from aprsmsg.aprs import parse_message, format_message, format_ack


class AprsMessageTests(unittest.TestCase):
    def test_parses_incoming_message_and_id(self):
        packet = parse_message(":KF0TIM   :Meet at the trailhead{42")
        self.assertEqual(packet, {
            "kind": "message",
            "addressee": "KF0TIM",
            "text": "Meet at the trailhead",
            "message_id": "42",
        })

    def test_parses_acknowledgement(self):
        self.assertEqual(parse_message(":KF0TIM   :ack42"), {
            "kind": "ack", "addressee": "KF0TIM", "message_id": "42",
        })

    def test_parses_rejection(self):
        self.assertEqual(parse_message(":KF0TIM   :rej42"), {
            "kind": "rej", "addressee": "KF0TIM", "message_id": "42",
        })

    def test_ignores_non_message_and_malformed_info(self):
        self.assertIsNone(parse_message("!3900.00N/09200.00W>position"))
        self.assertIsNone(parse_message(":TOOLONGCALL:hello"))
        self.assertEqual(parse_message(":N0CALL   :ack"), {
            "kind": "message", "addressee": "N0CALL", "text": "ack",
            "message_id": None,
        })

    def test_formats_numbered_message_with_fixed_width_addressee(self):
        self.assertEqual(format_message("N0CALL", "Hello", "7"), ":N0CALL   :Hello{7")

    def test_rejects_invalid_outbound_message(self):
        with self.assertRaises(ValueError):
            format_message("N0CALL", "bad{body", "7")
        with self.assertRaises(ValueError):
            format_message("N0CALL", "x" * 68, "7")

    def test_formats_acknowledgement(self):
        self.assertEqual(format_ack("N0CALL", "7"), ":N0CALL   :ack7")


if __name__ == "__main__":
    unittest.main()
