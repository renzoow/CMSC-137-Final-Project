"""
CMSC 137 - Laboratory Exercise 6: Socket Programming
Project: Hangman: A Client-Server Word-Guessing Game (Server)
Proponents: Bretana, De Arroz, and Janiola

Description:
    A beginner-friendly TCP server for Hangman.
    It waits for a client to connect, picks a secret word, checks each guess,
    and sends the updated game state back to the client as JSON text.
"""

import json
import random
import socket

# ------------------------------------------------------------------
# 1. Server Settings & Word Bank
# ------------------------------------------------------------------
HOST = "127.0.0.1"  # Localhost (this computer)
PORT = 5050         # Port number to listen on
MAX_ATTEMPTS = 6    # Number of wrong guesses allowed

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
# 2. Hangman Game Logic (Runs on the Server)
# ------------------------------------------------------------------
class HangmanGame:
    """Stores the secret word, guesses, and rules for one round."""

    def __init__(self):
        self.secret_word = ""
        self.category = ""
        self.guessed_letters = []
        self.attempts_remaining = MAX_ATTEMPTS
        self.status = "idle"  # Can be: "idle", "playing", "won", or "lost"
        self.last_word = ""

    def start_new_game(self):
        """Pick a new word (avoiding the previous one) and reset the round."""
        choices = [item for item in WORD_LIST if item[0] != self.last_word]
        if not choices:
            choices = WORD_LIST

        self.secret_word, self.category = random.choice(choices)
        self.last_word = self.secret_word
        self.guessed_letters = []
        self.attempts_remaining = MAX_ATTEMPTS
        self.status = "playing"
        return self.make_state("New game started! Guess a letter.")

    def get_masked_word(self):
        """Build the word display, showing '_' for unguessed letters."""
        display = []
        for letter in self.secret_word:
            if letter in self.guessed_letters:
                display.append(letter)
            else:
                display.append("_")
        return " ".join(display)

    def check_guess(self, raw_letter):
        """Validate the player's guess and update the game state."""
        if self.status != "playing":
            return self.make_state("Round is over. Click Play Again for a new word.")

        letter = str(raw_letter).strip().upper()

        # Make sure the input is a single letter A-Z
        if len(letter) != 1 or not letter.isalpha():
            return self.make_state("Invalid input. Enter a single letter (A-Z).")

        # Do not punish the player for guessing the same letter twice
        if letter in self.guessed_letters:
            return self.make_state(f"You already guessed '{letter}'. Try another.")

        self.guessed_letters.append(letter)

        # Case 1: Correct guess
        if letter in self.secret_word:
            # Check if every letter in the secret word has been guessed
            if all(ch in self.guessed_letters for ch in self.secret_word):
                self.status = "won"
                return self.make_state(f"You won! The word was {self.secret_word}.")
            return self.make_state(f"Nice! '{letter}' is in the word.")

        # Case 2: Wrong guess
        self.attempts_remaining -= 1
        if self.attempts_remaining <= 0:
            self.attempts_remaining = 0
            self.status = "lost"
            return self.make_state(f"Game over! The word was {self.secret_word}.")

        return self.make_state(f"Sorry, '{letter}' is not in the word.")

    def make_state(self, message):
        """Create a dictionary with all game info to send to the client."""
        # Hide the secret answer until the round ends
        answer = self.secret_word if self.status in ("won", "lost") else None
        return {
            "type": "state",
            "masked_word": self.get_masked_word(),
            "category": self.category,
            "guessed_letters": self.guessed_letters,
            "attempts_remaining": self.attempts_remaining,
            "max_attempts": MAX_ATTEMPTS,
            "status": self.status,
            "message": message,
            "answer": answer,
        }


# ------------------------------------------------------------------
# 3. Socket Helper Functions
# ------------------------------------------------------------------
def send_json(conn, data):
    """Convert a dictionary to a JSON line and send it over the TCP socket."""
    text = json.dumps(data) + "\n"  # '\n' marks the end of one message
    conn.sendall(text.encode("utf-8"))


def handle_client(conn, addr):
    """Handle all messages from one connected client until it disconnects."""
    print(f"[SERVER] Client connected: {addr[0]}:{addr[1]}")
    game = HangmanGame()

    # makefile() lets us read one complete line at a time from the TCP stream
    reader = conn.makefile("r", encoding="utf-8")

    try:
        # Start the first round as soon as the client connects
        send_json(conn, game.start_new_game())

        while True:
            line = reader.readline()
            if not line:
                # Empty string means the client closed the connection
                break

            try:
                request = json.loads(line.strip())
            except json.JSONDecodeError:
                send_json(conn, game.make_state("Invalid message format."))
                continue

            action = request.get("action")
            if action == "new_game":
                send_json(conn, game.start_new_game())
            elif action == "guess":
                send_json(conn, game.check_guess(request.get("letter", "")))
            elif action == "disconnect":
                send_json(conn, {"type": "bye", "message": "Disconnected from server."})
                break
            else:
                send_json(conn, game.make_state(f"Unknown action: {action}"))

    except (ConnectionResetError, BrokenPipeError, OSError) as err:
        print(f"[SERVER] Connection lost: {err}")
    finally:
        reader.close()
        conn.close()
        print(f"[SERVER] Client disconnected: {addr[0]}:{addr[1]}")


# ------------------------------------------------------------------
# 4. Main Server Loop
# ------------------------------------------------------------------
def start_server():
    """Create the TCP socket, bind to HOST:PORT, and wait for a client."""
    # AF_INET = IPv4 address, SOCK_STREAM = TCP connection
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    # Allow reusing the port right away if we restart the server
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind((HOST, PORT))
    server_sock.listen(1)  # Accept 1 client at a time
    print(f"[SERVER] Listening on {HOST}:{PORT} (Press Ctrl+C to stop)")

    try:
        while True:
            conn, addr = server_sock.accept()  # Wait for a client to connect
            handle_client(conn, addr)
    except KeyboardInterrupt:
        print("\n[SERVER] Server stopped.")
    finally:
        server_sock.close()


if __name__ == "__main__":
    start_server()
