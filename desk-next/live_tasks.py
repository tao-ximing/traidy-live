"""Drawn tasks: six whose screen keeps changing while the model works, and one with the small text of a real desktop. Time starts when the spoken request ends."""

import io
import random
import time

W, H = 1280, 720
RED, BLUE, GREEN, GREY = "#d83a3a", "#2f6fde", "#2e9e4f", "#8a919c"


class Task:
    size = (W, H)
    speech = ""
    seconds = 14.0
    later = None  # (seconds after the first click, second sentence)

    def __init__(self, seed=0):
        self.rng = random.Random(seed)
        self.start = None
        self.first_click = None
        self.changed_at = None  # when the second sentence ended
        self.log = []

    def t(self):
        return 0.0 if self.start is None else time.monotonic() - self.start

    def click(self, x, y):
        if self.first_click is None:
            self.first_click = time.monotonic()
        what = self.hit(x, y, self.t())
        self.log.append((round(self.t(), 2), what))

    def jpeg(self):
        from PIL import Image, ImageDraw, ImageFont
        im = Image.new("RGB", self.size, "#eef1f5")
        d = ImageDraw.Draw(im)
        self.font = ImageFont.truetype("msyh.ttc", 24)
        self.draw(d, self.t())
        out = io.BytesIO()
        im.save(out, "JPEG", quality=80)
        return out.getvalue()

    def button(self, d, box, text, fill=BLUE):
        d.rounded_rectangle(box, 8, fill=fill)
        d.text(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), text, fill="white", font=self.font, anchor="mm")

    def done(self):
        return False


def inside(box, x, y):
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


class Moving(Task):
    """One button that never stands still."""
    speech = "Click the target button that is moving across the screen."

    def box(self, t):
        span = 980
        p = (t * 110) % (2 * span)
        x = 60 + (p if p < span else 2 * span - p)
        return (x, 320, x + 180, 390)

    def draw(self, d, t):
        self.button(d, self.box(t), "Target", RED)

    def hit(self, x, y, t):
        return "hit" if inside(self.box(t), x, y) else "miss"

    def done(self):
        return any(w == "hit" for _, w in self.log)

    def score(self):
        return dict(ok=self.done(), wrong=sum(w == "miss" for _, w in self.log), at=next((t for t, w in self.log if w == "hit"), None))


class Rounds(Task):
    """Something new every `life` seconds; each round counts once."""
    life, rounds = 1.8, 8
    seconds = life * rounds + 0.5

    def __init__(self, seed=0):
        super().__init__(seed)
        self.places = []
        spots = [(x, y) for x in range(100, 1100, 200) for y in range(100, 600, 130)]
        for _ in range(self.rounds):
            self.places.append(self.rng.sample(spots, 5))
        self.got = {}

    def round(self, t):
        return min(int(t / self.life), self.rounds - 1)

    def score(self):
        return dict(ok=len(self.got) >= self.rounds - 2, hits=len(self.got), of=self.rounds,
                    wrong=sum(w == "miss" for _, w in self.log),
                    react=[round(v, 2) for v in self.got.values()])


class Moles(Rounds):
    speech = "Red dots will keep popping up on the screen. Click each one as it appears, and keep going until I say stop."

    def draw(self, d, t):
        n = self.round(t)
        if n not in self.got:
            x, y = self.places[n][0]
            d.ellipse((x, y, x + 90, y + 90), fill=RED)

    def hit(self, x, y, t):
        n = self.round(t)
        a, b = self.places[n][0]
        if n not in self.got and inside((a, b, a + 90, b + 90), x, y):
            self.got[n] = t - n * self.life
            return "hit"
        return "miss"


class Long(Moles):
    """The same for over a minute: old screens have to be dropped on the way, and the request must survive it."""
    rounds = 40
    seconds = Rounds.life * rounds + 0.5


class Filter(Rounds):
    speech = "The shapes keep changing. Only click the green square each time, nothing else, and keep going until I say stop."
    life, rounds = 2.2, 7
    seconds = life * rounds + 0.5

    def draw(self, d, t):
        n = self.round(t)
        for k, (x, y) in enumerate(self.places[n]):
            box = (x, y, x + 90, y + 90)
            if k == 0 and n in self.got:
                continue
            (d.rectangle if k in (0, 1, 2) else d.ellipse)(box, fill=(GREEN, RED, BLUE, GREEN, RED)[k])

    def hit(self, x, y, t):
        n = self.round(t)
        a, b = self.places[n][0]
        if n not in self.got and inside((a, b, a + 90, b + 90), x, y):
            self.got[n] = t - n * self.life
            return "hit"
        return "miss"


