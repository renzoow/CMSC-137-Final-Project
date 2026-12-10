"""
CMSC 137 - Laboratory Exercise 6: Socket Programming
Project: Hangman: A Client-Server Word-Guessing Game (Client)
Proponents: Bretana, De Arroz, and Janiola

Description:
    The Tkinter window for Hangman (multiplayer race mode).

    How the client works, in plain words:
      1. A welcome screen tells the player to click CONNECT.
      2. The player types a name and the client connects to the server (TCP).
      3. Every guess is sent to the server as a small JSON message.
      4. The server answers with the new game state (word, attempts, players...)
         and the client redraws the screen from it.
    The client never knows the secret word. The server decides everything.

File layout:
      1. Settings and colors
      2. HangmanClient class
           A. Building the screen
           B. Welcome screen and pulsing buttons
           C. Connecting to the server
           D. Player actions (guessing, next round)
           E. Reading messages from the server
           F. Drawing (word tiles, keyboard, hangman, confetti)
"""

import json
import queue
import random
import socket
import threading
import tkinter as tk
from tkinter import messagebox

# ------------------------------------------------------------------
# 1. Settings and Colors
# ------------------------------------------------------------------
DEFAULT_HOST = "127.0.0.1"   # 127.0.0.1 means "this same computer"
DEFAULT_PORT = 5050
MAX_NAME_LENGTH = 12
SCENE_SIZE = 200              # Starting size of the hangman drawing (it grows with the window)
MAX_COLUMN_WIDTH = 1250       # The game never stretches wider than this (it stays centered)
WIDE_LAYOUT_WIDTH = 1000      # At this width the word moves BESIDE the drawing instead of below it

BG_MAIN = "#0f172a"       # Dark navy background
BG_CARD = "#1e293b"       # Card panel background
BORDER = "#334155"        # Subtle border color
TEXT_LIGHT = "#f8fafc"    # White-ish text
TEXT_MUTED = "#94a3b8"    # Gray text
BLUE = "#38bdf8"          # Sky blue highlight
GREEN = "#22c55e"         # Win / correct color
GREEN_DARK = "#14532d"
GREEN_LIGHT = "#4ade80"   # Play button color while pulsing
RED = "#f43f5e"           # Loss / wrong / disconnected color
RED_DARK = "#4c0519"
GOLD = "#facc15"          # Scoreboard highlight


