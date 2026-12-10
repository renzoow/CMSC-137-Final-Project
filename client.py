"""CMSC 137 LE6 - Hangman client (Bretana, De Arroz, and Janiola). Run: python client.py"""

import json
import queue
import socket
import threading
import tkinter as tk
from tkinter import messagebox

from common import MAX_NAME_LENGTH, send_json
from window import Window


class HangmanClient:
    """Player actions and server replies. window.py handles the screen."""

    def __init__(self, root):
        # Set up the starting values, build the window, and start checking for server messages.
        # Also: pressing a letter key counts as a guess, and closing the window leaves cleanly.
        self.root = root
        self.sock = None            # None while disconnected
        self.inbox = queue.Queue()  # Messages from the background thread
        self.name = ""
        self.status = "idle"
        self.round_over = True
        self.guessed = []
        self.wins = self.losses = self.streak = 0
        self.scored = False         # Stops us from counting a round twice

        self.window = Window(root, self)
        self.check_inbox()
        root.bind("<Key>", self.on_key_press)
        root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ---------- connection ----------
    def connect(self):
        # Runs when the player clicks Connect.
        # 1. Read Host, Port and nickname from the boxes, e.g. 127.0.0.1, 5050, "Ana".
        # 2. Open a TCP connection to the server (shows an error if the server is off).
        # 3. Start a background thread that listens for server messages.
        # 4. Send {"action": "join", "name": "Ana"} to enter the game.
        if self.sock:
            return
        host = self.window.host_entry.get().strip()
        try:
            port = int(self.window.port_entry.get())
        except ValueError:
            messagebox.showwarning("Invalid Port", "Please enter a valid port number (e.g. 5050).")
            return

        name = " ".join(self.window.name_entry.get().split())
        if not 1 <= len(name) <= MAX_NAME_LENGTH:
            self.window.name_error(f"Please type a nickname (1-{MAX_NAME_LENGTH} characters).")
            return

        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)  # AF_INET = IPv4, SOCK_STREAM = TCP
            sock.connect((host, port))
        except OSError as err:
            messagebox.showerror("Connection Failed", f"Could not connect to {host}:{port}\n\n{err}\n\n"
                                 "Is the server running? Start it with:  python server.py")
            return

        self.sock, self.name = sock, name
        self.window.show_connected(name)
        # Wait for server messages on a separate thread so the window doesn't freeze
        threading.Thread(target=self.listen, args=(sock,), daemon=True).start()
        self.send({"action": "join", "name": name})

    def listen(self, sock):
        """(Background thread) Wait for messages so the window never freezes."""
        # Each line from the server is one message. Put it in the queue (inbox) for the
        # main thread to handle. When the connection ends, put None so the main thread knows.
        try:
            with sock.makefile("r", encoding="utf-8") as reader:
                for line in reader:
                    # Only the main thread may touch the window, so pass messages through a queue
                    self.inbox.put((sock, json.loads(line)))
        except (OSError, ValueError):
            pass
        self.inbox.put((sock, None))  # None means the connection ended

    def check_inbox(self):
        # Runs every 50 ms on the main (window) thread.
        # Takes each waiting message out of the queue and acts on it:
        # - None         = connection lost, go back to the start screen
        # - "join_error" = server refused us (e.g. name taken), show why
        # - "state"      = redraw the game with the new info
        while not self.inbox.empty():
            sock, message = self.inbox.get()
            if sock is not self.sock:
                continue  # Left over from an old connection
            if message is None:
                self.disconnect("Lost connection to the server.")
            elif message["type"] == "join_error":
                self.disconnect(message["message"])
            elif message["type"] == "state":
                self.update(message)
        self.root.after(50, self.check_inbox)  # Check the queue again in 50 ms

    def send(self, data):
        # Send one message to the server, e.g. {"action": "guess", "letter": "A"}.
        # If sending fails, the server is gone, so disconnect.
        if self.sock:
            try:
                send_json(self.sock, data)
            except OSError:
                self.disconnect("Lost connection to the server.")

    def disconnect(self, reason=""):
        # Closes the connection and goes back to the start screen.
        # shutdown() also wakes up the background thread that is waiting for messages,
        # so it can stop.
        if self.sock:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)  # Wakes up the background thread
            except OSError:
                pass
            self.sock.close()
        self.sock = None
        self.status, self.round_over, self.guessed = "idle", True, []
        self.window.show_disconnected(self.name, reason)

    def leave(self):
        # Tell the server we're leaving, then close the connection.
        self.send({"action": "disconnect"})
        self.disconnect()

    def on_close(self):
        # Runs when the window's X button is clicked: leave the game, then close the window.
        self.leave()
        self.root.destroy()

    # ---------- player actions ----------
    def on_key_press(self, event):
        # Typing a letter on the keyboard counts as a guess
        # (but not while typing in the Host or Port box).
        if self.root.focus_get() not in (self.window.host_entry, self.window.port_entry):
            letter = event.char.upper()
            if len(letter) == 1 and letter.isalpha():
                self.guess(letter)

    def guess(self, letter):
        # Only send the guess while we're still playing this round.
        # The server does the real checking (right, wrong, or invalid).
        if self.status == "playing":
            self.send({"action": "guess", "letter": letter})

    def click_letter(self, letter):
        # Clicking a letter key on the screen. Letters already used do nothing.
        if letter not in self.guessed:  # Used keys on screen do nothing
            self.guess(letter)

    def next_round(self):
        # Ask the server for a new word. Only allowed once the current round is over.
        if not self.sock:
            return
        if not self.round_over:
            self.window.warn_round_running()
            return
        self.window.scene.stop_confetti()
        self.send({"action": "new_game"})

    # ---------- server replies ----------
    def update(self, state):
        # Handles a new game state from the server.
        # 1. Save the status, round info and guessed letters.
        # 2. When a round ends, count it once in our own score (wins, losses, streak).
        # 3. Redraw the screen, and show confetti if we just won.
        self.status = state["status"]
        self.round_over = state["round_over"]
        self.guessed = state["guessed_letters"]

        new_win = False
        if self.status == "playing":
            self.scored = False
        elif self.status in ("won", "lost") and not self.scored:
            self.scored = True
            new_win = self.status == "won"
            self.wins += new_win
            self.losses += not new_win
            self.streak = self.streak + 1 if new_win else 0

        self.window.show_state(state)
        self.window.show_score(self.wins, self.losses, self.streak)
        if self.status == "playing":
            self.window.scene.stop_confetti()
        elif new_win:
            self.window.scene.start_confetti()


if __name__ == "__main__":
    root = tk.Tk()
    app = HangmanClient(root)
    root.mainloop()
