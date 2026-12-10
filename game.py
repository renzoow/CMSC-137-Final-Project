"""Game rules: players, rounds, and guesses."""

import random
import threading

from common import MAX_NAME_LENGTH, send_json


# ==============================================================
#  SETTINGS AND WORD LIST
# ==============================================================

MAX_ATTEMPTS = 6
MAX_PLAYERS = 6

# (word, category)
WORDS = [(word, "Networking") for word in
         "SOCKET NETWORK PROTOCOL PACKET SERVER CLIENT LATENCY BANDWIDTH HANDSHAKE PAYLOAD GATEWAY PORT".split()]
WORDS += [("ROUTER", "Hardware"), ("SWITCH", "Hardware"), ("FIREWALL", "Security"),
          ("DOMAIN", "Web & DNS"), ("STREAM", "Data Flow"), ("HANGMAN", "Classic Game"),
          ("PYTHON", "Programming"), ("TKINTER", "Programming")]


# ==============================================================
#  ONE PLAYER
# ==============================================================

class Player:
    """
    One connected player: their connection, name and total wins,
    plus their own progress this round (letters guessed, lives left).
    """

    def __init__(self, conn, name):
        self.conn = conn
        self.name = name
        self.wins = 0
        self.message = ""
        self.reset()
        self.status = "waiting"  # "playing", "won", "lost", or "waiting"

    def reset(self):
        """Fresh start for a new round: no letters guessed, all 6 lives back."""
        self.guessed = []
        self.attempts = MAX_ATTEMPTS
        self.status = "playing"


# ==============================================================
#  THE GAME ROOM (shared by everyone)
# ==============================================================

class GameRoom:
    """
    One shared secret word per round; players race to guess it.

    Everyone guesses the SAME word, but each player has their own
    guesses and lives. Example with the word "PORT":
        Ana guessed P, O  ->  sees "P O _ _"
        Ben guessed T     ->  sees "_ _ _ T"
    """

    def __init__(self):
        self.lock = threading.RLock()  # Only one thread may change the game at a time
        self.players = []
        self.word = self.category = self.event = ""
        self.round = 0
        self.round_over = True

    # ---------- joining and leaving ----------

    def add_player(self, conn, name):
        """
        Let a new player in. Returns (player, None) or (None, error message).

        The name can't be empty, longer than 12 characters, or already
        taken ("ana" and "Ana" count as the same). The room holds 6 max.
        """
        name = " ".join(str(name or "").split())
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
            self.players.append(player)
            if len(self.players) == 1:
                self.start_round()
            elif self.round_over:
                player.message = "Round finished. Click Next Round to race again!"
            else:
                player.reset()
                player.message = "Race in progress! Be the first to guess the word."

            self.event = f"{name} joined the game."
            print(f"[SERVER] {name} joined ({len(self.players)} online)")
            self.broadcast()
            return player, None

    def remove_player(self, player):
        """
        Take a player out when they quit or lose connection.
        If nobody left is still playing, end the round so the game doesn't get stuck.
        """
        with self.lock:
            self.players.remove(player)
            self.event = f"{player.name} left the game."
            print(f"[SERVER] {player.name} left ({len(self.players)} online)")
            if self.players and not self.round_over and not self.anyone_playing():
                self.finish_round()
            self.broadcast()

    def anyone_playing(self):
        return any(p.status == "playing" for p in self.players)

    # ---------- rounds ----------

    def start_round(self):
        """Pick a new secret word (never the same as last round) and reset everyone."""
        self.word, self.category = random.choice([w for w in WORDS if w[0] != self.word])
        self.round += 1
        self.round_over = False
        for p in self.players:
            p.reset()
            p.message = "New round! Be the first to guess the word."
        print(f"[SERVER] Round {self.round} started (word: {self.word})")

    def finish_round(self, winner=None):
        """
        End the round and tell everyone the word.
        The winner (if any) gets +1 win; everyone else is marked "lost".
        """
        self.round_over = True
        self.event = f"{winner.name} guessed the word first!" if winner else "Nobody guessed the word."
        for p in self.players:
            p.status = "lost"
            p.message = (f"{winner.name} guessed it first! The word was {self.word}." if winner
                         else f"Nobody got it. The word was {self.word}.")
        if winner:
            winner.status = "won"
            winner.wins += 1
            winner.message = f"You won! The word was {self.word}."
        print(f"[SERVER] Round {self.round} over. Winner: {winner.name if winner else 'nobody'}")

    def next_round(self, player):
        """A player clicked Next Round. Only works once the current round is over."""
        with self.lock:
            if not self.round_over:
                player.message = "The round is still in progress!"
                self.send_state(player)
                return
            self.start_round()
            self.event = f"{player.name} started round {self.round}."
            self.broadcast()

    # ---------- guessing ----------

    def check_guess(self, player, letter):
        """
        Check one guessed letter.

            Bad guess ("5", "AB", already tried)  ->  message only, no life lost
            Wrong letter                          ->  lose 1 life (out at 0)
            Right letter                          ->  "_ O _ _" after O in "PORT"
            Every letter found                    ->  this player wins the round
        """
        with self.lock:
            letter = str(letter).strip().upper()

            error = None
            if self.round_over:
                error = "Round is over. Click Next Round for a new word."
            elif player.status != "playing":
                error = "You're out of attempts. Wait for the round to end."
            elif len(letter) != 1 or not letter.isalpha():
                error = "Invalid input. Enter a single letter (A-Z)."
            elif letter in player.guessed:
                error = f"You already guessed '{letter}'. Try another."
            if error:
                player.message = error
                self.send_state(player)
                return

            player.guessed.append(letter)
            if letter not in self.word:
                player.attempts -= 1
                player.message = f"Sorry, '{letter}' is not in the word."
                if player.attempts == 0:
                    player.status = "lost"
                    player.message = "You're out of attempts! Waiting for the others..."
                    if not self.anyone_playing():
                        self.finish_round()
            elif set(self.word) <= set(player.guessed):  # Every letter found
                self.finish_round(player)
            else:
                player.message = f"Nice! '{letter}' is in the word."
            self.broadcast()

    # ---------- sending the game to players ----------

    def send_state(self, player):
        """
        Send one player their view of the game. The secret word stays here.

        Example message:
            {"type": "state", "masked_word": "P _ _ T", "attempts_remaining": 4, ...}
        """
        letters = set(self.word)
        state = {
            "type": "state",
            "masked_word": " ".join(c if c in player.guessed else "_" for c in self.word),
            "category": self.category,
            "guessed_letters": player.guessed,
            "attempts_remaining": player.attempts,
            "max_attempts": MAX_ATTEMPTS,
            "status": player.status,
            "message": player.message,
            "round_over": self.round_over,
            "event": self.event,
            "players": [{"name": p.name, "status": p.status, "wins": p.wins, "you": p is player,
                         "found": len(letters & set(p.guessed)), "total": len(letters)}
                        for p in self.players],
        }
        try:
            send_json(player.conn, state)
        except OSError:
            pass  # That player's own thread will notice the broken connection

    def broadcast(self):
        """Send every player their updated view."""
        for p in self.players:
            self.send_state(p)
