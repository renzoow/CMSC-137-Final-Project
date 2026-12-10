"""Shared by the client and the server."""

import json

PORT = 5050
MAX_NAME_LENGTH = 12


def send_json(sock, data):
    """Send one message: a JSON object on its own line."""
    sock.sendall((json.dumps(data) + "\n").encode("utf-8"))
