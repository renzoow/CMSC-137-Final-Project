"""
CMSC 137 - Laboratory Exercise 6: Socket Programming
Project: Hangman: A Client-Server Word-Guessing Game (Client)
Proponents: Bretana, De Arroz, and Janiola

Description:
    A beginner-friendly Tkinter GUI client for Hangman.
    It connects to the TCP server, sends player guesses and commands as JSON,
    and updates the screen (gallows drawing, letter tiles, hearts, scoreboard,
    and win confetti) based on the server's responses.
"""

import json
import queue
import random
import socket
import threading
import tkinter as tk
from tkinter import messagebox

# ------------------------------------------------------------------
# 1. Default Settings & Color Theme
# ------------------------------------------------------------------
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 5050

BG_MAIN = "#0f172a"       # Dark navy background
BG_CARD = "#1e293b"       # Card panel background
BORDER = "#334155"        # Subtle border color
TEXT_LIGHT = "#f8fafc"    # White-ish text
TEXT_MUTED = "#94a3b8"    # Gray text
BLUE = "#38bdf8"          # Sky blue highlight
INDIGO = "#6366f1"        # Connect button color
GREEN = "#22c55e"         # Win / correct color
GREEN_DARK = "#14532d"
RED = "#f43f5e"           # Loss / wrong color
RED_DARK = "#4c0519"
GOLD = "#facc15"          # Scoreboard highlight