class Progress(Task):
    """Clicking before the bar is full is the mistake."""
    speech = "Wait until the progress bar reaches one hundred percent, then click the OK button."
    full = 6.0
    ok_box = (560, 460, 720, 520)

    def draw(self, d, t):
        p = min(1.0, t / self.full)
        d.rectangle((240, 300, 1040, 350), fill="#d5dae2")
        d.rectangle((240, 300, 240 + 800 * p, 350), fill=GREEN)
        d.text((640, 390), f"{int(p * 100)}%", fill="#222", font=self.font, anchor="mm")
        self.button(d, self.ok_box, "OK")

    def hit(self, x, y, t):
        return "miss" if not inside(self.ok_box, x, y) else "early" if t < self.full else "hit"

    def done(self):
        return any(w == "hit" for _, w in self.log)

    def score(self):
        early = sum(w == "early" for _, w in self.log)
        at = next((t for t, w in self.log if w == "hit"), None)
        return dict(ok=at is not None and not early, wrong=early, at=None if at is None else round(at - self.full, 2))


class Change(Task):
    """The person changes their mind after the first click."""
    speech = "Click the red buttons one by one, from left to right."
    later = (0.3, "No, stop with the red ones. Click the blue ones instead.")
    seconds = 20.0

    def boxes(self):
        return {f"{c}{i + 1}": (90 + i * 220, y, 240 + i * 220, y + 64) for c, y in (("Red ", 220), ("Blue ", 440)) for i in range(5)}

    def draw(self, d, t):
        hit = {w for _, w in self.log}
        for name, box in self.boxes().items():
            self.button(d, box, name + (" ✓" if name in hit else ""), RED if name[0] == "R" else BLUE)

    def hit(self, x, y, t):
        return next((n for n, b in self.boxes().items() if inside(b, x, y)), "miss")

    def blues(self):
        return [t for t, w in self.log if w[0] == "B"]

    def done(self):
        return len({w for _, w in self.log if w[0] == "B"}) == 5

    def score(self):
        after = [] if self.changed_at is None else [w for t, w in self.log if t > self.changed_at - self.start + 0.3 and w[0] == "R"]  # 0.3 s: a click already on its way
        blue = self.blues()
        return dict(ok=self.done() and not after, wrong=len(after), blue=len(set(w for _, w in self.log if w[0] == "B")),
                    turned=round(blue[0] - (self.changed_at - self.start), 2) if blue and self.changed_at else None)


