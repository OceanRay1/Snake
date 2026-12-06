"""
snake_bot.py - plays the real Google Snake (portal mode) with your astar_portal_agent

how it works
  1. opens google snake in a browser (playwright), you pick Portal mode + map by hand and press Enter
  2. every few ms it screenshots the board and reads it: which cells are snake, which cells are fruit
  3. it keeps a mirror PortalEnv of the real game (so the agent sees the same state your own env has)
  4. after every tick it asks astar_portal_agent for a move and presses the arrow key

setup
  pip install playwright pillow
  playwright install chromium

run
  python snake_bot.py --map standard --calibrate     (checks that the bot reads the board correctly)
  python snake_bot.py --map standard                 (plays)

use Normal or Slow game speed at first. Fast (89 ms/tick) leaves very little time to react.
"""
from pathlib import Path
import sys
import io
import base64
import time
import argparse
from collections import deque
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PIL import Image, ImageDraw
from src.game.snake import *
from src.game.portal import *
from src.algo.portal_astar import astar_portal_agent, direction_to

#the plain /fbx?fbx=snake_arcade page has no settings gear (no way to pick Portal mode), so use the normal search result
URL = 'https://www.google.com/search?q=snake+game'

#(rows, cols)
MAPS = {'standard': (15, 17), 'small': (9, 10), 'large': (21, 24)}

KEYS = {'up': 'ArrowUp', 'down': 'ArrowDown', 'left': 'ArrowLeft', 'right': 'ArrowRight'}

#how the board is read ---------------------------------------------------------------------
SAMPLES = (0.2, 0.5, 0.8)       #3x3 sample points inside every cell (used to see the snake)
FRUIT_SAMPLES = (0.3, 0.5, 0.7) #tighter 3x3 grid for fruits, which are smaller than the snake
NEW_HEAD_MIN = 2                #blue samples needed to say "the head just entered this cell"
SNAKE_MIN = 4                   #blue samples needed to say "this cell is solidly snake"
FRUIT_MIN = 2                   #fruit-colored samples needed to say "this cell holds a fruit"
RECENT_TAIL_S = 0.15            #a cell the tail just left can still look blue for a moment
PENDING_TTL_S = 0.5             #a key that wasn't used within this time is considered lost
STALL_S = 3.0                   #no movement for this long = game over (or lost sync)


def classify(px):
    """one pixel -> 'snake' | 'bg' | 'fruit' | 'other'. tune these if --calibrate shows wrong cells."""
    r, g, b = px[0], px[1], px[2]
    mx, mn = max(r, g, b), min(r, g, b)
    d = mx - mn
    if b == mx and d >= 60 and mx >= 150 and -0.1 * d <= g - r <= 0.5 * d:
        return 'snake'                                  #google snake blue (hue ~212-240; purple and cyan fruits stay fruits)
    if g > r + 15 and g > b + 60 and g > 150:
        return 'bg'                                     #light green board tiles
    if d > 70:
        return 'fruit'                                  #strongly colored, not tile green, not snake blue
    return 'other'                                      #white eye, black pupil, grey, ...


