"""Colors and the hangman picture."""

import random
import tkinter as tk

BG_MAIN, BG_CARD, BORDER = "#0f172a", "#1e293b", "#334155"
TEXT_LIGHT, TEXT_MUTED = "#f8fafc", "#94a3b8"
BLUE, GOLD = "#38bdf8", "#facc15"
GREEN, GREEN_DARK, GREEN_LIGHT = "#22c55e", "#14532d", "#4ade80"
RED, RED_DARK = "#f43f5e", "#4c0519"

SCENE_SIZE = 200
SKIN, WOOD = "#fde68a", "#b45309"
# Body, left arm, right arm, left leg, right leg (one per wrong guess, after the head)
LIMBS = [(155, 98, 155, 152), (155, 110, 129, 134), (155, 110, 181, 134),
         (155, 152, 135, 188), (155, 152, 175, 188)]


class HangmanCanvas(tk.Canvas):
    def __init__(self, parent):
        super().__init__(parent, width=SCENE_SIZE, height=SCENE_SIZE, bg="#0b1220",
                         highlightbackground=BORDER, highlightthickness=2)
        self.side = SCENE_SIZE
        self.confetti, self.confetti_job = [], None
        self.draw(0, "idle")

    def resize(self, side):
        self.side = side
        self.config(width=side, height=side)
        self.draw(*self.last)

    def draw(self, wrong, status):
        self.last = (wrong, status)
        self.delete("all")

        # Stars, grass, and gallows, on a 250 x 250 grid
        for x, y in [(25, 22), (70, 18), (195, 28), (225, 55), (40, 75), (210, 110)]:
            self.create_oval(x, y, x + 2, y + 2, fill="#475569", outline="")
        self.create_rectangle(0, 215, 250, 250, fill=GREEN_DARK, outline="")
        self.create_line(0, 215, 250, 215, fill=GREEN, width=2)
        for box in [(32, 208, 130, 218), (58, 30, 68, 210), (58, 30, 165, 38)]:
            self.create_rectangle(*box, fill=WOOD, outline="#78350f")
        self.create_line(68, 62, 96, 38, fill=WOOD, width=5)
        self.create_line(155, 38, 155, 62, fill="#d97706", width=3)

        if status == "won":
            self.draw_head(135 - 36, "happy")
            for line in [(155, 135, 155, 179), (155, 147, 129, 123), (155, 147, 181, 123),
                         (155, 179, 137, 210), (155, 179, 173, 210)]:
                self.create_line(*line, fill=SKIN, width=4)
        else:
            if wrong >= 1:
                self.draw_head(62, status)
            for line in LIMBS[:max(0, wrong - 1)]:
                self.create_line(*line, fill=SKIN, width=4)

        # Scale to the canvas size; line widths need scaling separately
        scale = self.side / 250
        self.scale("all", 0, 0, scale, scale)
        if scale > 0.8:
            for item in self.find_all():
                self.itemconfigure(item, width=float(self.itemcget(item, "width")) * scale / 0.8)

    def draw_head(self, top, mood):
        self.create_oval(137, top, 173, top + 36, fill=SKIN, outline="#f59e0b", width=2)
        if mood == "lost":
            for x in (146, 158):
                self.create_line(x, top + 11, x + 6, top + 17, width=2, fill="#dc2626")
                self.create_line(x + 6, top + 11, x, top + 17, width=2, fill="#dc2626")
            self.create_arc(147, top + 22, 163, top + 32, start=20, extent=140, style="arc", width=2, outline="#dc2626")
            return
        for x in (148, 158):
            self.create_oval(x, top + 12, x + 4, top + 16, fill=BG_MAIN)
        if mood == "happy":
            self.create_arc(146, top + 16, 164, top + 28, start=200, extent=140, style="arc", width=2, outline=BG_MAIN)
        else:
            self.create_line(149, top + 24, 161, top + 24, width=2, fill=BG_MAIN)

    # ---------- win confetti ----------
    def start_confetti(self):
        self.stop_confetti()
        for _ in range(25):
            x, y = random.randint(10, self.side - 10), random.randint(-30, 50)
            color = random.choice([GREEN, BLUE, GOLD, RED, "#a855f7"])
            piece = self.create_rectangle(x, y, x + 6, y + 6, fill=color, outline="")
            self.confetti.append((piece, random.uniform(3, 5)))
        self.fall()

    def fall(self):
        falling = []
        for piece, speed in self.confetti:
            self.move(piece, 0, speed)
            position = self.coords(piece)
            if position and position[1] < self.side + 5:
                falling.append((piece, speed))
            else:
                self.delete(piece)
        self.confetti = falling
        if falling:
            self.confetti_job = self.after(40, self.fall)

    def stop_confetti(self):
        if self.confetti_job:
            self.after_cancel(self.confetti_job)
            self.confetti_job = None
        for piece, _speed in self.confetti:
            self.delete(piece)
        self.confetti = []
