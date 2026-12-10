"""The screen: builds the widgets and redraws them."""

import tkinter as tk

from common import PORT
from drawing import (BG_CARD, BG_MAIN, BLUE, BORDER, GOLD, GREEN, GREEN_DARK, GREEN_LIGHT, RED,
                     RED_DARK, SCENE_SIZE, TEXT_LIGHT, TEXT_MUTED, HangmanCanvas)

MAX_COLUMN_WIDTH = 1250   # The game never stretches wider than this
WIDE_LAYOUT_WIDTH = 1000  # From this width, the word sits beside the drawing


def label(parent, text="", size=10, fg=TEXT_LIGHT, bg=BG_CARD, style="bold", **options):
    return tk.Label(parent, text=text, fg=fg, bg=bg, font=("Helvetica", size, style), **options)


def button(parent, text, command, color):
    """A clickable Label, so colors work on every OS."""
    widget = label(parent, text, bg=color, padx=12, pady=5, cursor="hand2")
    widget.bind("<Button-1>", lambda _event: command())
    return widget


def panel(parent, border=BORDER, **options):
    """A frame with a thin border."""
    return tk.Frame(parent, bg=BG_CARD, highlightbackground=border, highlightthickness=1, **options)


class Window:
    def __init__(self, root, app):
        self.root = root
        root.title("Hangman Arcade - LE6")
        root.configure(bg=BG_MAIN)
        self.scale, self.wide = 1.0, None
        self.layout_job = self.pulse_job = None
        self.pulse_on = False
        self.tiles, self.player_rows, self.keys = [], [], {}

        self.build_header()
        self.build_connection_bar(app)

        # Everything below the connection bar is one centered column
        self.column = tk.Frame(root, bg=BG_MAIN)
        self.column.pack(fill="y", expand=True)
        game_area = tk.Frame(self.column, bg=BG_MAIN, padx=14, pady=8)
        game_area.pack(fill="both", expand=True)

        self.build_word_card(game_area)
        self.build_players_panel(game_area)
        self.build_keyboard(app)

        bottom = tk.Frame(self.column, bg=BG_MAIN)
        bottom.pack(fill="x", padx=14, pady=(2, 12))
        button(bottom, "↻  Next Round (New Word)", app.next_round, "#16a34a").pack(side="left")
        button(bottom, "Quit", app.on_close, "#475569").pack(side="right")

        self.build_welcome(game_area, app)  # Built last so it covers the game area
        self.show_welcome("")
        self.lock_starting_size()

    # ---------- building ----------
    def build_header(self):
        header = tk.Frame(self.root, bg="#162032", padx=16, pady=10)
        header.pack(fill="x")
        label(header, "HANGMAN ARCADE", 15, BLUE, "#162032").pack(side="left")
        self.score_label = label(header, fg=GOLD, padx=10, pady=4)
        self.score_label.pack(side="right")
        self.show_score(0, 0, 0)

    def build_connection_bar(self, app):
        bar = panel(self.root, padx=14, pady=8)
        bar.pack(fill="x", padx=14, pady=(10, 6))

        def field(title, value, width):
            label(bar, title, fg=TEXT_MUTED).pack(side="left")
            entry = tk.Entry(bar, width=width, font=("Courier", 10, "bold"), bg=BG_MAIN, fg=TEXT_LIGHT,
                             insertbackground=TEXT_LIGHT, relief="flat")
            entry.insert(0, value)
            entry.pack(side="left", padx=(6, 12), ipady=3)
            return entry

        self.host_entry = field("Host:", "127.0.0.1", 13)
        self.port_entry = field("Port:", PORT, 6)
        self.disconnect_button = button(bar, "Disconnect", app.leave, "#dc2626")
        self.connection_label = label(bar)
        self.connection_label.pack(side="right")

    def build_word_card(self, parent):
        card = panel(parent, padx=16, pady=14)
        card.pack(side="left", fill="both", expand=True)

        top = tk.Frame(card, bg=BG_CARD)
        top.pack(fill="x", pady=(0, 10))
        self.category_label = label(top, "CATEGORY: --", 9, BLUE, "#0c4a6e", padx=8, pady=3)
        self.category_label.pack(side="left")
        self.hearts_label = label(top, "♥ ♥ ♥ ♥ ♥ ♥", 13, RED)
        self.hearts_label.pack(side="right")

        content = tk.Frame(card, bg=BG_CARD)
        content.pack(fill="both", expand=True)

        # The drawing
        self.scene_holder = tk.Frame(content, bg=BG_CARD, width=SCENE_SIZE + 16, height=SCENE_SIZE + 16)
        self.scene_holder.pack_propagate(False)
        self.scene_holder.bind("<Configure>", self.resize_scene)
        self.scene = HangmanCanvas(self.scene_holder)
        self.scene.place(relx=0.5, rely=0.5, anchor="center")

        # The word, attempts, guessed letters, and message
        self.word_panel = tk.Frame(content, bg=BG_CARD)
        inner = tk.Frame(self.word_panel, bg=BG_CARD)
        inner.pack(expand=True, fill="x")
        self.tiles_frame = tk.Frame(inner, bg=BG_CARD, pady=10)
        self.tiles_frame.pack()
        self.show_tiles("_ _ _ _ _", "idle")

        info = tk.Frame(inner, bg=BG_CARD)
        info.pack(fill="x", pady=(0, 8))
        self.attempts_label = label(info, "Attempts Remaining: - / 6")
        self.attempts_label.pack(side="left")
        self.guessed_label = label(info, "Guessed Letters: None", 9, TEXT_MUTED, style="normal",
                                   wraplength=300, justify="right")
        self.guessed_label.pack(side="right")
        self.message_label = label(inner, bg=BG_MAIN, wraplength=420, padx=10, pady=8)
        self.message_label.pack(fill="x")

        self.set_wide(False)

    def build_players_panel(self, parent):
        self.players_panel = panel(parent, padx=10, pady=10, width=215)
        self.players_panel.pack(side="left", fill="y", padx=(14, 0))
        self.players_panel.pack_propagate(False)

        self.players_title = label(self.players_panel, "PLAYERS ONLINE: 0", fg=GOLD)
        self.players_title.pack(anchor="w", pady=(0, 6))
        self.event_label = label(self.players_panel, size=9, fg=TEXT_MUTED, style="italic",
                                 wraplength=190, justify="left")
        self.event_label.pack(side="bottom", anchor="w", pady=(6, 0))
        self.players_frame = tk.Frame(self.players_panel, bg=BG_CARD)
        self.players_frame.pack(fill="x")

    def build_keyboard(self, app):
        keyboard = panel(self.column, padx=14, pady=10)
        keyboard.pack(fill="x", padx=14, pady=(4, 8))
        for letters in ("QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM"):
            row = tk.Frame(keyboard, bg=BG_CARD)
            row.pack(pady=3)
            for letter in letters:
                key = label(row, letter, 11, "#475569", width=3, pady=5)
                key.pack(side="left", padx=3)
                key.bind("<Button-1>", lambda _event, ch=letter: app.click_letter(ch))
                self.keys[letter] = key

    def build_welcome(self, parent, app):
        self.welcome = tk.Frame(parent, bg=BG_MAIN)
        card = tk.Frame(self.welcome, bg=BG_CARD, padx=30, pady=16, highlightbackground=RED, highlightthickness=2)
        card.place(relx=0.5, rely=0.5, anchor="center")

        label(card, "YOU ARE NOT CONNECTED YET", 14, RED).pack()
        label(card, "Race other players to guess the word first!", style="normal").pack(pady=(2, 10))
        for step in ("1.  Make sure the server is running (python server.py)",
                     "2.  Type your nickname, then click the green button"):
            label(card, step, fg=TEXT_MUTED, style="normal", anchor="w").pack(fill="x")

        label(card, "YOUR NICKNAME", 9, BLUE).pack(pady=(12, 3))
        self.name_entry = tk.Entry(card, width=22, font=("Courier", 13, "bold"), justify="center", bg=BG_MAIN,
                                   fg=TEXT_LIGHT, insertbackground=TEXT_LIGHT, relief="flat",
                                   highlightbackground=BORDER, highlightcolor=BLUE, highlightthickness=1)
        self.name_entry.pack(ipady=5)
        self.name_entry.bind("<Return>", lambda _event: app.connect())

        self.play_button = button(card, "▶   CONNECT & PLAY", app.connect, GREEN)
        self.play_button.config(font=("Helvetica", 13, "bold"), padx=26, pady=9)
        self.play_button.pack(pady=(12, 4))
        self.notice_label = label(card, fg=GOLD, wraplength=380)
        self.notice_label.pack()

    # ---------- connected / disconnected ----------
    def show_welcome(self, name, notice=""):
        self.notice_label.config(text=notice, fg=GOLD)
        self.name_entry.delete(0, tk.END)
        self.name_entry.insert(0, name)
        self.name_entry.focus_set()
        self.welcome.place(x=0, y=0, relwidth=1, relheight=1)
        self.welcome.lift()
        self.disconnect_button.pack_forget()
        self.connection_label.config(text="● NOT CONNECTED - click the green button to play", fg=RED)
        self.host_entry.config(state="normal")
        self.port_entry.config(state="normal")
        self.stop_pulse()
        self.pulse()

    def show_connected(self, name):
        self.stop_pulse()
        self.welcome.place_forget()
        self.disconnect_button.pack(side="left")
        self.connection_label.config(text=f"● Connected as {name}", fg=GREEN)
        self.host_entry.config(state="disabled")
        self.port_entry.config(state="disabled")
        self.message_label.config(text="Joining the game...", bg=BG_MAIN, fg=BLUE)

    def show_disconnected(self, name, reason):
        self.scene.stop_confetti()
        self.show_players([], "")
        self.show_keys([], "", False)
        self.show_welcome(name, reason)

    def name_error(self, text):
        self.notice_label.config(text=text, fg=RED)
        self.name_entry.focus_set()

    def pulse(self):
        """Blink the Play button."""
        self.pulse_on = not self.pulse_on
        self.play_button.config(bg=GREEN_LIGHT if self.pulse_on else GREEN)
        self.pulse_job = self.root.after(600, self.pulse)

    def stop_pulse(self):
        if self.pulse_job:
            self.root.after_cancel(self.pulse_job)
            self.pulse_job = None

    # ---------- game state ----------
    def show_score(self, wins, losses, streak):
        self.score_label.config(text=f"Wins: {wins}  |  Losses: {losses}  |  Streak: {streak}")

    def warn_round_running(self):
        self.message_label.config(text="The round is still in progress. Wait for it to finish!", bg=BG_MAIN, fg=GOLD)

    def show_state(self, state):
        status, left, total = state["status"], state["attempts_remaining"], state["max_attempts"]
        guessed, word = state["guessed_letters"], state["masked_word"]

        self.show_players(state["players"], state["event"])
        self.category_label.config(text=f"CATEGORY: {state['category'].upper()}")
        self.hearts_label.config(text=("♥ " * left + "♡ " * (total - left)).strip(), fg=RED if left > 2 else GOLD)
        self.show_tiles(word, status)
        self.attempts_label.config(text=f"Attempts Remaining: {left} / {total}")
        self.guessed_label.config(text=f"Guessed Letters: {', '.join(guessed) or 'None'}")
        self.scene.draw(total - left, status)

        background, color = {"waiting": (BG_MAIN, GOLD), "playing": (BG_MAIN, BLUE),
                             "won": (GREEN_DARK, "#bbf7d0"), "lost": (RED_DARK, "#fecdd3")}[status]
        self.message_label.config(text=state["message"], bg=background, fg=color)
        self.show_keys(guessed, word, status == "playing")

    def show_players(self, players, event):
        for row in self.player_rows:
            row.destroy()
        self.player_rows = []
        self.players_title.config(text=f"PLAYERS ONLINE: {len(players)}")
        self.event_label.config(text=event)

        styles = {"playing": (BLUE, "Guessing"), "won": (GREEN, "★ Winner!"),
                  "lost": (RED, "✗ Out"), "waiting": (TEXT_MUTED, "Waiting")}
        for p in players:
            color, tag = styles[p["status"]]
            row = tk.Frame(self.players_frame, bg=BG_MAIN, padx=8, pady=3,
                           highlightbackground=color, highlightthickness=1)
            row.pack(fill="x", pady=2)
            name = p["name"] + ("  (you)" if p["you"] else "")
            label(row, name, fg=color, bg=BG_MAIN, anchor="w").pack(fill="x")
            details = f"{tag} · {p['found']}/{p['total']} letters · {p['wins']}W"
            label(row, details, 8, TEXT_MUTED, BG_MAIN, "normal", anchor="w").pack(fill="x")
            self.player_rows.append(row)

    def show_tiles(self, word, status):
        """One box per letter."""
        self.last_tiles = (word, status)
        for tile in self.tiles:
            tile.destroy()
        self.tiles = []
        for letter in word.split(" "):
            if status == "won":
                bg, fg, border = GREEN_DARK, "#86efac", GREEN
            elif status == "lost":
                bg, fg, border = RED_DARK, "#fecdd3", RED
            elif letter != "_":
                bg, fg, border = "#0f2942", BLUE, BLUE
            else:
                bg, fg, border = BG_MAIN, TEXT_MUTED, BORDER
            tile = tk.Label(self.tiles_frame, text=" " if letter == "_" else letter, width=2, bg=bg, fg=fg,
                            font=("Courier", int(18 * self.scale), "bold"), pady=int(4 * self.scale),
                            highlightbackground=border, highlightthickness=2)
            tile.pack(side="left", padx=3)
            self.tiles.append(tile)

    def show_keys(self, guessed, word, can_guess):
        for letter, key in self.keys.items():
            if letter in guessed:
                bg, fg = ("#16a34a", "white") if letter in word else ("#9f1239", "#fecdd3")
                cursor = "arrow"
            elif can_guess:
                bg, fg, cursor = "#334155", TEXT_LIGHT, "hand2"
            else:
                bg, fg, cursor = BG_CARD, "#475569", "arrow"
            key.config(bg=bg, fg=fg, cursor=cursor)

    # ---------- resizing ----------
    def lock_starting_size(self):
        self.root.update_idletasks()
        width, height = self.root.winfo_reqwidth(), self.root.winfo_reqheight()
        self.base_width = self.column.winfo_reqwidth()
        self.root.geometry(f"{width}x{height}")
        self.root.minsize(width, height)
        self.column.pack_propagate(False)
        self.column.config(width=self.base_width)
        self.root.bind("<Configure>", self.on_resize)

    def on_resize(self, event):
        if event.widget is self.root:  # Wait briefly so we don't redraw on every pixel
            if self.layout_job:
                self.root.after_cancel(self.layout_job)
            self.layout_job = self.root.after(50, self.apply_layout)

    def apply_layout(self):
        width = max(self.base_width, min(self.root.winfo_width(), MAX_COLUMN_WIDTH))
        self.column.config(width=width)
        self.set_wide(width >= WIDE_LAYOUT_WIDTH)

        scale = max(1.0, min(width / self.base_width, 1.45))
        if abs(scale - self.scale) > 0.02:
            self.scale = scale
            self.players_panel.config(width=int(215 * scale))
            self.hearts_label.config(font=("Helvetica", int(13 * scale), "bold"))
            self.message_label.config(wraplength=int(420 * scale))
            self.guessed_label.config(wraplength=int(300 * scale))
            for key in self.keys.values():
                key.config(font=("Helvetica", int(11 * scale), "bold"), pady=int(5 * scale))
            self.show_tiles(*self.last_tiles)

    def set_wide(self, wide):
        """Drawing beside the word (wide) or above it (narrow)."""
        if wide == self.wide:
            return
        self.wide = wide
        self.scene_holder.pack_forget()
        self.word_panel.pack_forget()
        self.scene_holder.pack(side="left" if wide else "top", fill="both", expand=True)
        if wide:
            self.word_panel.pack(side="left", fill="y", padx=(14, 0))
        else:
            self.word_panel.pack(side="top", fill="x")

    def resize_scene(self, event):
        size = max(100, min(min(event.width, event.height) - 16, 640))
        if abs(size - self.scene.side) >= 4:
            self.scene.resize(size)