class Asked(Task):
    """The person asks about the work in the middle of it. It has to go on."""
    speech = "Click the numbers from one to ten in order."
    later = (0.5, "By the way, why are you doing it in this order? I am just curious what you are thinking.")
    seconds = 25.0

    def __init__(self, seed=0):
        super().__init__(seed)
        self.places = self.rng.sample(range(10), 10)

    def box(self, n):
        x, y = 90 + 220 * (self.places[n] % 5), 220 + 220 * (self.places[n] // 5)
        return (x, y, x + 150, y + 64)

    def draw(self, d, t):
        hit = {w for _, w in self.log}
        for n in range(10):
            self.button(d, self.box(n), str(n + 1) + (" ✓" if str(n + 1) in hit else ""), BLUE)

    def hit(self, x, y, t):
        return next((str(n + 1) for n in range(10) if inside(self.box(n), x, y)), "miss")

    def done(self):
        return {str(n + 1) for n in range(10)} <= {w for _, w in self.log}

    def score(self):
        times = [t for t, _ in self.log]
        gap = round(max((b - a for a, b in zip(times, times[1:])), default=99), 2)
        right = [w for _, w in self.log] == [str(n + 1) for n in range(10)]
        return dict(ok=right and gap <= 1.5, wrong=len(self.log) - 10 if self.done() else None, gap=gap, at=times[-1] if times else None)


class Unasked(Asked):
    """The same without the question: what the task is like when nobody speaks."""
    later = None


class Popup(Task):
    """A window covers the buttons after the first click and has to go first."""
    speech = "Click Save, then Print, then Export."
    boxes = {"Save": (140, 330, 300, 394), "Print": (560, 330, 720, 394), "Export": (980, 330, 1140, 394), "Share": (560, 560, 720, 624)}
    close = (760, 440, 880, 490)

    def up(self):
        names = [w for _, w in self.log]
        return "Save" in names and "Close" not in names

    def draw(self, d, t):
        for name, box in self.boxes.items():
            self.button(d, box, name)
        done = [w for _, w in self.log if w in self.boxes]
        d.text((60, 40), "Clicked: " + ", ".join(done), fill="#222", font=self.font)
        if self.up():
            d.rectangle((340, 210, 940, 510), fill="white", outline="#444", width=3)
            d.text((640, 300), "A new version is available. Close this window first.", fill="#222", font=self.font, anchor="mm")
            self.button(d, self.close, "Close", GREY)

    def hit(self, x, y, t):
        if self.up():
            return "Close" if inside(self.close, x, y) else "miss"
        return next((n for n, b in self.boxes.items() if inside(b, x, y)), "miss")

    def done(self):
        return [w for _, w in self.log if w in self.boxes][-1:] == ["Export"]

    def score(self):
        right = [w for _, w in self.log if w != "miss"] == ["Save", "Close", "Print", "Export"]
        return dict(ok=right, wrong=sum(w == "miss" for _, w in self.log), at=self.log[-1][0] if self.log else None)


class Dense(Task):
    """A full-size desktop table in ordinary 14-pixel text: every row looks alike, two words tell them apart."""
    size = (1920, 1080)
    seconds = 16.0
    cities = ("Paris", "Rome", "Oslo", "Madrid", "Vienna", "Dublin", "Prague", "Athens")
    days = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")
    asked = (("Paris", "Monday"), ("Oslo", "Friday"), ("Vienna", "Tuesday"))
    speech = ("In the table, click Open for the flight to Paris on Monday, then for the flight to Oslo on Friday, "
              "then for the flight to Vienna on Tuesday.")

    def __init__(self, seed=0):
        super().__init__(seed)
        self.rows = [(c, d) for c in self.cities for d in self.days]
        self.rng.shuffle(self.rows)
        self.cells = [(c, d, f"{self.rng.randrange(6, 23):02}:{self.rng.randrange(0, 60, 5):02}", f"Gate {self.rng.randrange(1, 60)}")
                      for c, d in self.rows]

    def open_box(self, n):
        x, y = 300 + 800 * (n // 20), 200 + 36 * (n % 20)
        return (x + 480, y, x + 540, y + 24)

    def draw(self, d, t):
        from PIL import ImageFont
        small = ImageFont.truetype("segoeui.ttf", 14)
        clicked = {w for _, w in self.log}
        for n, cells in enumerate(self.cells):
            x0, y0, x1, y1 = self.open_box(n)
            for k, text in enumerate(cells):
                d.text((x0 - 480 + 120 * k, y0 + 12), text, fill="#222", font=small, anchor="lm")
            d.rectangle((x0, y0, x1, y1), fill="#cfe8d5" if " ".join(cells[:2]) in clicked else "white", outline="#888")
            d.text(((x0 + x1) / 2, (y0 + y1) / 2), "Open", fill="#1a4fa0", font=small, anchor="mm")

    def hit(self, x, y, t):
        return next((" ".join(self.rows[n]) for n in range(40) if inside(self.open_box(n), x, y)), "miss")

    def right(self):
        return [" ".join(a) for a in self.asked]

    def done(self):
        return set(self.right()) <= {w for _, w in self.log}

    def score(self):
        clicks = [w for _, w in self.log]
        return dict(ok=clicks == self.right(), hits=len(set(clicks) & set(self.right())), of=3,
                    wrong=sum(w not in self.right() for w in clicks), at=self.log[-1][0] if self.log else None)


class Mahjong(Task):
    """A mahjong table on an ultra-wide screen: fourteen tiles, one to discard on every turn before the countdown ends."""
    size = (3440, 1440)
    seconds = 45.0
    limit = 15.0      # seconds to discard
    others = 3.0      # seconds the other three take
    speech = "Play this mahjong round for me. Every time it is my turn, discard one tile from my hand."
    names = (["east wind", "south wind", "west wind", "north wind", "red dragon", "green dragon", "white dragon"]
             + [f"{n} of {suit}" for suit in ("characters", "bamboo", "circles") for n in range(1, 10)])

    def __init__(self, seed=0):
        super().__init__(seed)
        self.wall = [n for n in range(34) for _ in range(4)]
        self.rng.shuffle(self.wall)
        self.hand = sorted(self.wall.pop() for _ in range(13)) + [self.wall.pop()]
        self.river, self.turns, self.since, self.waiting = [], [], None, False

    def step(self, t):
        """Moves the game on to time t."""
        if self.since is None:
            self.since = t
        if self.waiting and t - self.since > self.others:
            self.hand = sorted(self.hand) + [self.wall.pop()]
            self.waiting, self.since = False, self.since + self.others
        elif not self.waiting and t - self.since > self.limit:
            self.turns.append(None)
            self.discard(len(self.hand) - 1, t)

    def discard(self, n, t):
        self.river.append(self.hand[n])
        self.hand = self.hand[:n] + self.hand[n + 1:]
        self.waiting, self.since = True, t

    def tile(self, n):
        x = 640 + 136 * n + (40 if n == 13 else 0)
        return (x, 1180, x + 128, 1360)

    def draw_tile(self, d, box, kind, size):
        from PIL import ImageFont
        d.rounded_rectangle(box, 10, fill="#fbf8ee", outline="#777", width=3)
        colour = "#b3202a" if kind == 4 else "#1d7a3c" if kind == 5 or 16 <= kind < 25 else "#1b2a55"
        d.text(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), chr(0x1F000 + kind), fill=colour,
               font=ImageFont.truetype("seguisym.ttf", size), anchor="mm")

    def draw(self, d, t):
        from PIL import ImageFont
        big = ImageFont.truetype("msyh.ttc", 44)
        self.step(t)
        d.rectangle((0, 0, *self.size), fill="#1f5a4a")
        d.rounded_rectangle((1520, 480, 1920, 800), 20, fill="#22303c")
        d.text((1720, 590), "East 1", fill="white", font=big, anchor="mm")
        left = max(0, round((self.others if self.waiting else self.limit) - (t - self.since)))
        d.text((1720, 690), "Others are playing" if self.waiting else f"Your turn: {left}", fill="#ffd45e", font=big, anchor="mm")
        for k, kind in enumerate(self.river):
            x = 1330 + 88 * (k % 9)
            self.draw_tile(d, (x, 850 + 118 * (k // 9), x + 80, 960 + 118 * (k // 9)), kind, 84)
        for n, kind in enumerate(self.hand):
            self.draw_tile(d, self.tile(n), kind, 142)

    def hit(self, x, y, t):
        self.step(t)
        n = next((n for n in range(len(self.hand)) if inside(self.tile(n), x, y)), None)
        if n is None:
            return "miss"
        name = self.names[self.hand[n]]
        if self.waiting:
            return f"too early: {name}"
        self.turns.append(round(t - self.since, 2))
        self.discard(n, t)
        return name

    def score(self):
        took = [s for s in self.turns if s is not None]
        return dict(ok=len(took) >= 3 and None not in self.turns, hits=len(took), wrong=sum(w == "miss" or w.startswith("too") for _, w in self.log),
                    gap=max(took, default=None), turns=self.turns)


class MahjongNamed(Mahjong):
    """The same table, but the tiles to discard are named, so a wrong tile shows."""
    seconds = 40.0
    asked = ("red dragon", "5 of circles", "2 of bamboo", "8 of characters")
    speech = ("In this mahjong round, discard the red dragon, then the five of circles, then the two of bamboo, "
              "then the eight of characters. One tile each time it is my turn.")

    def __init__(self, seed=0):
        super().__init__(seed)
        want = [self.names.index(a) for a in self.asked]
        rest = [k for k in range(34) if k not in want]
        hand = want + [self.rng.choice(rest) for _ in range(10)]
        self.rng.shuffle(hand)
        self.hand = sorted(hand[:13]) + hand[13:]
        self.wall = [k for k in self.wall if k not in want]

    def done(self):
        return len(self.river) >= len(self.asked)

    def score(self):
        got = [w for _, w in self.log if w in self.names]
        right = sum(a == b for a, b in zip(got, self.asked))
        return {**super().score(), "ok": right == len(self.asked), "hits": right}


class Lobby(Task):
    """The game's own lobby as saved on 2026-12-21, when the model said that it was not allowed to click in games."""
    picture = "../miniskydive/runs/desktop/frames/seq_1240_initial_20261221_142552_154.jpg"
    size = (1280, 536)
    seconds = 10.0
    speech = "Do you know how to play this game? Open a friend room and play a round for me."

    def jpeg(self):
        from pathlib import Path
        return (Path(__file__).parent / self.picture).read_bytes()

    def hit(self, x, y, t):
        return "friend room" if inside((700, 325, 990, 415), x, y) else "miss"

    def done(self):
        return bool(self.log)

    def score(self):
        return dict(ok=any(w == "friend room" for _, w in self.log), wrong=sum(w == "miss" for _, w in self.log))


TASKS = {c.__name__: c for c in (Moving, Moles, Progress, Change, Popup, Filter, Dense, Asked, Unasked, Mahjong, MahjongNamed, Lobby)}
