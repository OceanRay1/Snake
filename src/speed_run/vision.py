"""
vision.py - reads the board from a screenshot (snake cells, fruits, grid size, head via the eyes)
"""
#import snake
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from PIL import Image, ImageDraw

#how board is read
SAMPLES = (0.2, 0.5, 0.8)  #3x3 sample points per cell (snake)
FRUIT_SAMPLES = (0.3, 0.5, 0.7)  #tighter 3x3 for fruits
NEW_HEAD_MIN = 6  #blue samples to say head entered cell (snout alone only gives 3)
SNAKE_MIN = 3  #blue samples = snake cell (tail end is faint)
FRUIT_MIN = 2  #fruit colored samples = fruit


#pixel -> snake | bg | fruit | other (tune if --calibrate reads wrong)
def classify(px):
    r, g, b = px[0], px[1], px[2]
    mx, mn = max(r, g, b), min(r, g, b)
    d = mx - mn
    if b == mx and d >= 60 and mx >= 150 and -0.1 * d <= g - r <= 0.5 * d:
        return 'snake'  #snake blue (hue 212-240, purple/cyan stay fruit)
    if g > r + 15 and g > b + 60 and g > 150:
        return 'bg'  #light green tiles
    if d > 70:
        return 'fruit'  #strong color, not tile green or snake blue
    return 'other'  #white eye, pupil, grey...


class Vision:
    def __init__(self, rows, cols):
        self.rows, self.cols = rows, cols

    #biggest block of light green tiles = board, returns (l, t, r, b)
    @staticmethod
    def find_field(img, stride=2):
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
        cols = [0] * len(xs)  #2nd pass: only rows of the board
        for y in ys[ry[0]:ry[1]]:
            for xi, x in enumerate(xs):
                if classify(px[x, y]) == 'bg':
                    cols[xi] += 1
        rx = biggest_run(cols)
        if not rx:
            return None
        return (xs[rx[0]], ys[ry[0]], min(w, xs[rx[1] - 1] + stride), min(h, ys[ry[1] - 1] + stride))

    #rows/cols from the checkerboard (tile shades alternate each cell) -> (rows, cols)
    @staticmethod
    def detect_grid(img):
        w, h = img.size
        px = img.load()

        def cell_size(length, get):
            edges, prev = [], sum(get(0)[:3])
            for i in range(1, length):
                cur = sum(get(i)[:3])
                if abs(cur - prev) >= 8:  #tile shades differ ~20 in r+g+b
                    if not edges or i - edges[-1] > 4:
                        edges.append(i)
                prev = cur
            gaps = sorted(b - a for a, b in zip(edges, edges[1:]))
            return gaps[len(gaps) // 2] if len(gaps) >= 3 else None

        cw = cell_size(w, lambda x: px[x, min(h - 1, 4)])
        ch = cell_size(h, lambda y: px[min(w - 1, 4), y])
        if not cw or not ch:
            return None
        return max(2, round(h / ch)), max(2, round(w / cw))

    #start snake: horizontal row of blue cells (snout tints a 4th, take 3 leftmost)
    @staticmethod
    def start_snake(blue):
        cells = sorted(c for c, n in blue.items() if n >= SNAKE_MIN)
        if len({r for r, _ in cells}) != 1 or len(cells) not in (3, 4):
            return None
        return cells[:3]

    #white pixels in cell = eyes
    def white_count(self, img, cell):
        w, h = img.size
        cw, ch = w / self.cols, h / self.rows
        px = img.load()
        r, c = cell
        n = 0
        for y in range(int(r * ch), min(h, int((r + 1) * ch)), 2):
            for x in range(int(c * cw), min(w, int((c + 1) * cw)), 2):
                p = px[x, y]
                if p[0] > 235 and p[1] > 235 and p[2] > 235:
                    n += 1
        return n

    #head = snake cell w/ most white (eyes)
    def find_head(self, img, blue):
        w, h = img.size
        cw, ch = w / self.cols, h / self.rows
        px = img.load()
        best, best_n = None, 0
        for (r, c), nb in blue.items():
            if nb < 2:
                continue
            x0, y0 = int(c * cw), int(r * ch)
            n = 0
            for y in range(y0, min(h, int((r + 1) * ch)), 2):
                for x in range(x0, min(w, int((c + 1) * cw)), 2):
                    p = px[x, y]
                    if p[0] > 235 and p[1] > 235 and p[2] > 235:
                        n += 1
            if n > best_n:
                best, best_n = (r, c), n
        return best if best_n >= 6 else None

    #-> ({cell: blue samples}, [fruit cells])
    def parse(self, img):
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