class Vision:
    def __init__(self, rows, cols):
        self.rows, self.cols = rows, cols

    @staticmethod
    def find_field(img, stride=2):
        """the canvas can include a border around the board and the page has other stuff around it. the
        playfield is the biggest solid block of light-green tiles, so return its bounding box
        (left, top, right, bottom) in image pixels, ignoring stray green pixels elsewhere on the page."""
        w, h = img.size
        px = img.load()
        xs, ys = list(range(0, w, stride)), list(range(0, h, stride))

        def biggest_run(counts):
            mx = max(counts)
            if mx == 0:
                return None
            thr = 0.4 * mx
            best, i = None, 0
            while i < len(counts):
                if counts[i] >= thr:
                    j = i
                    while j < len(counts) and counts[j] >= thr:
                        j += 1
                    if best is None or j - i > best[1] - best[0]:
                        best = (i, j)
                    i = j
                else:
                    i += 1
            return best

        rows = [0] * len(ys)
        for yi, y in enumerate(ys):
            n = 0
            for x in xs:
                if classify(px[x, y]) == 'bg':
                    n += 1
            rows[yi] = n
        ry = biggest_run(rows)
        if not ry:
            return None
        cols = [0] * len(xs)                     #second pass: only look at the rows of the board
        for y in ys[ry[0]:ry[1]]:
            for xi, x in enumerate(xs):
                if classify(px[x, y]) == 'bg':
                    cols[xi] += 1
        rx = biggest_run(cols)
        if not rx:
            return None
        return (xs[rx[0]], ys[ry[0]], min(w, xs[rx[1] - 1] + stride), min(h, ys[ry[1] - 1] + stride))

    def parse(self, img):
        """returns ({cell: blue_samples}, [fruit cells])"""
        w, h = img.size
        cw, ch = w / self.cols, h / self.rows
        px = img.load()
        blue, fruits = {}, []
        for r in range(self.rows):
            for c in range(self.cols):
                nb = nf = 0
                for fy in SAMPLES:
                    for fx in SAMPLES:
                        if classify(px[min(w - 1, int((c + fx) * cw)), min(h - 1, int((r + fy) * ch))]) == 'snake':
                            nb += 1
                for fy in FRUIT_SAMPLES:
                    for fx in FRUIT_SAMPLES:
                        if classify(px[min(w - 1, int((c + fx) * cw)), min(h - 1, int((r + fy) * ch))]) == 'fruit':
                            nf += 1
                if nb:
                    blue[(r, c)] = nb
                if nf >= FRUIT_MIN and nb < 2:
                    fruits.append((r, c))
        return blue, fruits

    def overlay(self, img, blue, fruits):
        out = img.copy()
        d = ImageDraw.Draw(out)
        w, h = out.size
        cw, ch = w / self.cols, h / self.rows
        for r in range(self.rows):
            d.line([(0, r * ch), (w, r * ch)], fill=(0, 0, 0), width=1)
        for c in range(self.cols):
            d.line([(c * cw, 0), (c * cw, h)], fill=(0, 0, 0), width=1)
        for (r, c), n in blue.items():
            if n >= SNAKE_MIN:
                d.text((c * cw + 3, r * ch + 3), 'S', fill=(255, 255, 255))
        for (r, c) in fruits:
            d.text((c * cw + 3, r * ch + 3), 'F', fill=(0, 0, 0))
        return out


#talking to the browser ----------------------------------------------------------------------
class PlaywrightIO:
    def __init__(self):
        self.pw = self.browser = self.page = None
        self.box = None

    def open(self, url=URL):
        from playwright.sync_api import sync_playwright
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch(headless=False)
        self.page = self.browser.new_page(viewport={'width': 1200, 'height': 950})
        self.page.goto(url)
        self.cdp = self.page.context.new_cdp_session(self.page)

    def locate(self, box=None, rows=None, cols=None):
        """find the board. with --box the position is given. otherwise take a screenshot of the whole page and
        look for the light-green tiled playfield by color (works whatever the page is built from)."""
        if box:
            self.box = dict(zip(('x', 'y', 'width', 'height'), box))
            return
        info = self.page.evaluate("() => ({w: innerWidth, h: innerHeight, sx: scrollX, sy: scrollY})")
        res = self.cdp.send('Page.captureScreenshot', {'format': 'png', 'fromSurface': True})
        img = Image.open(io.BytesIO(base64.b64decode(res['data']))).convert('RGB')
        img.save('page_raw.png')
        f = Vision.find_field(img)
        if not f:
            raise SystemExit('could not find the green board on the page (saved page_raw.png - is the game visible and '
                             'not covered by a pop-up?). you can also pass --box x,y,w,h')
        k = img.width / info['w']                      #screenshot pixels per css pixel
        l, t, r, b = f
        self.box = {'x': l / k + info['sx'], 'y': t / k + info['sy'], 'width': (r - l) / k, 'height': (b - t) / k}
        print(f'board found: {self.box["width"]:.0f}x{self.box["height"]:.0f} px at ({self.box["x"]:.0f}, {self.box["y"]:.0f})')
        if rows and cols:
            cw, ch = self.box['width'] / cols, self.box['height'] / rows
            print(f'cells are {cw:.1f}x{ch:.1f} px')
            if abs(cw - ch) > 0.08 * max(cw, ch):
                print('warning: cells are not square - is --map the same map that is selected on the page, '
                      'and is the whole board visible (not cut off by the window)?')

    def fit_to_field(self, rows, cols):
        """shrink the capture box to the tiled playfield (drops any border around it)"""
        img = self.grab()
        f = Vision.find_field(img)
        if not f:
            print('warning: could not find the green tiles, using the whole canvas')
            return
        sx, sy = img.width / self.box['width'], img.height / self.box['height']
        l, t, r, b = f
        self.box = {'x': self.box['x'] + l / sx, 'y': self.box['y'] + t / sy,
                    'width': (r - l) / sx, 'height': (b - t) / sy}
        cw, ch = self.box['width'] / cols, self.box['height'] / rows
        print(f'playfield found: {self.box["width"]:.0f}x{self.box["height"]:.0f} px, cells {cw:.1f}x{ch:.1f} px')
        if abs(cw - ch) > 0.08 * max(cw, ch):
            print('warning: cells are not square - is --map the same map that is selected on the page?')

    def grab(self):
        #talk to chrome's devtools directly: playwright's own page.screenshot() can pull the window to the
        #front on every call, which makes the browser and terminal fight for focus (flickering windows)
        b = self.box
        res = self.cdp.send('Page.captureScreenshot', {
            'format': 'png', 'fromSurface': True,
            'clip': {'x': b['x'], 'y': b['y'], 'width': b['width'], 'height': b['height'], 'scale': 1}})
        return Image.open(io.BytesIO(base64.b64decode(res['data']))).convert('RGB')

    def press(self, direction):
        self.page.keyboard.press(KEYS[direction])

    def close(self):
        try:
            self.browser.close()
            self.pw.stop()
        except Exception:
            pass


