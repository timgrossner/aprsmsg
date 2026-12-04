# aprsmsg

Small command-line APRS messaging client for AGWPE-compatible servers such as Graywolf, Dire Wolf, and AGWPE.

Uses the `pyham-pe` AGWPE client library. Message text and delivery acknowledgements follow APRS message framing. Messages addressed to this station are saved locally in SQLite; numbered incoming messages are automatically acknowledged.

## Install

Requires Python 3.10+ and `uv`:

```sh
uv tool install git+https://github.com/timgrossner/aprsmsg.git
```

Set your station callsign and Graywolf address (port 8000 by default):

```sh
export APRS_CALLSIGN=KF0TIM
export AGWPE_HOST=graywolf-host-or-ip
```

Or pass `--callsign` and `--host` to each command. APRS transmits are real radio transmissions; check the destination, path, radio configuration, and applicable operating rules before sending.

## Commands

Send a message (use optional digipeaters if needed):

```sh
aprsmsg send W1ABC "Hello from packet" --via WIDE1-1,WIDE2-1
```

Listen for APRS messages addressed to your callsign; message history is stored locally:

```sh
aprsmsg watch
```

Read saved messages without connecting to AGWPE:

```sh
aprsmsg read
```

Options include `--host`, `--tcp-port` (AGWPE TCP port, default 8000), `--radio-port` (AGWPE radio index, default 0), `--callsign`, and `--db`. Use these before the subcommand. `watch --once` exits after the first addressed message or matching ACK.

The SQLite database defaults to `$XDG_DATA_HOME/aprsmsg/messages.sqlite3` (or `~/.local/share/aprsmsg/messages.sqlite3`). The tool records the packets it submits and incoming messages, and displays ACK/reject status when received. It does not retry unacknowledged messages automatically.

## Development

```sh
uv sync
uv run python -m unittest discover -s tests -v
```