# ------------------------------------------------------------------
# 2. The Client Application
# ------------------------------------------------------------------
class HangmanClient:
    """Builds the window and talks to the server."""

    def __init__(self, root):
        self.root = root
        self.root.title("Hangman Arcade - LE6")
        self.root.resizable(True, True)  # The layout stretches when the window is resized
        self.root.configure(bg=BG_MAIN)

        # --- Connection variables ---
        self.sock = None                # The TCP socket (None when disconnected)
        self.reader = None              # Lets us read the server's replies line by line
        self.connected = False
        self.inbox = queue.Queue()      # The background thread drops server messages here

        # --- Game variables (copied from the server's replies) ---
        self.player_name = ""
        self.status = "idle"            # "playing", "won", "lost", "waiting" or "idle"
        self.round_over = True
        self.guessed_letters = []

        # --- Personal scoreboard ---
        self.wins = 0
        self.losses = 0
        self.streak = 0
        self.last_scored_round = None   # Stops us from counting the same result twice

        # --- Animations ---
        self.confetti = []              # List of (shape, speed)
        self.confetti_job = None
        self.pulse_job = None
        self.pulse_on = False

        # --- Widgets we need to change later ---
        self.word_tiles = []
        self.key_labels = {}
        self.player_rows = []

        # --- Responsive layout (changes when the window is resized) ---
        self.scene_size = SCENE_SIZE            # Current size of the hangman drawing
        self.last_scene = (0, "idle")           # Remembered so we can redraw after a resize
        self.last_tiles = ("_ _ _ _ _", "idle")
        self.ui_scale = 1.0                     # 1.0 = starting size, bigger = larger tiles/keys
        self.wide_layout = None
        self.layout_job = None

        self.build_ui()
        self.show_welcome_screen()      # Start on the "please connect" screen

        self.finish_layout_setup()
        self.check_inbox()              # Start watching for server messages

        # Let the player type letters on the physical keyboard
        self.root.bind("<Key>", self.on_key_press)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ==================================================================
    # A. Building the Screen
    # ==================================================================
    def make_button(self, parent, text, command, bg_color):
        """Make a clickable button (a Label that reacts to clicks, so colors work on every OS)."""
        button = tk.Label(
            parent,
            text=text,
            bg=bg_color,
            fg=TEXT_LIGHT,
            font=("Helvetica", 10, "bold"),
            padx=12,
            pady=5,
            cursor="hand2",
        )
        button.bind("<Button-1>", lambda _event: command())
        return button

    def build_ui(self):
        """Build the whole window, top to bottom."""
        self.build_header()
        self.build_connection_bar()

        # Everything below the connection bar lives in one centered column.
        # In a big window the column grows (up to MAX_COLUMN_WIDTH) and stays centered.
        self.column = tk.Frame(self.root, bg=BG_MAIN)
        self.column.pack(fill="y", expand=True)

        self.build_game_area()
        self.build_keyboard()
        self.build_bottom_bar()
        self.build_welcome_screen()  # Built last so it sits on top of the game area

    def build_header(self):
        """Title on the left, personal scoreboard on the right."""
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

    def build_connection_bar(self):
        """Host, Port, the Disconnect button (shown only when connected), and the status text."""
        bar = tk.Frame(self.root, bg=BG_CARD, padx=14, pady=8, highlightbackground=BORDER, highlightthickness=1)
        bar.pack(fill="x", padx=14, pady=(10, 6))

        tk.Label(bar, text="Host:", bg=BG_CARD, fg=TEXT_MUTED, font=("Helvetica", 10, "bold")).pack(side="left")
        self.host_entry = tk.Entry(bar, width=13, font=("Courier", 10, "bold"), bg=BG_MAIN, fg=TEXT_LIGHT, insertbackground=TEXT_LIGHT, relief="flat")
        self.host_entry.insert(0, DEFAULT_HOST)
        self.host_entry.pack(side="left", padx=(6, 12), ipady=3)

        tk.Label(bar, text="Port:", bg=BG_CARD, fg=TEXT_MUTED, font=("Helvetica", 10, "bold")).pack(side="left")
        self.port_entry = tk.Entry(bar, width=6, font=("Courier", 10, "bold"), bg=BG_MAIN, fg=TEXT_LIGHT, insertbackground=TEXT_LIGHT, relief="flat")
        self.port_entry.insert(0, str(DEFAULT_PORT))
        self.port_entry.pack(side="left", padx=(6, 12), ipady=3)

        # Only appears after connecting (the green CONNECT & PLAY button does the connecting)
        self.connect_btn = self.make_button(bar, "Disconnect", self.toggle_connection, "#dc2626")

        self.conn_status = tk.Label(bar, text="", bg=BG_CARD, font=("Helvetica", 10, "bold"))
        self.conn_status.pack(side="right")

    def build_game_area(self):
        """Middle area: the game card (drawing + word + messages) and the players list."""
        self.game_area = tk.Frame(self.column, bg=BG_MAIN, padx=14, pady=8)
        self.game_area.pack(fill="both", expand=True)

        # Middle: category, hearts, hangman drawing, word, and messages
        self.build_word_card()

        # Right: who is online
        self.build_players_panel()

    def build_word_card(self):
        """The main card: category + hearts on top, then the hangman drawing and the word.
        In a narrow window the word sits BELOW the drawing; in a wide window it sits BESIDE it."""
        card = tk.Frame(self.game_area, bg=BG_CARD, padx=16, pady=14, highlightbackground=BORDER, highlightthickness=1)
        card.pack(side="left", fill="both", expand=True)

        # Category badge (left) and hearts (right)
        top_row = tk.Frame(card, bg=BG_CARD)
        top_row.pack(fill="x", pady=(0, 10))

        self.category_label = tk.Label(top_row, text="CATEGORY: --", bg="#0c4a6e", fg=BLUE, font=("Helvetica", 9, "bold"), padx=8, pady=3)
        self.category_label.pack(side="left")

        self.hearts_label = tk.Label(top_row, text="♥ ♥ ♥ ♥ ♥ ♥", bg=BG_CARD, fg=RED, font=("Helvetica", 13, "bold"))
        self.hearts_label.pack(side="right")

        # This frame holds the drawing and the word panel. set_wide_layout() arranges them.
        content = tk.Frame(card, bg=BG_CARD)
        content.pack(fill="both", expand=True)

        # --- The hangman drawing (the canvas always fills the space its holder is given) ---
        self.scene_holder = tk.Frame(content, bg=BG_CARD, width=SCENE_SIZE + 16, height=SCENE_SIZE + 16)
        self.scene_holder.pack_propagate(False)  # The holder's size comes from the layout, not from the canvas
        self.scene_holder.bind("<Configure>", self.on_scene_holder_resize)

        self.canvas = tk.Canvas(self.scene_holder, width=SCENE_SIZE, height=SCENE_SIZE, bg="#0b1220", highlightbackground=BORDER, highlightthickness=2)
        self.canvas.place(relx=0.5, rely=0.5, anchor="center")
        self.draw_scene(wrong_guesses=0, status="idle")

        # --- The word panel: word tiles, attempts, guessed letters, message ---
        self.word_panel = tk.Frame(content, bg=BG_CARD)
        inner = tk.Frame(self.word_panel, bg=BG_CARD)
        inner.pack(expand=True, fill="x")  # expand=True keeps it vertically centered

        # One box per letter of the secret word
        self.tiles_frame = tk.Frame(inner, bg=BG_CARD, pady=10)
        self.tiles_frame.pack()  # No fill, so the tiles stay centered
        self.render_word_tiles("_ _ _ _ _", "idle")

        # Attempts on the left, guessed letters on the right
        info_row = tk.Frame(inner, bg=BG_CARD)
        info_row.pack(fill="x", pady=(0, 8))

        self.attempts_label = tk.Label(info_row, text="Attempts Remaining: - / 6", bg=BG_CARD, fg=TEXT_LIGHT, font=("Helvetica", 10, "bold"))
        self.attempts_label.pack(side="left")

        self.guessed_label = tk.Label(info_row, text="Guessed Letters: None", bg=BG_CARD, fg=TEXT_MUTED, font=("Helvetica", 9), wraplength=300, justify="right")
        self.guessed_label.pack(side="right")

        # The banner that tells the player what just happened
        self.message_label = tk.Label(
            inner,
            text="",
            bg=BG_MAIN,
            fg=TEXT_LIGHT,
            font=("Helvetica", 10, "bold"),
            wraplength=420,
            justify="center",
            padx=10,
            pady=8,
        )
        self.message_label.pack(fill="x")

        self.set_wide_layout(False)  # Start in the compact (stacked) layout

    # ==================================================================
    # A2. Responsive Layout (reacts when the window is resized)
    # ==================================================================
    def finish_layout_setup(self):
        """Remember the starting size, then let the layout grow when the window grows."""
        self.root.update_idletasks()
        self.base_w = self.root.winfo_reqwidth()
        self.base_h = self.root.winfo_reqheight()
        self.base_col_w = self.column.winfo_reqwidth()

        # Fix the window size to what we measured, so the contents can never push it bigger
        self.root.geometry(f"{self.base_w}x{self.base_h}")
        self.root.minsize(self.base_w, self.base_h)
        self.column.pack_propagate(False)
        self.column.config(width=self.base_col_w)

        self.root.bind("<Configure>", self.on_window_resize)

    def on_window_resize(self, event):
        """The window changed size. Wait a moment (so we don't redraw 100 times while dragging)."""
        if event.widget is not self.root:
            return
        if self.layout_job is not None:
            self.root.after_cancel(self.layout_job)
        self.layout_job = self.root.after(50, self.apply_layout)

    def apply_layout(self):
        """Resize the column, pick the stacked or side-by-side layout, and scale the sizes."""
        self.layout_job = None
        column_width = max(self.base_col_w, min(self.root.winfo_width(), MAX_COLUMN_WIDTH))
        self.column.config(width=column_width)

        self.set_wide_layout(column_width >= WIDE_LAYOUT_WIDTH)

        scale = max(1.0, min(column_width / self.base_col_w, 1.45))
        if abs(scale - self.ui_scale) > 0.02:
            self.ui_scale = scale
            self.apply_scale()

    def set_wide_layout(self, wide):
        """Narrow window: drawing above the word. Wide window: drawing on the left, word on the right."""
        if wide == self.wide_layout:
            return
        self.wide_layout = wide

        self.scene_holder.pack_forget()
        self.word_panel.pack_forget()
        if wide:
            self.scene_holder.pack(side="left", fill="both", expand=True)
            self.word_panel.pack(side="left", fill="y", padx=(14, 0))
        else:
            self.scene_holder.pack(side="top", fill="both", expand=True)
            self.word_panel.pack(side="top", fill="x")

    def apply_scale(self):
        """Make the tiles, keyboard, hearts and players panel bigger or smaller."""
        scale = self.ui_scale
        self.players_panel.config(width=int(215 * scale))
        self.hearts_label.config(font=("Helvetica", int(13 * scale), "bold"))
        self.message_label.config(wraplength=int(420 * scale))
        self.guessed_label.config(wraplength=int(300 * scale))
        for key in self.key_labels.values():
            key.config(font=("Helvetica", int(11 * scale), "bold"), pady=int(5 * scale))
        self.render_word_tiles(*self.last_tiles)

    def on_scene_holder_resize(self, event):
        """The space for the drawing changed: make the drawing as big as it can be (it is a square)."""
        size = min(event.width, event.height) - 16
        size = max(100, min(size, 640))
        if abs(size - self.scene_size) < 4:
            return
        self.scene_size = size
        self.canvas.config(width=size, height=size)
        self.draw_scene(*self.last_scene)

    def build_players_panel(self):
        """The panel listing every connected player."""
        panel = tk.Frame(self.game_area, bg=BG_CARD, padx=10, pady=10, width=215, highlightbackground=BORDER, highlightthickness=1)
        self.players_panel = panel
        panel.pack(side="left", fill="y", padx=(14, 0))
        panel.pack_propagate(False)  # Keep the width fixed

        self.players_title = tk.Label(panel, text="PLAYERS ONLINE: 0", bg=BG_CARD, fg=GOLD, font=("Helvetica", 10, "bold"))
        self.players_title.pack(anchor="w", pady=(0, 6))

        # Latest event ("Ben joined the game.") sits at the bottom of the panel
        self.event_label = tk.Label(panel, text="", bg=BG_CARD, fg=TEXT_MUTED, font=("Helvetica", 9, "italic"), wraplength=190, justify="left")
        self.event_label.pack(side="bottom", anchor="w", pady=(6, 0))

        # The player rows are added into this frame by render_players()
        self.players_frame = tk.Frame(panel, bg=BG_CARD)
        self.players_frame.pack(fill="x")

    def build_keyboard(self):
        """The on-screen QWERTY keyboard."""
        keyboard = tk.Frame(self.column, bg=BG_CARD, padx=14, pady=10, highlightbackground=BORDER, highlightthickness=1)
        keyboard.pack(fill="x", padx=14, pady=(4, 8))

        for row_letters in ["QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM"]:
            row = tk.Frame(keyboard, bg=BG_CARD)
            row.pack(pady=3)
            for letter in row_letters:
                key = tk.Label(row, text=letter, width=3, font=("Helvetica", 11, "bold"), bg="#1e293b", fg="#475569", pady=5)
                key.pack(side="left", padx=3)
                key.bind("<Button-1>", lambda _event, ch=letter: self.on_key_tile_click(ch))
                self.key_labels[letter] = key

    def build_bottom_bar(self):
        """Next Round (left) and Quit (right)."""
        bar = tk.Frame(self.column, bg=BG_MAIN)
        bar.pack(fill="x", padx=14, pady=(2, 12))

        self.make_button(bar, "↻  Next Round (New Word)", self.request_new_game, "#16a34a").pack(side="left")
        self.make_button(bar, "Quit", self.on_close, "#475569").pack(side="right")

    # ==================================================================
    # B. Welcome Screen and Pulsing Buttons
    # ==================================================================
    def build_welcome_screen(self):
        """A card that covers the game area until the player connects."""
        # This frame is placed ON TOP of the game area (place = stack over other widgets)
        self.welcome = tk.Frame(self.game_area, bg=BG_MAIN)

        card = tk.Frame(self.welcome, bg=BG_CARD, padx=30, pady=16, highlightbackground=RED, highlightthickness=2)
        card.place(relx=0.5, rely=0.5, anchor="center")

        tk.Label(card, text="YOU ARE NOT CONNECTED YET", bg=BG_CARD, fg=RED, font=("Helvetica", 14, "bold")).pack()
        tk.Label(card, text="Race other players to guess the word first!", bg=BG_CARD, fg=TEXT_LIGHT, font=("Helvetica", 10)).pack(pady=(2, 10))

        steps = ["1.  Make sure the server is running (python server.py)",
                 "2.  Type your nickname, then click the green button"]
        for step in steps:
            tk.Label(card, text=step, bg=BG_CARD, fg=TEXT_MUTED, font=("Helvetica", 10), anchor="w").pack(fill="x")

        # The player types their name right here (no pop-up window)
        tk.Label(card, text="YOUR NICKNAME", bg=BG_CARD, fg=BLUE, font=("Helvetica", 9, "bold")).pack(pady=(12, 3))
        self.name_entry = tk.Entry(
            card, width=22, font=("Courier", 13, "bold"), justify="center", bg=BG_MAIN, fg=TEXT_LIGHT,
            insertbackground=TEXT_LIGHT, relief="flat", highlightbackground=BORDER, highlightcolor=BLUE, highlightthickness=1,
        )
        self.name_entry.pack(ipady=5)
        self.name_entry.bind("<Return>", lambda _event: self.connect())  # Enter = Connect & Play

        self.play_btn = self.make_button(card, "▶   CONNECT & PLAY", self.connect, GREEN)
        self.play_btn.config(font=("Helvetica", 13, "bold"), padx=26, pady=9)
        self.play_btn.pack(pady=(12, 4))

        # Messages for the player: "name already taken", "type a name", and so on
        self.welcome_notice = tk.Label(card, text="", bg=BG_CARD, fg=GOLD, font=("Helvetica", 10, "bold"), wraplength=380)
        self.welcome_notice.pack()

    def show_welcome_screen(self, notice=""):
        """Cover the game, make the status red, and start pulsing the green Play button."""
        self.welcome_notice.config(text=notice, fg=GOLD)
        self.name_entry.delete(0, tk.END)
        self.name_entry.insert(0, self.player_name)  # Remember the last nickname
        self.name_entry.focus_set()
        self.welcome.place(x=0, y=0, relwidth=1, relheight=1)
        self.welcome.lift()

        self.conn_status.config(text="● NOT CONNECTED - click the green button to play", fg=RED)
        self.connect_btn.pack_forget()  # Nothing to disconnect from
        self.start_pulse()

    def hide_welcome_screen(self):
        """Show the game and stop the pulsing."""
        self.welcome.place_forget()
        self.stop_pulse()

    def start_pulse(self):
        self.stop_pulse()
        self.pulse()

    def stop_pulse(self):
        if self.pulse_job is not None:
            self.root.after_cancel(self.pulse_job)
            self.pulse_job = None

    def pulse(self):
        """Flip the green Play button between two shades every 0.6 seconds to grab attention."""
        if self.connected:
            return
        self.pulse_on = not self.pulse_on
        self.play_btn.config(bg=GREEN_LIGHT if self.pulse_on else GREEN)
        self.pulse_job = self.root.after(600, self.pulse)

    # ==================================================================
    # C. Connecting to the Server
    # ==================================================================
    def toggle_connection(self):
        """The top Disconnect button."""
        if self.connected:
            self.disconnect(notify_server=True)
        else:
            self.connect()

    def connect(self):
        """Read the nickname, open the TCP connection, and tell the server who we are."""
        if self.connected:
            return

        host = self.host_entry.get().strip()
        try:
            port = int(self.port_entry.get().strip())
        except ValueError:
            messagebox.showwarning("Invalid Port", "Please enter a valid port number (e.g. 5050).")
            return

        # Read the nickname from the welcome card
        name = " ".join(self.name_entry.get().split())  # Remove extra spaces
        if not 1 <= len(name) <= MAX_NAME_LENGTH:
            self.welcome_notice.config(text=f"Please type a nickname (1-{MAX_NAME_LENGTH} characters).", fg=RED)
            self.name_entry.focus_set()
            return

        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.connect((host, port))
        except OSError as err:
            messagebox.showerror(
                "Connection Failed",
                f"Could not connect to {host}:{port}\n\n{err}\n\nIs the server running? Start it with:  python server.py",
            )
            return

        self.sock = sock
        self.reader = sock.makefile("r", encoding="utf-8")
        self.connected = True
        self.player_name = name

        # Update the screen: hide the welcome card and show we are online
        self.hide_welcome_screen()
        self.connect_btn.pack(side="left")  # Show the Disconnect button
        self.conn_status.config(text=f"● Connected as {name}", fg=GREEN)
        self.host_entry.config(state="disabled")
        self.port_entry.config(state="disabled")
        self.message_label.config(text="Joining the game...", bg=BG_MAIN, fg=BLUE)

        # A background thread waits for server messages so the window never freezes
        threading.Thread(target=self.listen_to_server, args=(sock, self.reader), daemon=True).start()

        # The first thing we must send is our name
        self.send_json({"action": "join", "name": name})

    def listen_to_server(self, sock, reader):
        """(Background thread) Read one JSON line at a time and put it in the inbox."""
        try:
            while True:
                line = reader.readline()
                if not line:
                    break  # The server closed the connection
                self.inbox.put(("message", json.loads(line.strip()), sock))
        except (OSError, ValueError):
            pass
        finally:
            self.inbox.put(("disconnect", None, sock))

    def check_inbox(self):
        """Every 50 ms, handle any messages the background thread collected."""
        while not self.inbox.empty():
            kind, data, from_sock = self.inbox.get_nowait()

            # Ignore leftovers from an old connection we already closed
            if from_sock is not self.sock:
                continue

            if kind == "message":
                self.handle_server_message(data)
            elif kind == "disconnect":
                self.disconnect(reason="Lost connection to the server.")

        self.root.after(50, self.check_inbox)

    def send_json(self, data):
        """Send a dictionary to the server as one JSON line."""
        if not self.connected:
            return
        try:
            self.sock.sendall((json.dumps(data) + "\n").encode("utf-8"))
        except OSError:
            self.disconnect(reason="Lost connection to the server.")

    def disconnect(self, notify_server=False, reason=""):
        """Close the connection and go back to the welcome screen."""
        if notify_server and self.connected:
            self.send_json({"action": "disconnect"})

        self.connected = False
        self.status = "idle"
        self.round_over = True
        self.guessed_letters = []

        if self.sock:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)  # Wakes up the background thread
            except OSError:
                pass
            self.sock.close()
        if self.reader:
            try:
                self.reader.close()
            except OSError:
                pass
        self.sock = None
        self.reader = None

        # Reset the screen
        self.host_entry.config(state="normal")
        self.port_entry.config(state="normal")
        self.stop_confetti()
        self.render_players([])
        self.event_label.config(text="")
        self.update_keyboard_colors("")
        self.show_welcome_screen(reason)

    # ==================================================================
    # D. Player Actions
    # ==================================================================
    def on_key_press(self, event):
        """Handle physical keyboard presses."""
        if not self.connected:
            return

        if self.status != "playing":
            return
        # Don't treat typing in a text box as a guess
        if self.root.focus_get() in (self.host_entry, self.port_entry):
            return

        letter = event.char.upper()
        if len(letter) == 1 and letter.isalpha():
            self.send_guess(letter)

    def on_key_tile_click(self, letter):
        """Clicked a letter on the on-screen keyboard."""
        if self.connected and self.status == "playing" and letter not in self.guessed_letters:
            self.send_guess(letter)

    def send_guess(self, letter):
        self.send_json({"action": "guess", "letter": letter})

    def request_new_game(self):
        """Ask the server for the next round (only allowed when the round is over)."""
        if not self.connected:
            return
        if not self.round_over:
            self.message_label.config(text="The round is still in progress. Wait for it to finish!", bg=BG_MAIN, fg=GOLD)
            return
        self.stop_confetti()
        self.send_json({"action": "new_game"})

    # ==================================================================
    # E. Reading Messages from the Server
    # ==================================================================
    def handle_server_message(self, msg):
        """Decide what to do with one message from the server."""
        kind = msg.get("type")

        if kind == "bye":
            self.disconnect()  # We asked to leave, so there is nothing to explain
        elif kind == "join_error":
            # For example: the name is already taken
            self.disconnect(reason=msg.get("message", "The server refused the connection."))
        elif kind == "state":
            self.update_from_state(msg)

    def update_from_state(self, msg):
        """Redraw everything using the game state the server sent."""
        # --- Read the values from the message ---
        masked_word = msg.get("masked_word", "")
        category = msg.get("category", "General")
        attempts_left = msg.get("attempts_remaining", 0)
        max_attempts = msg.get("max_attempts", 6)
        feedback = msg.get("message", "")

        self.guessed_letters = msg.get("guessed_letters", [])
        self.status = msg.get("status", "playing")
        self.round_over = msg.get("round_over", False)

        # --- Players panel ---
        self.render_players(msg.get("players", []))
        self.event_label.config(text=msg.get("event", ""))

        # --- Word card ---
        self.category_label.config(text=f"CATEGORY: {category.upper()}")
        hearts = ("♥ " * attempts_left) + ("♡ " * (max_attempts - attempts_left))
        self.hearts_label.config(text=hearts.strip(), fg=RED if attempts_left > 2 else GOLD)
        self.render_word_tiles(masked_word, self.status)
        self.attempts_label.config(text=f"Attempts Remaining: {attempts_left} / {max_attempts}")
        guessed_text = ", ".join(self.guessed_letters) if self.guessed_letters else "None"
        self.guessed_label.config(text=f"Guessed Letters: {guessed_text}")

        # --- Hangman drawing ---
        self.draw_scene(max_attempts - attempts_left, self.status)

        # --- Message banner and scoreboard ---
        self.update_banner_and_score(feedback)
        self.update_keyboard_colors(masked_word)

    def update_banner_and_score(self, feedback):
        """Color the message banner and count wins and losses (once per round)."""
        if self.status == "waiting":
            self.message_label.config(text=feedback, bg=BG_MAIN, fg=GOLD)

        elif self.status == "playing":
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

    # ==================================================================
    # F. Drawing (Players, Word Tiles, Keyboard, Hangman, Confetti)
    # ==================================================================
    def render_players(self, players):
        """Rebuild the players list. Each player is a small box with a name and progress."""
        for row in self.player_rows:
            row.destroy()
        self.player_rows.clear()
        self.players_title.config(text=f"PLAYERS ONLINE: {len(players)}")

        for p in players:
            status = p.get("status", "waiting")
            if status == "won":
                color, tag = GREEN, "★ Winner!"
            elif status == "lost":
                color, tag = RED, "✗ Out"
            elif status == "waiting":
                color, tag = TEXT_MUTED, "Waiting"
            else:
                color, tag = BLUE, "Guessing"

            name = p.get("name", "?") + ("  (you)" if p.get("you") else "")
            details = f"{tag} · {p.get('found', 0)}/{p.get('total', 0)} letters · {p.get('wins', 0)}W"

            row = tk.Frame(self.players_frame, bg=BG_MAIN, padx=8, pady=3, highlightbackground=color, highlightthickness=1)
            row.pack(fill="x", pady=2)
            tk.Label(row, text=name, bg=BG_MAIN, fg=color, font=("Helvetica", 10, "bold"), anchor="w").pack(fill="x")
            tk.Label(row, text=details, bg=BG_MAIN, fg=TEXT_MUTED, font=("Helvetica", 8), anchor="w").pack(fill="x")
            self.player_rows.append(row)

    def render_word_tiles(self, masked_word, status):
        """Draw one box per letter of the secret word."""
        self.last_tiles = (masked_word, status)  # Remembered so we can redraw after a resize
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
                font=("Courier", int(18 * self.ui_scale), "bold"),
                bg=bg,
                fg=fg,
                pady=int(4 * self.ui_scale),
                highlightbackground=border,
                highlightthickness=2,
            )
            tile.pack(side="left", padx=3)
            self.word_tiles.append(tile)

    def update_keyboard_colors(self, masked_word):
        """Green = correct letter, red = wrong letter, bright = can still be guessed."""
        revealed_letters = set(masked_word.replace(" ", ""))
        can_guess = self.connected and self.status == "playing"

        for letter, key in self.key_labels.items():
            if letter in self.guessed_letters and self.connected:
                if letter in revealed_letters:
                    key.config(bg="#16a34a", fg="white", cursor="arrow")
                else:
                    key.config(bg="#9f1239", fg="#fecdd3", cursor="arrow")
            elif can_guess:
                key.config(bg="#334155", fg=TEXT_LIGHT, cursor="hand2")
            else:
                key.config(bg="#1e293b", fg="#475569", cursor="arrow")

    def draw_scene(self, wrong_guesses, status="playing"):
        """Redraw the whole picture, scaled to the current canvas size."""
        self.last_scene = (wrong_guesses, status)  # Remembered so we can redraw after a resize
        self.canvas.delete("all")
        self.draw_scene_parts(wrong_guesses, status)  # Drawn on a 250 x 250 grid

        scale = self.scene_size / 250
        self.canvas.scale("all", 0, 0, scale, scale)

        # Scaling moves and resizes shapes but not line thickness, so thicken lines in bigger drawings
        thicker = max(1.0, scale / 0.8)
        if thicker > 1.0:
            for item in self.canvas.find_all():
                try:
                    width = float(self.canvas.itemcget(item, "width"))
                    self.canvas.itemconfigure(item, width=width * thicker)
                except (tk.TclError, ValueError):
                    pass

    def draw_scene_parts(self, wrong_guesses, status):
        """Draw the night sky, the gallows, and the stick figure (one body part per wrong guess)."""
        c = self.canvas
        SKIN = "#fde68a"  # Face and body share this color

        # Stars and grass
        for x, y in [(25, 22), (70, 18), (195, 28), (225, 55), (40, 75), (210, 110)]:
            c.create_oval(x, y, x + 2, y + 2, fill="#475569", outline="")
        c.create_rectangle(0, 215, 250, 250, fill=GREEN_DARK, outline="")
        c.create_line(0, 215, 250, 215, fill=GREEN, width=2)

        # Wooden gallows (every wooden part uses the same two colors)
        wood, wood_edge = "#b45309", "#78350f"
        c.create_rectangle(32, 208, 130, 218, fill=wood, outline=wood_edge)   # Base
        c.create_rectangle(58, 30, 68, 210, fill=wood, outline=wood_edge)     # Post
        c.create_rectangle(58, 30, 165, 38, fill=wood, outline=wood_edge)     # Top beam
        c.create_line(68, 62, 96, 38, fill=wood, width=5)                     # Brace
        c.create_line(155, 38, 155, 62, fill="#d97706", width=3)              # Rope

        # A happy, cheering character when the player wins
        if status == "won":
            cx, cy = 155, 135
            c.create_oval(cx - 18, cy - 36, cx + 18, cy, fill="#fde68a", outline="#f59e0b", width=2)
            c.create_oval(cx - 7, cy - 24, cx - 3, cy - 20, fill=BG_MAIN)
            c.create_oval(cx + 3, cy - 24, cx + 7, cy - 20, fill=BG_MAIN)
            c.create_arc(cx - 9, cy - 20, cx + 9, cy - 8, start=200, extent=140, style="arc", width=2, outline=BG_MAIN)
            c.create_line(cx, cy, cx, cy + 44, fill=SKIN, width=4)                 # Body
            c.create_line(cx, cy + 12, cx - 26, cy - 12, fill=SKIN, width=4)       # Left arm up
            c.create_line(cx, cy + 12, cx + 26, cy - 12, fill=SKIN, width=4)       # Right arm up
            c.create_line(cx, cy + 44, cx - 18, cy + 75, fill=SKIN, width=4)       # Left leg
            c.create_line(cx, cy + 44, cx + 18, cy + 75, fill=SKIN, width=4)       # Right leg
            return

        # Stick figure, one part per wrong guess
        cx = 155
        if wrong_guesses >= 1:  # Head
            c.create_oval(cx - 18, 62, cx + 18, 98, fill="#fde68a", outline="#f59e0b", width=2)
            if status == "lost":  # X eyes and a sad mouth
                for x1, x2 in [(cx - 9, cx - 3), (cx + 3, cx + 9)]:
                    c.create_line(x1, 73, x2, 79, width=2, fill="#dc2626")
                    c.create_line(x2, 73, x1, 79, width=2, fill="#dc2626")
                c.create_arc(cx - 8, 84, cx + 8, 94, start=20, extent=140, style="arc", width=2, outline="#dc2626")
            else:  # Normal eyes and a flat mouth
                c.create_oval(cx - 7, 74, cx - 3, 78, fill=BG_MAIN)
                c.create_oval(cx + 3, 74, cx + 7, 78, fill=BG_MAIN)
                c.create_line(cx - 6, 86, cx + 6, 86, width=2, fill=BG_MAIN)
        if wrong_guesses >= 2:
            c.create_line(cx, 98, cx, 152, width=4, fill=SKIN)        # Body
        if wrong_guesses >= 3:
            c.create_line(cx, 110, cx - 26, 134, width=4, fill=SKIN)  # Left arm
        if wrong_guesses >= 4:
            c.create_line(cx, 110, cx + 26, 134, width=4, fill=SKIN)  # Right arm
        if wrong_guesses >= 5:
            c.create_line(cx, 152, cx - 20, 188, width=4, fill=SKIN)  # Left leg
        if wrong_guesses >= 6:
            c.create_line(cx, 152, cx + 20, 188, width=4, fill=SKIN)  # Right leg

    def start_confetti(self):
        """Drop colorful squares from the top of the drawing (win celebration)."""
        self.stop_confetti()
        colors = [GREEN, BLUE, GOLD, RED, "#a855f7"]
        for _ in range(25):
            x = random.randint(10, self.scene_size - 10)
            y = random.randint(-30, 50)
            piece = self.canvas.create_rectangle(x, y, x + 6, y + 6, fill=random.choice(colors), outline="")
            self.confetti.append((piece, random.uniform(3, 5)))
        self.animate_confetti()

    def animate_confetti(self):
        """Move every confetti piece down a little, then call itself again in 40 ms."""
        still_falling = []
        for piece, speed in self.confetti:
            self.canvas.move(piece, 0, speed)
            coords = self.canvas.coords(piece)
            if coords and coords[1] < self.scene_size + 5:
                still_falling.append((piece, speed))
            else:
                self.canvas.delete(piece)
        self.confetti = still_falling
        if self.confetti:
            self.confetti_job = self.root.after(40, self.animate_confetti)

    def stop_confetti(self):
        """Remove all confetti and stop the animation."""
        if self.confetti_job is not None:
            self.root.after_cancel(self.confetti_job)
            self.confetti_job = None
        for piece, _speed in self.confetti:
            self.canvas.delete(piece)
        self.confetti.clear()

    def on_close(self):
        """Politely tell the server we are leaving, then close the window."""
        self.disconnect(notify_server=True)
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = HangmanClient(root)
    root.mainloop()