import re

_CALL = re.compile(r"^[A-Z0-9]{1,6}(?:-[0-9]{1,2})?$")
_MSG_ID = re.compile(r"^[A-Za-z0-9]{1,5}$")


def valid_callsign(value: str) -> str:
    call = value.upper()
    if not _CALL.fullmatch(call):
        raise ValueError(f"invalid callsign: {value!r}")
    return call


def format_message(addressee: str, text: str, message_id: str) -> str:
    addressee = valid_callsign(addressee)
    if len(addressee) > 9:
        raise ValueError("APRS addressee must fit the 9-character field")
    if not _MSG_ID.fullmatch(message_id):
        raise ValueError("message ID must be 1-5 ASCII letters or digits")
    if not text or len(text) > 67:
        raise ValueError("message text must contain 1-67 characters")
    if any(ord(ch) < 32 or ord(ch) > 126 or ch in "{|~" for ch in text):
        raise ValueError("message text must be printable ASCII except {, |, and ~")
    return f":{addressee:<9}:{text}{{{message_id}"


def format_ack(addressee: str, message_id: str) -> str:
    addressee = valid_callsign(addressee)
    if len(addressee) > 9 or not _MSG_ID.fullmatch(message_id):
        raise ValueError("invalid callsign or message ID")
    return f":{addressee:<9}:ack{message_id}"


def parse_message(info: str):
    if not info.startswith(":") or len(info) < 11:
        return None
    addressee_field = info[1:10]
    if len(addressee_field) != 9:
        return None
    addressee = addressee_field.strip().upper()
    try:
        valid_callsign(addressee)
    except ValueError:
        return None
    if info[10] != ":":
        return None
    body = info[11:]
    for kind in ("ack", "rej"):
        match = re.fullmatch(kind + r"([A-Za-z0-9]{1,5})", body, re.IGNORECASE)
        if match:
            return {"kind": kind, "addressee": addressee, "message_id": match.group(1)}
    text, marker, message_id = body.partition("{")
    if marker and not _MSG_ID.fullmatch(message_id):
        return None
    if len(text) > 67 or any(ord(ch) < 32 or ord(ch) > 126 for ch in text):
        return None
    return {"kind": "message", "addressee": addressee, "text": text,
            "message_id": message_id if marker else None}
