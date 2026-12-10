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

    # ==========================================================
    #  CONNECTING TO THE SERVER
    # ==========================================================

    def connect(self):
        """
        Runs when the player clicks Connect.

        1. Read Host, Port and nickname, e.g. 127.0.0.1, 5050, "Ana"
        2. Open a TCP connection to the server
        3. Start a background thread that listens for server messages
        4. Send {"action": "join", "name": "Ana"}
        """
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
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)  # IPv4 + TCP
            sock.connect((host, port))
        except OSError as err:
            messagebox.showerror("Connection Failed", f"Could not connect to {host}:{port}\n\n{err}\n\n"
                                 "Is the server running? Start it with:  python server.py")
            return

        self.sock, self.name = sock, name
        self.window.show_connected(name)
        threading.Thread(target=self.listen, args=(sock,), daemon=True).start()
        self.send({"action": "join", "name": name})

    def send(self, data):
        """Send one message, e.g. {"action": "guess", "letter": "A"}."""
        if self.sock:
            try:
                send_json(self.sock, data)
            except OSError:
                self.disconnect("Lost connection to the server.")

    def disconnect(self, reason=""):
        """Close the connection and go back to the start screen."""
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
        self.send({"action": "disconnect"})
        self.disconnect()

    def on_close(self):
        """The window's X button was clicked."""
        self.leave()
        self.root.destroy()

    # ==========================================================
    #  RECEIVING MESSAGES
    # ==========================================================

    def listen(self, sock):
        """
        (Background thread) Wait for messages so the window never freezes.

        Only the main thread may touch the window, so each message goes
        into a queue (self.inbox). None means the connection ended.
        """
        try:
            with sock.makefile("r", encoding="utf-8") as reader:
                for line in reader:
                    self.inbox.put((sock, json.loads(line)))
        except (OSError, ValueError):
            pass
        self.inbox.put((sock, None))  # None means the connection ended

    def check_inbox(self):
        """
        (Main thread) Every 50 ms, handle the messages waiting in the queue.

            None          ->  connection lost
            "join_error"  ->  server refused us, e.g. name taken
            "state"       ->  redraw the game
        """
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
        self.root.after(50, self.check_inbox)

    def update(self, state):
        """
        Show a new game state from the server.
        When a round ends, count it once in our score (wins, losses, streak).
        """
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

    # ==========================================================
    #  PLAYER ACTIONS
    # ==========================================================

    def on_key_press(self, event):
        """Typing a letter guesses it (except while typing in Host or Port)."""
        if self.root.focus_get() not in (self.window.host_entry, self.window.port_entry):
            letter = event.char.upper()
            if len(letter) == 1 and letter.isalpha():
                self.guess(letter)

    def guess(self, letter):
        """Send a guess. The server decides if it's right, wrong, or invalid."""
        if self.status == "playing":
            self.send({"action": "guess", "letter": letter})

    def click_letter(self, letter):
        if letter not in self.guessed:  # Used keys on screen do nothing
            self.guess(letter)

    def next_round(self):
        """Ask for a new word. Only allowed once the current round is over."""
        if not self.sock:
            return
        if not self.round_over:
            self.window.warn_round_running()
            return
        self.window.scene.stop_confetti()
        self.send({"action": "new_game"})


if __name__ == "__main__":
    root = tk.Tk()
    app = HangmanClient(root)
    root.mainloop()
