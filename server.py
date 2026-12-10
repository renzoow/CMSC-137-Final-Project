"""
CMSC 137 - Laboratory Exercise 6: Socket Programming
Project: Hangman: A Client-Server Word-Guessing Game (Server)
Proponents: Bretana, De Arroz, and Janiola

Description:
    A multiplayer TCP server for Hangman (race mode).
    Every connected player gets the SAME secret word each round, but keeps
    their own guesses and attempts. The first player to guess the whole word
    wins the round. The server tells every client who is online and how far
    along each player is, as JSON text (one message per line).
"""

import json
import random
import socket
import threading

# ------------------------------------------------------------------
# 1. Server Settings & Word Bank
# ------------------------------------------------------------------
HOST = "0.0.0.0"    # Listen on all network interfaces so other computers can join
PORT = 5050         # Port number to listen on
MAX_ATTEMPTS = 6    # Number of wrong guesses allowed per player
MAX_PLAYERS = 6     # Maximum players in the room at once
MAX_NAME_LENGTH = 12

# Each item is a (WORD, Category) pair
WORD_LIST = [
    ("SOCKET", "Networking"),
    ("NETWORK", "Networking"),
    ("PROTOCOL", "Networking"),
    ("PACKET", "Networking"),
    ("SERVER", "Networking"),
    ("CLIENT", "Networking"),
    ("LATENCY", "Networking"),
    ("BANDWIDTH", "Networking"),
    ("HANDSHAKE", "Networking"),
    ("PAYLOAD", "Networking"),
    ("GATEWAY", "Networking"),
    ("PORT", "Networking"),
    ("ROUTER", "Hardware"),
    ("SWITCH", "Hardware"),
    ("FIREWALL", "Security"),
    ("DOMAIN", "Web & DNS"),
    ("STREAM", "Data Flow"),
    ("HANGMAN", "Classic Game"),
    ("PYTHON", "Programming"),
    ("TKINTER", "Programming"),
]


# ------------------------------------------------------------------
# 2. Socket Helper
# ------------------------------------------------------------------
def send_json(conn, data):
    """Convert a dictionary to a JSON line and send it over the TCP socket."""
    text = json.dumps(data) + "\n"  # '\n' marks the end of one message
    conn.sendall(text.encode("utf-8"))


# ------------------------------------------------------------------
# 3. Player and Game Room (Shared by All Clients)
# ------------------------------------------------------------------
class Player:
    """Stores one connected player's name, guesses, and attempts."""

    def __init__(self, conn, name):
        self.conn = conn
        self.name = name
        self.guessed_letters = []
        self.attempts_remaining = MAX_ATTEMPTS
        self.status = "waiting"  # "playing", "won", "lost", or "waiting"
        self.wins = 0
        self.message = ""

    def reset_for_round(self):
        """Clear this player's guesses for a brand new round."""
        self.guessed_letters = []
        self.attempts_remaining = MAX_ATTEMPTS
        self.status = "playing"


