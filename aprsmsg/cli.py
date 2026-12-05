import argparse
import os
import queue
import sys
import threading
import time
from pathlib import Path

from prompt_toolkit import PromptSession
from prompt_toolkit.history import FileHistory
from prompt_toolkit.patch_stdout import patch_stdout

from .aprs import valid_callsign
from .client import AprsClient
from .interactive import APRSCompleter, handle_interactive_line
from .store import MessageStore


class APRSArgumentParser(argparse.ArgumentParser):
    def parse_args(self, args=None, namespace=None):
        parsed = super().parse_args(args, namespace)
        if getattr(parsed, "command", None) is None:
            parsed.command = "interactive"
        return parsed


def _parser():
    parser = APRSArgumentParser(
        prog="aprsmsg",
        description="Interactive APRS messaging client over an AGWPE server.",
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
    parser.add_argument("--history", type=Path,
                        default=Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "aprsmsg/history.txt",
                        help="interactive prompt history file")
    parser.add_argument("--message-timeout", type=float, default=10,
                        help="seconds to wait for AGWPE initialization before failing")
    parser.add_argument("--via", help="comma-separated digipeater path for interactive sends")
    parser.set_defaults(command="interactive")
    sub = parser.add_subparsers(dest="command", parser_class=argparse.ArgumentParser)
    send = sub.add_parser("send", help="send one message and exit")
    send.add_argument("destination")
    send.add_argument("text")
    send.add_argument("--via", help="comma-separated digipeater path")
    send.add_argument("--wait", type=float, default=1.0,
                      help="seconds to keep the connection open after transmit")
    sub.add_parser("read", help="show saved sent and received messages without connecting")
    watch = sub.add_parser("watch", help="listen, save, and auto-ack numbered messages")
    watch.add_argument("--once", action="store_true", help="exit after the first addressed message or matching ACK")
    return parser


def _display(rows):
    if not rows:
        print("No saved messages.")
        return
    for number, row in enumerate(rows, 1):
        incoming = row["direction"] == "received"
        direction = "<--" if incoming else "-->"
        peer = row["from_call"] if incoming else row["to_call"]
        status = ""
        if not incoming and row["acknowledged"]:
            status = " [rejected]" if row["acknowledged"] < 0 else " [acknowledged]"
        when = row["received_at"].replace("T", " ")
        print(f"{number:>3} {when} {direction} {peer}: {row['text']}{status}")


def _serve_events(client, events, stop, state, prompt_app=None):
    while not stop.is_set():
        try:
            event = events.get(timeout=0.25)
        except queue.Empty:
            continue
        if event[0] == "message":
            _, sender, text, message_id = event
            state["reply_to"] = sender
            suffix = f" [ID {message_id}]" if message_id else ""
            print(f"\n[{sender}] {text}{suffix}")
        elif event[0] in ("ack", "rej"):
            print(f"\n{event[1]} {event[0].upper()} {event[2]}")
        state["refresh_prompt"].set()
        if prompt_app:
            prompt_app.invalidate()


def _interactive(client, store, callsign, history_path, via=None):
    state = {"target": None, "reply_to": None, "refresh_prompt": threading.Event()}
    stop = threading.Event()
    prompt = PromptSession(completer=APRSCompleter(client.recent_stations),
                           complete_while_typing=False,
                           history=FileHistory(str(history_path)))
    worker = threading.Thread(target=_serve_events,
                              args=(client, client.events(), stop, state, prompt.app), daemon=True)
    worker.start()
    print("Connected. Type /commands for help; Ctrl-D or /quit exits.")
    with patch_stdout():
        while True:
            try:
                line = prompt.prompt(f"{callsign} ({state['target'] or '-'})> ")
            except EOFError:
                break
            except KeyboardInterrupt:
                continue
            if handle_interactive_line(line, client, store, callsign, state, via=via):
                break
    stop.set()
    worker.join(timeout=1)


def main(argv=None):
    parser = _parser()
    args = parser.parse_args(argv)
    store = MessageStore(args.db)
    if args.command == "read":
        _display(store.list_messages())
        return 0
    try:
        if not args.callsign:
            raise ValueError("provide --callsign or set APRS_CALLSIGN")
        client = AprsClient(args.host, args.tcp_port, args.callsign, args.radio_port, store)
        client.connect(args.message_timeout)
    except (OSError, ValueError, RuntimeError, TimeoutError) as exc:
        print(f"aprsmsg: {exc}", file=sys.stderr)
        return 2

    try:
        if args.command == "send":
            via = [part.strip().upper() for part in args.via.split(",") if part.strip()] if args.via else None
            message_id = client.send(args.destination, args.text, via=via)
            print(f"Queued APRS message to {args.destination.upper()} (ID {message_id}).")
            deadline = time.monotonic() + max(0, args.wait)
            while time.monotonic() < deadline:
                time.sleep(min(0.1, deadline - time.monotonic()))
            return 0
        if args.command == "watch":
            print(f"Listening via {args.host}:{args.tcp_port} (Ctrl-C to stop).")
            events = client.events()
            while True:
                try:
                    event = events.get(timeout=0.25)
                except queue.Empty:
                    continue
                if event[0] == "message":
                    _, sender, text, message_id = event
                    suffix = f" [ID {message_id}]" if message_id else ""
                    print(f"{sender}: {text}{suffix}", flush=True)
                elif event[0] in ("ack", "rej"):
                    print(f"{event[1]} {event[0].upper()} {event[2]}", flush=True)
                if args.once:
                    return 0
        _interactive(client, store, args.callsign, args.history,
                     via=[part.strip().upper() for part in args.via.split(",") if part.strip()] if args.via else None)
        return 0
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, RuntimeError, TimeoutError) as exc:
        print(f"aprsmsg: {exc}", file=sys.stderr)
        return 2
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