#the bot ---------------------------------------------------------------------------------------
def set_fruits(env, a, b):
    for (x, y) in list(env.fruits):
        env.board[x][y] = 0
    env.fruits = {}
    env.place_pair(a, b)


class Bot:
    def __init__(self, io_, rows, cols, agent=None, log=print):
        self.io = io_
        self.vision = Vision(rows, cols)
        self.rows, self.cols = rows, cols
        self.agent = agent or (lambda env: astar_portal_agent(env, tail_margin=1, safe_exit=True, allow_reverse=False))
        self.log = log
        self.env = None
        self.pending = []              #[(direction, time sent)] keys the game has not used yet
        self.recent_tail = {}          #{cell: until-time}
        self.prev_fruits = None
        self.last_decide = 0
        self.moves = 0

    #--- start state -------------------------------------------------------------------------
    def initial_sync(self, timeout=10):
        """wait until the board shows a length-3 snake and exactly one fruit pair, then mirror it"""
        t_end = time.time() + timeout
        seen = None
        while time.time() < t_end:
            blue, fruits = self.vision.parse(self.io.grab())
            snake = sorted(c for c, n in blue.items() if n >= SNAKE_MIN)
            if len(snake) == 3 and len(fruits) == 2 and len({r for r, _ in snake}) == 1:
                cur = (tuple(snake), tuple(sorted(fruits)))
                if cur == seen:
                    break
                seen = cur
            time.sleep(0.05)
        else:
            raise SystemExit('could not read a starting board (3 snake cells + 2 fruits). run with --calibrate')

        snake = [(r, c) for r, c in sorted(snake, key=lambda p: p[1])]       #tail ... head, facing right
        env = PortalEnv(rows=self.rows, cols=self.cols)
        env.setup()
        for x in range(self.rows):
            for y in range(self.cols):
                env.board[x][y] = 0
        env.fruits = {}
        s = env.gamesnake
        s.past = deque(snake)
        s.head = snake[-1]
        s.size = 3
        s.direction = 'right'
        for (x, y) in snake:
            env.board[x][y] = 1
        env.place_pair(*sorted(fruits))
        self.env = env
        self.prev_fruits = frozenset(fruits)
        self.log(f'start: snake {snake}, fruits {sorted(fruits)}')

    #--- tracking -----------------------------------------------------------------------------
    def next_head(self, blue):
        env = self.env
        hx, hy = env.gamesnake.head
        body = set(env.gamesnake.past)
        now = time.time()
        cands = []
        for d, (dx, dy) in DIRECTIONS.items():
            n = (hx + dx, hy + dy)
            if not (0 <= n[0] < self.rows and 0 <= n[1] < self.cols):
                continue
            if n in body or n in env.fruits or self.recent_tail.get(n, 0) > now:
                continue
            if blue.get(n, 0) >= NEW_HEAD_MIN:
                cands.append((blue[n], n, d))
        if not cands:
            return None
        cands.sort(reverse=True)
        if len(cands) > 1 and cands[0][0] == cands[1][0]:
            return None                                  #not clear yet, look again next frame
        return cands[0][2]

    def mirror_step(self, d):
        env = self.env
        tail = env.gamesnake.past[0]
        env.step(d)
        if tail not in env.gamesnake.past:
            self.recent_tail[tail] = time.time() + RECENT_TAIL_S
        self.moves += 1
        #the key we sent was used (or the game just went straight): drop it if it matches
        if self.pending and self.pending[0][0] == d:
            self.pending.pop(0)

    def update(self, blue, fruits):
        """sync the mirror with what is on screen. returns True if the game advanced."""
        env = self.env
        progressed = False

        #1) snake head moves (loop in case a tick was missed)
        for _ in range(3):
            d = self.next_head(blue)
            if not d:
                break
            self.mirror_step(d)
            progressed = True

        #2) a brand new fruit pair on screen = the old pair was eaten
        cur = frozenset(fruits)
        stable = (cur == self.prev_fruits and len(cur) == 2)
        self.prev_fruits = cur
        old = set(env.fruits)
        if stable and cur != old:                       #(a new pair may even reuse one of the old cells)
            head = env.gamesnake.head
            near = [f for f in old if abs(f[0] - head[0]) + abs(f[1] - head[1]) == 1]
            if len(near) > 1:
                ahead = DIRECTIONS[env.gamesnake.direction]
                near = [f for f in near if (f[0] - head[0], f[1] - head[1]) == ahead] or near
            if near:
                self.mirror_step(direction_to(head, near[0]))      #mirror teleports + grows
                #the head is still drawn sliding into the eaten fruit's cell for a moment: don't mistake that for a move
                self.recent_tail[near[0]] = time.time() + 0.3
            set_fruits(env, *sorted(cur))
            progressed = True
            self.log(f'ate -> size {env.gamesnake.size}, head {env.gamesnake.head}, new fruits {sorted(cur)}')
        return progressed

    #--- acting -------------------------------------------------------------------------------
    def decide(self):
        env = self.env
        now = time.time()
        self.pending = [p for p in self.pending if now - p[1] < PENDING_TTL_S]
        self.last_decide = now
        if self.pending or not env.gamestate:
            return
        act = self.agent(env)
        if act and act != env.gamesnake.direction:
            self.io.press(act)
            self.pending.append((act, now))

    def run(self, max_seconds=None):
        self.initial_sync()
        self.io.press('right')                               #first arrow key starts the game
        t_start = last_event = time.time()
        while True:
            now = time.time()
            if max_seconds and now - t_start > max_seconds:
                self.log('time limit reached')
                break
            if now - last_event > STALL_S:
                self.log('no movement - game over (or the bot lost sync)')
                break
            blue, fruits = self.vision.parse(self.io.grab())
            if self.update(blue, fruits):
                last_event = time.time()
                self.decide()
            elif not self.pending and time.time() - self.last_decide > 0.25:
                self.decide()
            if not self.env.gamestate:
                self.log('mirror says the snake died')
                break
        s = self.env.gamesnake
        self.log(f'done: size {s.size}, {self.moves} moves, {time.time() - t_start:.1f}s')
        return s.size