class GameRoom:
    """One shared room: one secret word per round, many racing players."""

    def __init__(self):
        # RLock: only one thread may change or broadcast the game at a time
        self.lock = threading.RLock()
        self.players = []
        self.secret_word = ""
        self.category = ""
        self.last_word = ""
        self.round_number = 0
        self.round_over = True
        self.winner_name = None
        self.event = ""

    # ---------- joining and leaving ----------
    def add_player(self, conn, raw_name):
        """Validate the name and add the player. Returns (player, error_message)."""
        name = " ".join(str(raw_name or "").split())  # trim and collapse spaces
        if not name:
            return None, "Please enter a name."
        if len(name) > MAX_NAME_LENGTH:
            return None, f"Name must be {MAX_NAME_LENGTH} characters or fewer."

        with self.lock:
            if len(self.players) >= MAX_PLAYERS:
                return None, f"The room is full ({MAX_PLAYERS} players). Try again later."
            if any(p.name.lower() == name.lower() for p in self.players):
                return None, f"The name '{name}' is already taken. Pick another one."

            player = Player(conn, name)
            is_first_player = not self.players
            self.players.append(player)

            if is_first_player:
                self.start_round()  # Empty room: begin a fresh round right away
            elif self.round_over:
                player.message = "Round finished. Click Next Round to race again!"
            else:
                player.reset_for_round()
                player.message = "Race in progress! Be the first to guess the word."

            self.event = f"{name} joined the game."
            print(f"[SERVER] {name} joined ({len(self.players)} online)")
            self.broadcast()
            return player, None

    def remove_player(self, player):
        """Remove a player who disconnected and tell everyone else."""
        with self.lock:
            if player not in self.players:
                return
            self.players.remove(player)
            self.event = f"{player.name} left the game."
            print(f"[SERVER] {player.name} left ({len(self.players)} online)")

            # If nobody can still guess, the round ends with no winner
            if self.players and not self.round_over and not self.anyone_playing():
                self.finish_round(None)
            self.broadcast()

    # ---------- round control ----------
    def anyone_playing(self):
        return any(p.status == "playing" for p in self.players)

    def start_round(self):
        """Pick a new word (avoiding the previous one) and reset every player."""
        choices = [item for item in WORD_LIST if item[0] != self.last_word] or WORD_LIST
        self.secret_word, self.category = random.choice(choices)
        self.last_word = self.secret_word
        self.round_number += 1
        self.round_over = False
        self.winner_name = None
        for p in self.players:
            p.reset_for_round()
            p.message = "New round! Be the first to guess the word."
        print(f"[SERVER] Round {self.round_number} started (word: {self.secret_word})")

    def finish_round(self, winner):
        """End the round. 'winner' is a Player, or None if nobody got it."""
        self.round_over = True
        if winner is not None:
            self.winner_name = winner.name
            winner.status = "won"
            winner.wins += 1
            winner.message = f"You won! The word was {self.secret_word}."
            self.event = f"{winner.name} guessed the word first!"
            for p in self.players:
                if p is not winner:
                    p.status = "lost"
                    p.message = f"{winner.name} guessed it first! The word was {self.secret_word}."
        else:
            self.event = "Nobody guessed the word."
            for p in self.players:
                p.status = "lost"
                p.message = f"Nobody got it. The word was {self.secret_word}."
        print(f"[SERVER] Round {self.round_number} over. Winner: {self.winner_name or 'nobody'}")

    def next_round(self, player):
        """Start another round for everyone, but only once the current one is over."""
        with self.lock:
            if not self.round_over:
                player.message = "The round is still in progress!"
                self.send_state(player)
                return
            self.start_round()
            self.event = f"{player.name} started round {self.round_number}."
            self.broadcast()

    # ---------- guessing ----------
    def check_guess(self, player, raw_letter):
        """Validate one player's guess and update their state."""
        with self.lock:
            if self.round_over:
                player.message = "Round is over. Click Next Round for a new word."
                self.send_state(player)
                return
            if player.status != "playing":
                player.message = "You're out of attempts. Wait for the round to end."
                self.send_state(player)
                return

            letter = str(raw_letter).strip().upper()

            # Make sure the input is a single letter A-Z
            if len(letter) != 1 or not letter.isalpha():
                player.message = "Invalid input. Enter a single letter (A-Z)."
                self.send_state(player)
                return

            # Do not punish the player for guessing the same letter twice
            if letter in player.guessed_letters:
                player.message = f"You already guessed '{letter}'. Try another."
                self.send_state(player)
                return

            player.guessed_letters.append(letter)

            if letter in self.secret_word:
                # Correct guess: did this player just finish the word?
                if all(ch in player.guessed_letters for ch in self.secret_word):
                    self.finish_round(player)
                else:
                    player.message = f"Nice! '{letter}' is in the word."
            else:
                # Wrong guess
                player.attempts_remaining -= 1
                if player.attempts_remaining <= 0:
                    player.attempts_remaining = 0
                    player.status = "lost"
                    player.message = "You're out of attempts! Waiting for the others..."
                    if not self.anyone_playing():
                        self.finish_round(None)
                else:
                    player.message = f"Sorry, '{letter}' is not in the word."

            self.broadcast()  # Everyone's progress list changed

    # ---------- sending state to clients ----------
    def build_state(self, player):
        """Create the dictionary this particular player receives."""
        secret = self.secret_word
        letters_in_word = set(secret)
        masked = " ".join(ch if ch in player.guessed_letters else "_" for ch in secret)

        roster = []
        for p in self.players:
            roster.append({
                "name": p.name,
                "status": p.status,
                "found": len(letters_in_word & set(p.guessed_letters)),
                "total": len(letters_in_word),
                "attempts": p.attempts_remaining,
                "wins": p.wins,
                "you": p is player,
            })

        return {
            "type": "state",
            "name": player.name,
            "masked_word": masked,
            "category": self.category,
            "guessed_letters": player.guessed_letters,
            "attempts_remaining": player.attempts_remaining,
            "max_attempts": MAX_ATTEMPTS,
            "status": player.status,
            "message": player.message,
            "answer": secret if self.round_over else None,
            "round": self.round_number,
            "round_over": self.round_over,
            "winner": self.winner_name,
            "player_count": len(self.players),
            "players": roster,
            "event": self.event,
        }

    def send_state(self, player):
        """Send the current state to one player."""
        try:
            send_json(player.conn, self.build_state(player))
        except OSError:
            pass  # That client's own thread will notice the broken connection

    def broadcast(self):
        """Send every player their own up-to-date state."""
        with self.lock:
            for p in list(self.players):
                self.send_state(p)


