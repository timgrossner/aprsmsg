import argparse
import os
import queue
import secrets
import sys
import time
from pathlib import Path

from .client import AprsClient
from .store import MessageStore


def _parser():
    parser = argparse.ArgumentParser(
        prog="aprsmsg",
        description="Send, receive, and read APRS messages through an AGWPE server.",
    )
    parser.add_argument("--host", default=os.environ.get("AGWPE_HOST", "127.0.0.1"),
                        help="AGWPE host (default: AGWPE_HOST or 127.0.0.1)")
    parser.add_argument("--tcp-port", type=int, default=int(os.environ.get("AGWPE_TCP_PORT", "8000")),
                        help="AGWPE TCP port (default: 8000)")
    parser.add_argument("--radio-port", type=int, default=0,
                        help="AGWPE radio port index (default: 0)")
    parser.add_argument("--callsign", default=os.environ.get("APRS_CALLSIGN"),
                        help="your callsign, or set APRS_CALLSIGN")
    parser.add_argument("--db", type=Path,
                        default=Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "aprsmsg/messages.sqlite3",
                        help="message database path")
    sub = parser.add_subparsers(dest="command", required=True)
    send = sub.add_parser("send", help="send a message to a station")
    send.add_argument("destination")
    send.add_argument("text")
    send.add_argument("--via", help="comma-separated digipeater path")
    send.add_argument("--wait", type=float, default=1.0,
                      help="seconds to keep the connection open after transmit (default: 1)")
    sub.add_parser("read", help="show saved sent and received messages")
    watch = sub.add_parser("watch", help="listen, save and auto-ack addressed numbered messages")
    watch.add_argument("--once", action="store_true", help="exit after the first addressed message or ACK")
    return parser


def _display(rows):
    if not rows:
        print("No saved messages.")
        return
    for row in rows:
        incoming = row["direction"] == "received"
        direction = "<--" if incoming else "-->"
        peer = row["from_call"] if incoming else row["to_call"]
        status = ""
        if row["direction"] == "sent" and row["acknowledged"]:
            status = " [rejected]" if row["acknowledged"] < 0 else " [acknowledged]"
        when = row["received_at"].replace("T", " ")
        print(f"{when} {direction} {peer}: {row['text']}{status}")


def main(argv=None):
    args = _parser().parse_args(argv)
    store = MessageStore(args.db)
    try:
        if args.command == "read":
            _display(store.list_messages())
            return 0
        if not args.callsign:
            raise ValueError("provide --callsign or set APRS_CALLSIGN")
        client = AprsClient(args.host, args.tcp_port, args.callsign, args.radio_port, store)
        client.connect()
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"aprsmsg: {exc}", file=sys.stderr)
        return 2

    try:
        if args.command == "send":
            via = [part.strip().upper() for part in args.via.split(",") if part.strip()] if args.via else None
            message_id = str(secrets.randbelow(99999) + 1)
            client.send(args.destination, args.text, via=via, message_id=message_id)
            print(f"Queued APRS message to {args.destination.upper()} (ID {message_id}).")
            deadline = time.monotonic() + max(0, args.wait)
            while time.monotonic() < deadline:
                time.sleep(min(0.1, deadline - time.monotonic()))
            return 0

        print(f"Listening via {args.host}:{args.tcp_port} (Ctrl-C to stop).")
        while True:
            try:
                event = client.events().get(timeout=0.25)
            except queue.Empty:
                continue
            kind = event[0]
            if kind == "message":
                _, sender, text, message_id = event
                suffix = f" [ID {message_id}]" if message_id else ""
                print(f"{sender}: {text}{suffix}", flush=True)
            elif kind in ("ack", "rej"):
                print(f"{event[1]} {kind.upper()} {event[2]}", flush=True)
            if args.once:
                return 0
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"aprsmsg: {exc}", file=sys.stderr)
        return 2
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
