"""Shared by the client and the server."""

import json

PORT = 5050
MAX_NAME_LENGTH = 12


# TCP can glue messages together, e.g. '{"a": 1}{"b": 2}'.
# Ending each one with "\n" lets the other side read one line = one message.
def send_json(sock, data):
    """Send one message: a JSON object on its own line."""
    # sendall() sends the whole message; send() might send only part of it
    sock.sendall((json.dumps(data) + "\n").encode("utf-8"))