room = GameRoom()


# ------------------------------------------------------------------
# 4. One Thread Per Connected Client
# ------------------------------------------------------------------
def handle_client(conn, addr):
    """Read this client's messages until it disconnects."""
    print(f"[SERVER] Connection from {addr[0]}:{addr[1]}")

    # makefile() lets us read one complete line at a time from the TCP stream
    reader = conn.makefile("r", encoding="utf-8")
    player = None

    try:
        while True:
            line = reader.readline()
            if not line:
                break  # Empty string means the client closed the connection

            try:
                request = json.loads(line.strip())
            except json.JSONDecodeError:
                continue

            action = request.get("action")

            # The very first message must be "join" with the player's name
            if player is None:
                if action != "join":
                    send_json(conn, {"type": "join_error", "message": "Please join with a name first."})
                    break
                player, error = room.add_player(conn, request.get("name"))
                if error:
                    send_json(conn, {"type": "join_error", "message": error})
                    break
                continue

            if action == "guess":
                room.check_guess(player, request.get("letter", ""))
            elif action == "new_game":
                room.next_round(player)
            elif action == "disconnect":
                with room.lock:
                    send_json(conn, {"type": "bye", "message": "Disconnected from server."})
                break

    except (ConnectionResetError, BrokenPipeError, OSError) as err:
        print(f"[SERVER] Connection lost: {err}")
    finally:
        if player is not None:
            room.remove_player(player)
        reader.close()
        conn.close()
        print(f"[SERVER] Connection closed: {addr[0]}:{addr[1]}")


# ------------------------------------------------------------------
# 5. Main Server Loop
# ------------------------------------------------------------------
def get_local_ip():
    """Find this computer's LAN address (what other players should type as Host)."""
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.connect(("8.8.8.8", 80))  # No data is sent; this just picks a network route
        ip = probe.getsockname()[0]
        probe.close()
        return ip
    except OSError:
        return "127.0.0.1"


def start_server():
    """Create the TCP socket, bind to HOST:PORT, and accept many clients."""
    # AF_INET = IPv4 address, SOCK_STREAM = TCP connection
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    # Allow reusing the port right away if we restart the server
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind((HOST, PORT))
    server_sock.listen(MAX_PLAYERS)
    server_sock.settimeout(1.0)  # Wake up every second so Ctrl+C works on Windows too

    print(f"[SERVER] Listening on port {PORT} (Press Ctrl+C to stop)")
    print(f"[SERVER] Same computer: Host = 127.0.0.1")
    print(f"[SERVER] Other computers on your network: Host = {get_local_ip()}")

    try:
        while True:
            try:
                conn, addr = server_sock.accept()  # Wait for a client to connect
            except socket.timeout:
                continue
            conn.settimeout(None)
            # Each client gets its own thread so players can guess at the same time
            threading.Thread(target=handle_client, args=(conn, addr), daemon=True).start()
    except KeyboardInterrupt:
        print("\n[SERVER] Server stopped.")
    finally:
        server_sock.close()


if __name__ == "__main__":
    start_server()