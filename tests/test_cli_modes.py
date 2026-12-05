import unittest

from aprsmsg.cli import _parser


class CliModeTests(unittest.TestCase):
    def test_interactive_mode_is_default_without_subcommand(self):
        args = _parser().parse_args(["--callsign", "KF0TIM", "--host", "graywolf.local"])
        self.assertEqual(args.command, "interactive")

    def test_explicit_read_mode_remains_available(self):
        args = _parser().parse_args(["read"])
        self.assertEqual(args.command, "read")


if __name__ == "__main__":
    unittest.main()