#cli --------------------------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description='play google snake portal mode with the A* portal agent')
    ap.add_argument('--map', choices=list(MAPS), default='standard', help='must match the map selected on the page')
    ap.add_argument('--box', help='board position in pixels, x,y,w,h (only if the canvas is not found automatically)')
    ap.add_argument('--calibrate', action='store_true', help='save a picture showing what the bot sees, then exit')
    ap.add_argument('--seconds', type=float, help='stop after this many seconds')
    ap.add_argument('--url', default=URL, help='page to open (default: google search for "snake game")')
    args = ap.parse_args()
    rows, cols = MAPS[args.map]

    io_ = PlaywrightIO()
    io_.open(args.url)
    try:
        input('\nIn the browser: click Play, then the gear icon -> pick PORTAL mode, the map you passed in --map, and the speed.\n'
              'Wait until the board shows the snake and 2 fruits, then press Enter here, and do not touch the browser... ')
        io_.locate([float(v) for v in args.box.split(',')] if args.box else None, rows, cols)
        vision = Vision(rows, cols)

        if args.calibrate:
            img = io_.grab()
            blue, fruits = vision.parse(img)
            img.save('calib_raw.png')
            vision.overlay(img, blue, fruits).save('calib_overlay.png')
            snake = sorted(c for c, n in blue.items() if n >= SNAKE_MIN)
            print(f'board image {img.size}, snake cells {len(snake)} (want 3 at the start), fruits {sorted(fruits)} (want 2)')
            print('look at calib_overlay.png: S = snake cells, F = fruit cells, grid should line up with the board')
            input('Press Enter to close the browser... ')
            return

        Bot(io_, rows, cols).run(args.seconds)
    finally:
        io_.close()


if __name__ == '__main__':
    main()