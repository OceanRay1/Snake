from random import randint, choice
from collections import deque

#import snake 
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.game.snake import *

#snake game env for google snake PORTAL mode
class PortalEnv(Env):
    def __init__(self, rad=None, rows=None, cols=None):
        #PortalEnv() -> 15 rows x 17 cols | PortalEnv(rad=12) -> 12x12 | PortalEnv(rows=9, cols=10)
        if rows is None and cols is None:
            rows, cols = (rad, rad) if rad else (15, 17)
        elif rows is None:
            rows = cols
        elif cols is None:
            cols = rows
        if rows < 3 or cols < 5:
            raise ValueError('portal map needs at least 3 rows and 5 columns')
        super().__init__(max(rows, cols))      # rad = longest side (agents that only know rad still get a size)
        self.rows = rows
        self.cols = cols
        self.fruits = {}                       # {A: B, B: A}
        self.fruitlocations = []
        self.pair_id = 0                       # changes every spawn (viewer uses it for the pair color)
        self.just_teleported = False
        self.pending_exit = None               # buffered 180 turn waiting for the exit tick

    def setup(self):
        rows, cols = self.rows, self.cols
        mid = rows // 2
        base = 1 if cols >= 6 else 0
        start = [(mid, base + i) for i in range(3)]          # tail ... head, left side

        snake = Snake(start[-1])
        snake.past = deque(start)
        snake.size = 3
        snake.direction = 'right'
        self.gamesnake = snake

        self.board = [[0] * cols for _ in range(rows)]
        for (x, y) in start:
            self.board[x][y] = 1

        self.gamestate = True
        self.gamewon = False
        self.count = 0
        self.stepsincefruit = 0
        self.just_teleported = False
        self.pending_exit = None
        self.pair_id = 0
        self.fruits = {}

        #first pair on the right side
        right = [(x, y) for x in range(rows) for y in range(cols)
                        if y >= (2 * cols) // 3 and self.board[x][y] == 0]
        if len(right) < 2:
            right = [(x, y) for x in range(rows) for y in range(cols) if self.board[x][y] == 0]
        a = choice(right)
        right.remove(a)
        b = choice(right)
        self.place_pair(a, b)
        self.fruitstate = True

    def place_pair(self, a, b):
        self.fruits = {a: b, b: a}
        self.fruitlocations = [a, b]
        hx, hy = self.gamesnake.head
        self.fruitlocation = min((a, b), key=lambda p: abs(p[0] - hx) + abs(p[1] - hy))   # nearer one
        self.board[a[0]][a[1]] = 2
        self.board[b[0]][b[1]] = 2
        self.pair_id += 1
        self.stepsincefruit = 0

    def spawn_pair(self):
        #both fruits: empty cell, taxicab distance > 3 from the new head
        hx, hy = self.gamesnake.head
        cand = [(x, y) for x in range(self.rows) for y in range(self.cols)
                       if self.board[x][y] == 0 and abs(x - hx) + abs(y - hy) > 3]
        if len(cand) < 2:
            return False
        a = choice(cand)
        cand.remove(a)
        b = choice(cand)
        self.place_pair(a, b)
        return True

    def resolve_action(self, action):
        #real snake ignores a 180 (it would hit the neck) except right around a portal
        snake = self.gamesnake
        cur = snake.direction
        pending, self.pending_exit = self.pending_exit, None
        if cur is None or action not in DIRECTIONS:
            return cur or 'right'

        if self.just_teleported:
            #head just popped out of a portal: all 4 directions are legal
            if action == cur and pending:
                return pending            #no new input -> use the turn that was buffered while entering
            return action

        if OPPOSITES[action] == cur and snake.size > 1:
            dx, dy = DIRECTIONS[cur]
            nxt = (snake.head[0] + dx, snake.head[1] + dy)
            if nxt in self.fruits:
                self.pending_exit = action    #entering a portal this tick -> remember it for the exit
            return cur
        return action

    def step(self, action):
        if not self.gamestate:
            return

        snake = self.gamesnake
        action = self.resolve_action(action)
        self.just_teleported = False
        self.count += 1
        snake.move(action)
        x, y = snake.head

        #wall
        if not (0 <= x < self.rows and 0 <= y < self.cols):
            self.gamestate = False
            return

        cell = self.board[x][y]

        #fruit: jump to the partner, grow by 1, both fruits vanish, new pair spawns
        if cell == 2:
            bx, by = self.fruits[(x, y)]
            for (fx, fy) in self.fruits:
                self.board[fx][fy] = 0
            self.fruits = {}
            #the head slides into A (that cell becomes a body segment, like in the real game) and pops out at B.
            #the body then follows through both cells. net effect: the snake grows by 1.
            snake.past.append((x, y))
            self.board[x][y] = 1
            snake.head = (bx, by)
            snake.past.append((bx, by))
            self.board[bx][by] = 1
            snake.size += 1
            while len(snake.past) > snake.size:
                a, b = snake.past.popleft()
                self.board[a][b] = 0
            self.just_teleported = True

            if snake.size >= self.rows * self.cols or not self.spawn_pair():
                self.gamewon = True
                self.gamestate = False
                return self.count
            self.fruitstate = True
            return

        #body (the tail square is safe if the tail is about to move away)
        if cell == 1:
            if not (snake.past[0] == (x, y) and len(snake.past) >= snake.size):
                self.gamestate = False
                return

        snake.past.append((x, y))
        while len(snake.past) > snake.size:
            a, b = snake.past.popleft()
            self.board[a][b] = 0
        self.board[x][y] = 1