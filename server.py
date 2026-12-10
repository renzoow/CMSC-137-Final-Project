"""CMSC 137 LE6 - Hangman server (Bretana, De Arroz, and Janiola). Run: python server.py"""

import json
import socket
import threading

from common import PORT, send_json
from game import MAX_PLAYERS, GameRoom

room = GameRoom()


def handle_client(conn, addr):
    """Runs in its own thread: read one player's requests until they leave."""
    # Talks to ONE player from start to finish.
    # (Every player gets their own copy of this, running in its own thread.)
    # 1. Read each message the player sends, e.g. {"action": "guess", "letter": "A"}
    # 2. The first message must be "join" with a name, or the player is turned away.
    # 3. After joining, pass each action to the game room:
    #    "guess" = check a letter, "new_game" = start next round, "disconnect" = leave.
    # 4. When the player leaves (or the connection breaks), remove them from the room.
    print(f"[SERVER] Connection from {addr[0]}:{addr[1]}")
    player = None
    try:
        # Read the socket like a text file, one line (one message) at a time
        with conn.makefile("r", encoding="utf-8") as reader:
            for line in reader:
                request = json.loads(line)  # Text to dict; broken text raises ValueError (handled below)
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
    finally:  # Always runs (quit, crash, lost Wi-Fi), so the player is always removed
        if player:
            room.remove_player(player)
        conn.close()
        print(f"[SERVER] Connection closed: {addr[0]}:{addr[1]}")


def get_local_ip():
    """The address other computers should type as Host."""
    # Finds this computer's address on the Wi-Fi/LAN, e.g. 192.168.1.5,
    # so players on other computers know what to type in the Host box.
    # Trick: "connecting" a UDP socket sends no data, but makes the computer pick a
    # network to use. getsockname() then tells us our address on that network.
    # No network? Use 127.0.0.1 (means "this computer only").
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("8.8.8.8", 80))  # Sends nothing, only picks a network route
            return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def start_server():
    # The server's main loop.
    # 1. Open port 5050 and wait for players.
    # 2. When a player connects, start a new thread running handle_client() for them.
    # 3. Go back to waiting for the next player. Repeat until Ctrl+C.
    # Make a TCP socket and listen. "0.0.0.0" = accept players from any network.
    # backlog = how many players can wait in line to connect.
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
                # One thread per player so nobody waits on anyone else; daemon=True stops them with the server
                threading.Thread(target=handle_client, args=(conn, addr), daemon=True).start()
        except KeyboardInterrupt:
            print("\n[SERVER] Server stopped.")


if __name__ == "__main__":
    start_server()
