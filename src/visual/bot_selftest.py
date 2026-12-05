"""
bot_selftest.py - runs snake_bot.py against a FAKE google snake (no browser, no internet)

the fake runs your PortalEnv on a real clock (135 ms ticks, 2-key input buffer, smooth sliding animation),
draws frames in google-like colors, and takes key presses. if the bot can read those frames and score well here,
the tracking / decision logic works; what is left to check on the real site is the colors (use --calibrate).

python bot_selftest.py [--map standard] [--seconds 40] [--tick 0.135]
"""
from pathlib import Path
import sys
import time
import threading
import argparse
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PIL import Image, ImageDraw
from src.game.snake import *
from src.game.portal import *
import snake_bot
from snake_bot import Bot, MAPS

TILE = ((170, 215, 81), (162, 209, 73))
BLUE = (78, 124, 246)
PAIR = [(231, 71, 29), (255, 176, 32), (155, 93, 229), (0, 180, 216), (241, 91, 181), (46, 196, 182)]


class FakeSite:
    def __init__(self, rows, cols, tick=0.135, cell=36):
        self.rows, self.cols, self.tick, self.cell = rows, cols, tick, cell
        self.env = PortalEnv(rows=rows, cols=cols)
        self.env.setup()
        self.lock = threading.Lock()
        self.queue = []
        self.started = False
        self.prev = None                 #(prev snake cells, prev fruits, prev pair)
        self.t_tick = time.time()
        self.stop = False
        threading.Thread(target=self.loop, daemon=True).start()

    def press(self, d):
        with self.lock:
            self.started = True
            if len(self.queue) < 2:
                self.queue.append(d)

    def loop(self):
        nxt = None
        while not self.stop:
            time.sleep(0.002)
            with self.lock:
                if not self.started or not self.env.gamestate:
                    continue
                now = time.time()
                if nxt is None:
                    nxt = now + self.tick
                if now < nxt:
                    continue
                nxt += self.tick
                e = self.env
                act = self.queue.pop(0) if self.queue else e.gamesnake.direction
                self.prev = (list(e.gamesnake.past), list(e.fruits), e.pair_id)
                e.step(act)
                self.t_tick = time.time()

    #drawing
    def grab(self):
        with self.lock:
            e = self.env
            snake = list(e.gamesnake.past)
            fruits = list(e.fruits)
            pair = e.pair_id
            tele = e.just_teleported
            direction = e.gamesnake.direction
            prev = self.prev
            p = min(1.0, (time.time() - self.t_tick) / self.tick) if self.started and e.gamestate else 1.0
        C = self.cell
        img = Image.new('RGB', (self.cols * C, self.rows * C))
        d = ImageDraw.Draw(img)
        for r in range(self.rows):
            for c in range(self.cols):
                d.rectangle([c * C, r * C, (c + 1) * C - 1, (r + 1) * C - 1], fill=TILE[(r + c) % 2])
        col = PAIR[pair % len(PAIR)]
        shown = fruits
        if tele and prev and p < 0.5:
            shown, col = prev[1], PAIR[prev[2] % len(PAIR)]
        for (r, c) in shown:
            cx, cy = (c + .5) * C, (r + .5) * C
            d.ellipse([cx - C * .27, cy - C * .27, cx + C * .27, cy + C * .27], fill=col)

        lerp = lambda a, b, t: (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        if prev and p < 1 and len(prev[0]):
            pp = prev[0]
            pH, nH = pp[-1], snake[-1]
            dd = DIRECTIONS[direction]
            if tele:
                A = (pH[0] + dd[0], pH[1] + dd[1])
                head_pts = [lerp(pH, A, p * 2)] if p < .5 else [A, None, nH]
            else:
                head_pts = [lerp(pH, nH, p)]
            tail = lerp(pp[0], snake[0], p) if abs(pp[0][0] - snake[0][0]) + abs(pp[0][1] - snake[0][1]) <= 1 else snake[0]
            pts = [tail] + snake[:-1] + head_pts
        else:
            pts = list(snake)
        run, w = [], int(C * .74)
        def flush():
            if len(run) > 1:
                d.line([((q[1] + .5) * C, (q[0] + .5) * C) for q in run], fill=BLUE, width=w, joint='curve')
            for q in run:
                x, y = (q[1] + .5) * C, (q[0] + .5) * C
                d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=BLUE)
            run.clear()
        last = None
        for q in pts:
            if q is None:
                flush(); last = None; continue
            if last is not None and abs(q[0] - last[0]) + abs(q[1] - last[1]) > 1.5:
                flush()
            run.append(q); last = q
        flush()
        h = pts[-1] if pts[-1] is not None else pts[-2]
        hx, hy = (h[1] + .5) * C, (h[0] + .5) * C
        for s in (-1, 1):                                      #white eyes (not blue, not fruit colored)
            d.ellipse([hx - 3 + s * C * .17, hy - 3, hx + 3 + s * C * .17, hy + 3], fill=(255, 255, 255))
        return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--map', choices=list(MAPS), default='standard')
    ap.add_argument('--seconds', type=float, default=40)
    ap.add_argument('--tick', type=float, default=0.135)
    a = ap.parse_args()
    rows, cols = MAPS[a.map]
    site = FakeSite(rows, cols, a.tick)
    bot = Bot(site, rows, cols, log=lambda m: None)
    size = bot.run(a.seconds)
    e = site.env
    site.stop = True
    print(f'bot mirror size {size} | real (fake site) size {e.gamesnake.size} | alive {e.gamestate} | '
          f'real head {e.gamesnake.head} mirror head {bot.env.gamesnake.head} | ticks {e.count}')


if __name__ == '__main__':
    main()