# ------------------------------------------------------------------
# 2. Main Client Application
# ------------------------------------------------------------------
class HangmanClient:
    """Builds the Tkinter window and handles TCP communication with the server."""

    def __init__(self, root):
        self.root = root
        self.root.title("Hangman Arcade - LE6")
        self.root.resizable(False, False)
        self.root.configure(bg=BG_MAIN)

        # Socket and thread variables
        self.sock = None
        self.reader = None
        self.connected = False
        self.inbox = queue.Queue()  # Passes messages safely from socket thread to UI

        # Game & scoreboard variables
        self.status = "idle"
        self.guessed_letters = []
        self.wins = 0
        self.losses = 0
        self.streak = 0
        self.last_scored_round = None

        # Confetti animation list
        self.confetti = []
        self.confetti_job = None

        # References to dynamic widgets
        self.word_tiles = []
        self.key_labels = {}

        # Build the screen and start checking the message inbox
        self.build_ui()
        self.check_inbox()

        # Allow typing letters A-Z on the physical keyboard
        self.root.bind("<Key>", self.on_key_press)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def make_button(self, parent, text, command, bg_color):
        """Create a simple clickable label button (colors work cleanly on macOS)."""
        btn = tk.Label(
            parent,
            text=text,
            bg=bg_color,
            fg=TEXT_LIGHT,
            font=("Helvetica", 10, "bold"),
            padx=12,
            pady=5,
            cursor="hand2",
        )
        btn.bind("<Button-1>", lambda _event: command())
        return btn

    # ------------------------------------------------------------------
    # 3. Building the User Interface
    # ------------------------------------------------------------------
    def build_ui(self):
        """Create all panels, buttons, canvas, and keyboard tiles."""
        # Header & Scoreboard
        header = tk.Frame(self.root, bg="#162032", padx=16, pady=10)
        header.pack(fill="x")

        tk.Label(header, text="HANGMAN ARCADE", bg="#162032", fg=BLUE, font=("Helvetica", 15, "bold")).pack(side="left")

        self.score_label = tk.Label(
            header,
            text="Wins: 0  |  Losses: 0  |  Streak: 0",
            bg=BG_CARD,
            fg=GOLD,
            font=("Helvetica", 10, "bold"),
            padx=10,
            pady=4,
        )
        self.score_label.pack(side="right")

        # Connection Bar (Host, Port, Connect button, Status)
        conn_bar = tk.Frame(self.root, bg=BG_CARD, padx=14, pady=8, highlightbackground=BORDER, highlightthickness=1)
        conn_bar.pack(fill="x", padx=14, pady=(10, 6))

        tk.Label(conn_bar, text="Host:", bg=BG_CARD, fg=TEXT_MUTED, font=("Helvetica", 10, "bold")).pack(side="left")
        self.host_entry = tk.Entry(conn_bar, width=13, font=("Courier", 10, "bold"), bg=BG_MAIN, fg=TEXT_LIGHT, relief="flat")
        self.host_entry.insert(0, DEFAULT_HOST)
        self.host_entry.pack(side="left", padx=(6, 12), ipady=3)

        tk.Label(conn_bar, text="Port:", bg=BG_CARD, fg=TEXT_MUTED, font=("Helvetica", 10, "bold")).pack(side="left")
        self.port_entry = tk.Entry(conn_bar, width=6, font=("Courier", 10, "bold"), bg=BG_MAIN, fg=TEXT_LIGHT, relief="flat")
        self.port_entry.insert(0, str(DEFAULT_PORT))
        self.port_entry.pack(side="left", padx=(6, 12), ipady=3)

        self.connect_btn = self.make_button(conn_bar, "Connect", self.toggle_connection, INDIGO)
        self.connect_btn.pack(side="left")

        self.conn_status = tk.Label(conn_bar, text="● Disconnected", bg=BG_CARD, fg=RED, font=("Helvetica", 10, "bold"))
        self.conn_status.pack(side="right")

        # Main Area: Left = Hangman Canvas, Right = Word & Info
        main_area = tk.Frame(self.root, bg=BG_MAIN, padx=14, pady=8)
        main_area.pack(fill="both")

        self.canvas = tk.Canvas(main_area, width=250, height=250, bg="#0b1220", highlightbackground=BORDER, highlightthickness=2)
        self.canvas.pack(side="left", padx=(0, 14))
        self.draw_scene(wrong_guesses=0, status="idle")

        info_card = tk.Frame(main_area, bg=BG_CARD, padx=16, pady=14, highlightbackground=BORDER, highlightthickness=1)
        info_card.pack(side="left", fill="both", expand=True)

        # Category badge & Hearts row
        top_row = tk.Frame(info_card, bg=BG_CARD)
        top_row.pack(fill="x", pady=(0, 10))

        self.category_label = tk.Label(top_row, text="CATEGORY: --", bg="#0c4a6e", fg=BLUE, font=("Helvetica", 9, "bold"), padx=8, pady=3)
        self.category_label.pack(side="left")

        self.hearts_label = tk.Label(top_row, text="♥ ♥ ♥ ♥ ♥ ♥", bg=BG_CARD, fg=RED, font=("Helvetica", 13, "bold"))
        self.hearts_label.pack(side="right")

        # Word letter tiles container
        self.tiles_frame = tk.Frame(info_card, bg=BG_CARD, pady=10)
        self.tiles_frame.pack(fill="x")
        self.render_word_tiles("_ _ _ _ _", "idle")

        self.attempts_label = tk.Label(info_card, text="Attempts Remaining: - / 6", bg=BG_CARD, fg=TEXT_LIGHT, font=("Helvetica", 10, "bold"))
        self.attempts_label.pack(anchor="w", pady=(4, 2))

        self.guessed_label = tk.Label(info_card, text="Guessed Letters: None", bg=BG_CARD, fg=TEXT_MUTED, font=("Helvetica", 9), wraplength=330, justify="left")
        self.guessed_label.pack(anchor="w", pady=(0, 10))

        self.message_label = tk.Label(
            info_card,
            text="Click Connect to start playing!",
            bg=BG_MAIN,
            fg=TEXT_LIGHT,
            font=("Helvetica", 10, "bold"),
            wraplength=330,
            justify="left",
            padx=10,
            pady=8,
        )
        self.message_label.pack(fill="x", pady=(0, 10))

        # Manual text input (lets you type letters or test invalid input)
        input_row = tk.Frame(info_card, bg=BG_CARD)
        input_row.pack(anchor="w")

        tk.Label(input_row, text="Type guess:", bg=BG_CARD, fg=TEXT_MUTED, font=("Helvetica", 10)).pack(side="left")
        self.guess_entry = tk.Entry(input_row, width=6, font=("Courier", 12, "bold"), justify="center", bg=BG_MAIN, fg=TEXT_LIGHT, relief="flat")
        self.guess_entry.pack(side="left", padx=8, ipady=3)
        self.guess_entry.bind("<Return>", lambda _event: self.submit_text_guess())

        self.submit_btn = self.make_button(input_row, "Submit", self.submit_text_guess, "#0284c7")
        self.submit_btn.pack(side="left")

        # On-screen QWERTY Keyboard
        kb_card = tk.Frame(self.root, bg=BG_CARD, padx=14, pady=10, highlightbackground=BORDER, highlightthickness=1)
        kb_card.pack(fill="x", padx=14, pady=(4, 8))

        for row_letters in ["QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM"]:
            row_frame = tk.Frame(kb_card, bg=BG_CARD)
            row_frame.pack(pady=3)
            for letter in row_letters:
                key = tk.Label(
                    row_frame,
                    text=letter,
                    width=3,
                    font=("Helvetica", 11, "bold"),
                    bg="#1e293b",
                    fg="#475569",
                    pady=5,
                )
                key.pack(side="left", padx=3)
                key.bind("<Button-1>", lambda _e, ch=letter: self.on_key_tile_click(ch))
                self.key_labels[letter] = key

        # Bottom Buttons (Play Again & Quit)
        bottom_bar = tk.Frame(self.root, bg=BG_MAIN)
        bottom_bar.pack(fill="x", padx=14, pady=(2, 12))

        self.replay_btn = self.make_button(bottom_bar, "↻  Play Again (New Word)", self.request_new_game, "#16a34a")
        self.replay_btn.pack(side="left")

        self.quit_btn = self.make_button(bottom_bar, "Quit", self.on_close, "#475569")
        self.quit_btn.pack(side="right")

    # ------------------------------------------------------------------
    # 4. TCP Socket Connection & Messaging
    # ------------------------------------------------------------------
    def toggle_connection(self):
        """Connect to the server, or disconnect if already connected."""
        if self.connected:
            self.disconnect(notify_server=True)
        else:
            self.connect()

    def connect(self):
        """Open a TCP socket to the server and start listening in the background."""
        host = self.host_entry.get().strip()
        try:
            port = int(self.port_entry.get().strip())
        except ValueError:
            messagebox.showwarning("Invalid Port", "Please enter a valid port number (e.g. 5050).")
            return

        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.connect((host, port))
        except OSError as err:
            messagebox.showerror("Connection Failed", f"Could not connect to {host}:{port}\n{err}")
            return

        self.sock = sock
        self.reader = sock.makefile("r", encoding="utf-8")
        self.connected = True

        self.connect_btn.config(text="Disconnect", bg="#dc2626")
        self.conn_status.config(text=f"● Connected ({host}:{port})", fg=GREEN)
        self.host_entry.config(state="disabled")
        self.port_entry.config(state="disabled")

        # Start a background thread so waiting for server data won't freeze the UI
        threading.Thread(target=self.listen_to_server, daemon=True).start()

    def listen_to_server(self):
        """Background thread: read JSON lines from the server and put them in the inbox."""
        try:
            while True:
                line = self.reader.readline()
                if not line:
                    break
                msg = json.loads(line.strip())
                self.inbox.put(("message", msg))
        except (OSError, ValueError, json.JSONDecodeError):
            pass
        finally:
            self.inbox.put(("disconnect", None))

    def check_inbox(self):
        """Check every 50ms for new server messages and update the UI safely."""
        while not self.inbox.empty():
            kind, data = self.inbox.get_nowait()
            if kind == "message":
                self.handle_server_message(data)
            elif kind == "disconnect" and self.connected:
                self.disconnect(notify_server=False)
                self.message_label.config(text="Disconnected from server.", bg=RED_DARK, fg="#fecdd3")

        self.root.after(50, self.check_inbox)

    def send_json(self, data):
        """Send a dictionary to the server as a JSON line."""
        if not self.connected or not self.sock:
            return
        try:
            text = json.dumps(data) + "\n"
            self.sock.sendall(text.encode("utf-8"))
        except OSError:
            self.disconnect(notify_server=False)

    def disconnect(self, notify_server=False):
        """Close the socket and reset the connection controls."""
        if notify_server and self.connected:
            self.send_json({"action": "disconnect"})

        self.connected = False
        self.status = "idle"
        self.guessed_letters = []

        if self.reader:
            try:
                self.reader.close()
            except OSError:
                pass
            self.reader = None

        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None

        self.connect_btn.config(text="Connect", bg=INDIGO)
        self.conn_status.config(text="● Disconnected", fg=RED)
        self.host_entry.config(state="normal")
        self.port_entry.config(state="normal")
        self.update_keyboard_colors("")

    # ------------------------------------------------------------------
    # 5. Player Actions
    # ------------------------------------------------------------------
    def on_key_press(self, event):
        """Send a guess when the player presses A-Z on their physical keyboard."""
        if not self.connected or self.status != "playing":
            return
        if self.root.focus_get() in (self.host_entry, self.port_entry, self.guess_entry):
            return
        letter = event.char.upper()
        if len(letter) == 1 and letter.isalpha():
            self.send_guess(letter)

    def on_key_tile_click(self, letter):
        """Send a guess when an on-screen QWERTY tile is clicked."""
        if self.connected and self.status == "playing" and letter not in self.guessed_letters:
            self.send_guess(letter)

    def submit_text_guess(self):
        """Send whatever text is in the input box to the server."""
        if not self.connected or self.status != "playing":
            return
        text = self.guess_entry.get()
        self.guess_entry.delete(0, tk.END)
        self.send_guess(text)

    def send_guess(self, letter):
        """Send a 'guess' action to the server."""
        self.send_json({"action": "guess", "letter": letter})

    def request_new_game(self):
        """Ask the server for a new word."""
        if self.connected:
            self.stop_confetti()
            self.send_json({"action": "new_game"})

    # ------------------------------------------------------------------
    # 6. Updating the Screen from Server State
    # ------------------------------------------------------------------
    def handle_server_message(self, msg):
        """Update all UI widgets using the game state sent by the server."""
        if msg.get("type") == "bye":
            self.disconnect(notify_server=False)
            self.message_label.config(text=msg.get("message", "Disconnected."), bg=BG_MAIN, fg=TEXT_LIGHT)
            return

        if msg.get("type") != "state":
            return

        masked_word = msg.get("masked_word", "")
        category = msg.get("category", "General")
        self.guessed_letters = msg.get("guessed_letters", [])
        attempts_left = msg.get("attempts_remaining", 0)
        max_attempts = msg.get("max_attempts", 6)
        self.status = msg.get("status", "playing")
        feedback = msg.get("message", "")

        # Update category, hearts, word tiles, and text labels
        self.category_label.config(text=f"CATEGORY: {category.upper()}")
        hearts = ("♥ " * attempts_left) + ("♡ " * (max_attempts - attempts_left))
        self.hearts_label.config(text=hearts.strip(), fg=RED if attempts_left > 2 else GOLD)

        self.render_word_tiles(masked_word, self.status)
        self.attempts_label.config(text=f"Attempts Remaining: {attempts_left} / {max_attempts}")
        guessed_text = ", ".join(self.guessed_letters) if self.guessed_letters else "None"
        self.guessed_label.config(text=f"Guessed Letters: {guessed_text}")

        # Update Hangman drawing
        wrong_guesses = max_attempts - attempts_left
        self.draw_scene(wrong_guesses, self.status)

        # Update message banner and scoreboard
        if self.status == "playing":
            self.last_scored_round = None
            self.stop_confetti()
            self.message_label.config(text=feedback, bg=BG_MAIN, fg=BLUE)
        elif self.status == "won":
            if self.last_scored_round != "won":
                self.wins += 1
                self.streak += 1
                self.last_scored_round = "won"
                self.start_confetti()
            self.message_label.config(text=feedback, bg=GREEN_DARK, fg="#bbf7d0")
        elif self.status == "lost":
            if self.last_scored_round != "lost":
                self.losses += 1
                self.streak = 0
                self.last_scored_round = "lost"
            self.message_label.config(text=feedback, bg=RED_DARK, fg="#fecdd3")

        self.score_label.config(text=f"Wins: {self.wins}  |  Losses: {self.losses}  |  Streak: {self.streak}")
        self.update_keyboard_colors(masked_word)

    def render_word_tiles(self, masked_word, status):
        """Draw one box per letter of the secret word."""
        for tile in self.word_tiles:
            tile.destroy()
        self.word_tiles.clear()

        for ch in masked_word.split(" "):
            revealed = ch != "_"
            if status == "won":
                bg, fg, border = GREEN_DARK, "#86efac", GREEN
            elif status == "lost":
                bg, fg, border = RED_DARK, "#fecdd3", RED
            elif revealed:
                bg, fg, border = "#0f2942", BLUE, BLUE
            else:
                bg, fg, border = BG_MAIN, TEXT_MUTED, BORDER

            tile = tk.Label(
                self.tiles_frame,
                text=ch if revealed else " ",
                width=2,
                font=("Courier", 18, "bold"),
                bg=bg,
                fg=fg,
                pady=4,
                highlightbackground=border,
                highlightthickness=2,
            )
            tile.pack(side="left", padx=3)
            self.word_tiles.append(tile)

    def update_keyboard_colors(self, masked_word):
        """Color each QWERTY key based on whether it was a hit, miss, or unused."""
        revealed_chars = set(masked_word.replace(" ", ""))
        is_playing = self.connected and self.status == "playing"

        for letter, key in self.key_labels.items():
            if not self.connected:
                key.config(bg="#1e293b", fg="#475569", cursor="arrow")
            elif letter in self.guessed_letters:
                if letter in revealed_chars:
                    key.config(bg="#16a34a", fg="white", cursor="arrow")
                else:
                    key.config(bg="#9f1239", fg="#fecdd3", cursor="arrow")
            elif is_playing:
                key.config(bg="#334155", fg=TEXT_LIGHT, cursor="hand2")
            else:
                key.config(bg="#1e293b", fg="#475569", cursor="arrow")

    # ------------------------------------------------------------------
    # 7. Drawing the Hangman & Win Confetti
    # ------------------------------------------------------------------
    def draw_scene(self, wrong_guesses, status="playing"):
        """Draw the night sky, gallows, and stick figure on the canvas."""
        c = self.canvas
        c.delete("all")

        # Background stars and grass
        for x, y in [(25, 22), (70, 18), (195, 28), (225, 55), (40, 75), (210, 110)]:
            c.create_oval(x, y, x + 2, y + 2, fill="#475569", outline="")
        c.create_rectangle(0, 215, 250, 250, fill=GREEN_DARK, outline="")
        c.create_line(0, 215, 250, 215, fill=GREEN, width=2)

        # Wooden gallows
        c.create_rectangle(32, 208, 130, 218, fill="#78350f", outline="#b45309")
        c.create_rectangle(58, 30, 68, 210, fill="#b45309", outline="#78350f")
        c.create_rectangle(58, 30, 165, 38, fill="#b45309", outline="#78350f")
        c.create_line(68, 62, 96, 38, fill="#78350f", width=5)
        c.create_line(155, 38, 155, 62, fill="#d97706", width=3)

        # Cheering character if the player won
        if status == "won":
            cx, cy = 155, 135
            c.create_oval(cx - 18, cy - 36, cx + 18, cy, fill="#fde68a", outline="#f59e0b", width=2)
            c.create_oval(cx - 7, cy - 24, cx - 3, cy - 20, fill=BG_MAIN)
            c.create_oval(cx + 3, cy - 24, cx + 7, cy - 20, fill=BG_MAIN)
            c.create_arc(cx - 9, cy - 20, cx + 9, cy - 8, start=200, extent=140, style="arc", width=2, outline=BG_MAIN)
            c.create_line(cx, cy, cx, cy + 44, fill=BLUE, width=4)
            c.create_line(cx, cy + 12, cx - 26, cy - 12, fill=BLUE, width=4)
            c.create_line(cx, cy + 12, cx + 26, cy - 12, fill=BLUE, width=4)
            c.create_line(cx, cy + 44, cx - 18, cy + 75, fill=BLUE, width=4)
            c.create_line(cx, cy + 44, cx + 18, cy + 75, fill=BLUE, width=4)
            return

        # Stick figure parts (drawn step by step for wrong guesses 1 to 6)
        cx = 155
        if wrong_guesses >= 1:
            c.create_oval(cx - 18, 62, cx + 18, 98, fill="#fde68a", outline="#f59e0b", width=2)
            if status == "lost":
                c.create_line(cx - 9, 73, cx - 3, 79, width=2, fill="#dc2626")
                c.create_line(cx - 3, 73, cx - 9, 79, width=2, fill="#dc2626")
                c.create_line(cx + 3, 73, cx + 9, 79, width=2, fill="#dc2626")
                c.create_line(cx + 9, 73, cx + 3, 79, width=2, fill="#dc2626")
                c.create_arc(cx - 8, 84, cx + 8, 94, start=20, extent=140, style="arc", width=2, outline="#dc2626")
            else:
                c.create_oval(cx - 7, 74, cx - 3, 78, fill=BG_MAIN)
                c.create_oval(cx + 3, 74, cx + 7, 78, fill=BG_MAIN)
                c.create_line(cx - 6, 86, cx + 6, 86, width=2, fill=BG_MAIN)

        if wrong_guesses >= 2:
            c.create_line(cx, 98, cx, 152, width=4, fill=TEXT_LIGHT)        # Body
        if wrong_guesses >= 3:
            c.create_line(cx, 110, cx - 26, 134, width=4, fill=TEXT_LIGHT)  # Left arm
        if wrong_guesses >= 4:
            c.create_line(cx, 110, cx + 26, 134, width=4, fill=TEXT_LIGHT)  # Right arm
        if wrong_guesses >= 5:
            c.create_line(cx, 152, cx - 20, 188, width=4, fill=TEXT_LIGHT)  # Left leg
        if wrong_guesses >= 6:
            c.create_line(cx, 152, cx + 20, 188, width=4, fill=TEXT_LIGHT)  # Right leg

    def start_confetti(self):
        """Create falling confetti squares when the player wins."""
        self.stop_confetti()
        colors = [GREEN, BLUE, GOLD, RED, "#a855f7"]
        for _ in range(25):
            x = random.randint(10, 240)
            y = random.randint(-30, 50)
            piece = self.canvas.create_rectangle(x, y, x + 6, y + 6, fill=random.choice(colors), outline="")
            self.confetti.append((piece, random.uniform(3, 5)))
        self.animate_confetti()

    def animate_confetti(self):
        """Move confetti down each frame until it leaves the canvas."""
        remaining = []
        for piece, speed in self.confetti:
            self.canvas.move(piece, 0, speed)
            coords = self.canvas.coords(piece)
            if coords and coords[1] < 255:
                remaining.append((piece, speed))
            else:
                self.canvas.delete(piece)
        self.confetti = remaining
        if self.confetti:
            self.confetti_job = self.root.after(40, self.animate_confetti)

    def stop_confetti(self):
        """Stop confetti animation and remove any leftover squares."""
        if self.confetti_job is not None:
            self.root.after_cancel(self.confetti_job)
            self.confetti_job = None
        for piece, _speed in self.confetti:
            self.canvas.delete(piece)
        self.confetti.clear()

    def on_close(self):
        """Cleanly disconnect and close the window."""
        self.stop_confetti()
        self.disconnect(notify_server=True)
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = HangmanClient(root)
    root.mainloop()
