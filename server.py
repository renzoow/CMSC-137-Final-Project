"""CMSC 137 LE6 - Hangman server (Bretana, De Arroz, and Janiola). Run: python server.py"""

import json
import socket
import threading

from common import PORT, send_json
from game import MAX_PLAYERS, GameRoom

room = GameRoom()


# ==============================================================
#  TALKING TO ONE PLAYER
# ==============================================================

def handle_client(conn, addr):
    """
    Runs in its own thread: read one player's requests until they leave.

    1. Read each message, e.g. {"action": "guess", "letter": "A"}
    2. The first message must be "join", or the player is turned away.
    3. Then pass each action to the game room: guess, new_game, or disconnect.
    4. When the player leaves or the connection breaks, remove them.
    """
    print(f"[SERVER] Connection from {addr[0]}:{addr[1]}")
    player = None
    try:
        with conn.makefile("r", encoding="utf-8") as reader:  # Read one line (= one message) at a time
            for line in reader:
                request = json.loads(line)  # Text -> dict; broken text raises ValueError
                action = request.get("action")

                if player is None:  # The first message must be "join"
                    if action == "join":
                        player, error = room.add_player(conn, request.get("name"))
                    else:
                        error = "Please join with a name first."
                    if error:
                        send_json(conn, {"type": "join_error", "message": error})
                        break
                elif action == "guess":
                    room.check_guess(player, request.get("letter", ""))
                elif action == "new_game":
                    room.next_round(player)
                elif action == "disconnect":
                    break
    except (OSError, ValueError) as err:
        print(f"[SERVER] Connection lost: {err}")
    finally:  # Always runs, so a player who quits or crashes is always removed
        if player:
            room.remove_player(player)
        conn.close()
        print(f"[SERVER] Connection closed: {addr[0]}:{addr[1]}")


# ==============================================================
#  STARTING THE SERVER
# ==============================================================

def get_local_ip():
    """
    The address other computers should type as Host, e.g. 192.168.1.5.
    Falls back to 127.0.0.1 (this computer only) if there's no network.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("8.8.8.8", 80))  # Sends nothing, only picks a network route
            return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def start_server():
    """
    Open port 5050 and wait for players.
    Each player who connects gets their own thread running handle_client().
    """
    # "0.0.0.0" = accept players from any network; backlog = how many can wait in line
    with socket.create_server(("0.0.0.0", PORT), backlog=MAX_PLAYERS) as server:
        server.settimeout(1.0)  # Lets Ctrl+C work on Windows
        print(f"[SERVER] Listening on port {PORT} (Press Ctrl+C to stop)")
        print("[SERVER] Same computer: Host = 127.0.0.1")
        print(f"[SERVER] Other computers on your network: Host = {get_local_ip()}")
        try:
            while True:
                try:
                    conn, addr = server.accept()
                except socket.timeout:
                    continue
                # daemon=True: player threads stop when the server stops
                threading.Thread(target=handle_client, args=(conn, addr), daemon=True).start()
        except KeyboardInterrupt:
            print("\n[SERVER] Server stopped.")


if __name__ == "__main__":
    start_server()
