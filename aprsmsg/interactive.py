import shlex
from prompt_toolkit.completion import Completer, Completion

from .aprs import valid_callsign

COMMANDS = {
    "/commands": "Show this help",
    "/help": "Alias for /commands",
    "/to": "Set default recipient",
    "/msg": "Send message to a call",
    "/reply": "Reply to the latest incoming message",
    "/r": "Alias for /reply",
    "/messages": "List messages",
    "/inbox": "Alias for /messages",
    "/read": "Read a message by list number",
    "/status": "Show connection status",
    "/quit": "Disconnect and exit",
}


class APRSCompleter(Completer):
    def __init__(self, calls_provider):
        self.calls_provider = calls_provider

    def get_completions(self, document, complete_event):
        text = document.text_before_cursor
        if not text.startswith("/"):
            return
        command, separator, argument = text.partition(" ")
        if not separator:
            prefix = command.lower()
            for name, description in COMMANDS.items():
                if name.startswith(prefix):
                    yield Completion(name, start_position=-len(command), display_meta=description)
            return
        if command.lower() == "/to":
            prefix = argument.upper()
            for call in self.calls_provider():
                call = call.upper()
                if call.startswith(prefix):
                    yield Completion(call, start_position=-len(argument), display_meta="recent station")
        elif command.lower() == "/msg" and " " not in argument:
            prefix = argument.upper()
            for call in self.calls_provider():
                call = call.upper()
                if call.startswith(prefix):
                    yield Completion(call, start_position=-len(argument), display_meta="recent station")


def parse_interactive_line(line, current_to=None, reply_to=None):
    """Classify an interactive line; slash commands are never chat text."""
    line = line.strip()
    if not line:
        return ("ignore",)
    if not line.startswith("/"):
        if not current_to:
            return ("error", "Choose a recipient with /to CALL before sending text.")
        return ("send", current_to, line)

    try:
        parts = shlex.split(line)
    except ValueError as exc:
        return ("error", f"Invalid command syntax: {exc}")
    command = parts[0].lower()
    args = parts[1:]

    if command in ("/commands", "/help") and not args:
        return ("help",)
    if command == "/quit" and not args:
        return ("quit",)
    if command == "/status" and not args:
        return ("status",)
    if command == "/to":
        if len(args) != 1:
            return ("error", "Usage: /to CALL")
        return ("target", args[0].upper())
    if command == "/msg":
        if len(args) < 2:
            return ("error", "Usage: /msg CALL MESSAGE")
        return ("send", args[0].upper(), " ".join(args[1:]))
    if command in ("/reply", "/r"):
        if not args:
            return ("error", "Usage: /reply MESSAGE")
        if not reply_to:
            return ("error", "No message to reply to yet.")
        return ("send", reply_to, " ".join(args))
    if command in ("/messages", "/inbox"):
        if len(args) > 1:
            return ("error", "Usage: /messages [CALL]")
        return ("messages", args[0].upper() if args else None)
    if command == "/read":
        if len(args) != 1 or not args[0].isdigit():
            return ("error", "Usage: /read MESSAGE_NUMBER")
        return ("read", args[0])
    return ("error", f"Unknown command: {line}")


def help_text():
    return "\n".join((
        "/to CALL             Set the default message recipient",
        "/msg CALL MESSAGE   Send a message to CALL",
        "/reply MESSAGE      Reply to the most recent incoming message",
        "/messages [CALL]    List saved messages, optionally filtered by CALL",
        "/read NUMBER        Show a saved message by its list number",
        "/status             Show AGWPE connection and recipient",
        "/commands           Show this help",
        "/quit               Exit aprsmsg",
        "Plain text sends to the current /to recipient. Use /msg for one-off sends.",
    ))


def _print_messages(store, call=None):
    rows = store.list_messages()
    if not rows:
        print("No saved messages.")
        return
    for number, row in enumerate(rows, 1):
        if call and call not in (row["from_call"], row["to_call"]):
            continue
        _print_message_row(number, row)


def _print_message_row(number, row):
    incoming = row["direction"] == "received"
    direction = "<--" if incoming else "-->"
    peer = row["from_call"] if incoming else row["to_call"]
    status = ""
    if not incoming and row["acknowledged"]:
        status = " [rejected]" if row["acknowledged"] < 0 else " [acknowledged]"
    when = row["received_at"].replace("T", " ")
    print(f"{number:>3} {when} {direction} {peer}: {row['text']}{status}")


def handle_interactive_line(line, client, store, callsign, state, via=None):
    """Process an interactive line, returning True only when the user quits."""
    action = parse_interactive_line(line, state.get("target"), state.get("reply_to"))
    kind = action[0]
    if kind == "ignore":
        return False
    if kind == "error":
        print(action[1])
    elif kind == "help":
        print(help_text())
    elif kind == "quit":
        print("Disconnecting.")
        return True
    elif kind == "status":
        print(f"AGWPE {client.host}:{client.tcp_port} radio port {client.agw_port}; "
              f"callsign {callsign}; recipient {state.get('target') or '(unset)'}")
    elif kind == "target":
        try:
            state["target"] = valid_callsign(action[1])
            print(f"Default recipient: {state['target']}")
        except ValueError as exc:
            print(exc)
    elif kind == "send":
        _, destination, text = action
        try:
            destination = valid_callsign(destination)
            message_id = client.send(destination, text, **({"via": via} if via else {}))
            state["target"] = destination
            suffix = f" (ID {message_id})" if message_id else ""
            print(f"Queued APRS message to {destination}.{suffix}")
        except (ValueError, RuntimeError) as exc:
            print(exc)
    elif kind == "messages":
        _print_messages(store, action[1])
    elif kind == "read":
        rows = store.list_messages()
        index = int(action[1]) - 1
        row = rows[index] if 0 <= index < len(rows) else None
        if row:
            _print_message_row(index + 1, row)
        else:
            print(f"No saved message numbered {action[1]}.")
    return False
