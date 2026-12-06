#import snake
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.game.snake import *

#priority queue for astar
import heapq
from collections import deque

#a* agent for portal mode
def manhattan(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1])

def in_bounds(env, x, y):
    return 0 <= x < env.rows and 0 <= y < env.cols

def flood_area(env, start, blocked):
    #number of cells reachable from start without touching blocked cells
    if start in blocked or not in_bounds(env, *start):
        return 0
    seen = {start}
    q = deque([start])
    while q:
        cx, cy = q.popleft()
        for dx, dy in DIRECTIONS.values():
            n = (cx + dx, cy + dy)
            if n not in seen and in_bounds(env, *n) and n not in blocked:
                seen.add(n)
                q.append(n)
    return len(seen)

def search(env, start, goal, other, body_idx, first_ok, tail_margin=0):
    #a* from start to goal, returns list of cells [first step ... goal] or None
    pq = [(manhattan(start, goal), 0, start)]
    best_g = {start: 0}
    parent = {}

    while pq:
        f, g, cur = heapq.heappop(pq)
        if g > best_g.get(cur, float('inf')):
            continue
        if cur == goal:
            path = [cur]
            while path[-1] in parent:
                path.append(parent[path[-1]])
            path.reverse()
            return path[1:]                      #drop start

        for direction, (dx, dy) in DIRECTIONS.items():
            if g == 0 and not first_ok(direction):
                continue
            n = (cur[0] + dx, cur[1] + dy)
            if not in_bounds(env, *n) or n == other:
                continue
            ng = g + 1
            idx = body_idx.get(n)                #0 = tail. still occupied when we arrive if idx >= ng
            if idx is not None and idx + tail_margin >= ng:
                continue
            if ng < best_g.get(n, float('inf')):
                best_g[n] = ng
                parent[n] = cur
                heapq.heappush(pq, (ng + manhattan(n, goal), ng, n))
    return None

def direction_to(a, b):
    d = (b[0] - a[0], b[1] - a[1])
    for name, vec in DIRECTIONS.items():
        if vec == d:
            return name

def astar_portal_agent(env, tail_margin=0, safe_exit=False, allow_reverse=True):
    #tail_margin=1 = never step into a cell the tail is only just leaving (safer when the state comes from a screen)
    #safe_exit=True = prefer fruits whose exit is safe even if the snake just keeps going straight for one tick
    #               (use when there is input lag, e.g. playing a real website)
    #allow_reverse=False = never plan the 180 that is legal right after a portal (a late key would turn into a crash)
    snake = env.gamesnake
    head = snake.head
    body = list(snake.past)                      #tail ... head
    body_idx = {c: i for i, c in enumerate(body)}
    cur_dir = snake.direction
    free_turn = getattr(env, 'just_teleported', False)

    def first_ok(direction):
        return (free_turn and allow_reverse) or direction != OPPOSITES.get(cur_dir)

    #1) paths to each fruit, safest/shortest first
    options = []
    for goal, twin in env.fruits.items():
        path = search(env, head, goal, twin, body_idx, first_ok, tail_margin)
        if path:
            options.append((len(path), goal, twin, path))
    options.sort(key=lambda o: o[0])

    def pick(require_exit):
        for k, goal, twin, path in options:
            #body after we eat: old body minus the tail cells that moved, plus the path we walked
            blocked = set(body[k:]) | set(path)          #the walked path incl. the eaten fruit's cell stays body
            free_cells = env.rows * env.cols - len(blocked)
            need = min(snake.size + 1, free_cells)
            if flood_area(env, twin, blocked) < need:
                continue
            if require_exit:
                last = path[-2] if k > 1 else head
                ex = (twin[0] + goal[0] - last[0], twin[1] + goal[1] - last[1])   #cell straight ahead of the exit
                if not in_bounds(env, *ex) or ex in blocked:
                    continue
                if flood_area(env, ex, blocked | {twin}) < need:
                    continue
            return direction_to(head, path[0])
        return None

    move = (safe_exit and pick(True)) or pick(False)
    if move:
        return move

    #2) no safe path to a fruit: take the move that keeps the most room
    best, best_key = None, None
    blocked = set(body) if tail_margin else set(body[1:])      #tail is about to move away
    for direction, (dx, dy) in DIRECTIONS.items():
        if not first_ok(direction):
            continue
        n = (head[0] + dx, head[1] + dy)
        if not in_bounds(env, *n) or n in blocked:
            continue
        area = flood_area(env, n, blocked | {head})
        near = min(manhattan(n, f) for f in env.fruits) if env.fruits else 0
        key = (area, -near)
        if best_key is None or key > best_key:
            best, best_key = direction, key
    if best:
        return best

    #3) nothing legal, any move (game is lost anyway)
    return cur_dir or 'right'