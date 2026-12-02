"""Shared message protocol: JSON messages framed by a newline delimiter.

Every message is one JSON object on one line, ending with b"\n".
TCP is a byte stream, so the receiver uses MessageBuffer to split the
stream back into whole messages.
"""
import json
import re
from datetime import datetime

DELIMITER = b"\n"
MAX_MESSAGE_BYTES = 4096      # hard limit for one framed message (including newline)
MAX_TEXT_LENGTH = 500         # max characters in a chat text
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{3,20}$")


class ProtocolError(Exception):
    """Raised when a message is malformed, invalid, or too large."""


def timestamp():
    return datetime.now().strftime("%H:%M:%S")


def encode_message(message):
    """dict -> bytes ready to send (JSON + newline)."""
    data = json.dumps(message, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    # json.dumps always escapes control characters, so a raw newline can never
    # appear inside the encoded message; the delimiter stays unambiguous.
    if len(data) + len(DELIMITER) > MAX_MESSAGE_BYTES:
        raise ProtocolError("Message too large")
    return data + DELIMITER


def decode_message(line):
    """bytes (one line, no newline) -> dict. Raises ProtocolError if invalid."""
    try:
        obj = json.loads(line.decode("utf-8"))
    except (ValueError, RecursionError) as exc:
        raise ProtocolError("Malformed message") from exc
    if not isinstance(obj, dict) or not isinstance(obj.get("type"), str):
        raise ProtocolError("Message must be a JSON object with a 'type' field")
    return obj


class MessageBuffer:
    """Collects raw bytes from recv() and returns complete lines."""

    def __init__(self):
        self._buffer = bytearray()

    def feed(self, data):
        self._buffer.extend(data)
        lines = []
        while True:
            index = self._buffer.find(DELIMITER)
            if index == -1:
                break
            line = bytes(self._buffer[:index])
            del self._buffer[:index + 1]
            if len(line) + len(DELIMITER) > MAX_MESSAGE_BYTES:
                raise ProtocolError("Message too large")
            if line:                      # ignore empty lines
                lines.append(line)
        if len(self._buffer) >= MAX_MESSAGE_BYTES:   # no newline yet, already too big
            raise ProtocolError("Message too large")
        return lines


def validate_username(name):
    if not isinstance(name, str) or not USERNAME_PATTERN.match(name):
        raise ProtocolError("Username must be 3-20 characters: letters, digits or underscore")
    return name


def validate_text(text):
    if not isinstance(text, str):
        raise ProtocolError("Message text must be a string")
    text = text.strip()
    if not text:
        raise ProtocolError("Message is empty")
    if len(text) > MAX_TEXT_LENGTH:
        raise ProtocolError(f"Message too long (max {MAX_TEXT_LENGTH} characters)")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise ProtocolError("Message contains control characters")
    return text
