#import snake 
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.game.snake import *

#safe random fallback
from src.algo.safe_random import safe_random_agent
from src.algo.greedy import get_manhattan

#priority queue for astar
import heapq

#astar agent w/greedy heuristic
def astar_agent(env):
    hx, hy = env.gamesnake.head
    fx, fy = env.fruitlocation
    current_dir = env.gamesnake.direction

    #priority queue items: 
    pq = []
    best_g = {}

    for direction, (dx, dy) in DIRECTIONS.items():
        if direction == OPPOSITES.get(current_dir):
            continue

        #initial priority direc
        sx, sy = hx + dx, hy + dy
        if 0 <= sx < env.rad and 0 <= sy < env.rad and env.board[sx][sy] != 1:

            #step cost
            g = 1
            #heuristic cost
            h = get_manhattan(env, (sx, sy))

            heapq.heappush(pq, (g + h, g, (sx, sy), direction))
            best_g[(sx, sy)] = g

    #explore pq in order of score
    while pq:
        f, g, (cx, cy), first_move = heapq.heappop(pq)

        if env.board[cx][cy] == 2:
            return first_move

        for direction, (dx, dy) in DIRECTIONS.items():
            nx, ny = cx + dx, cy + dy
            if 0 <= nx < env.rad and 0 <= ny < env.rad and env.board[nx][ny] != 1:
                new_g = g + 1
                if (nx, ny) not in best_g or new_g < best_g[(nx, ny)]:
                    best_g[(nx, ny)] = new_g
                    h = get_manhattan(env, (nx, ny))
                    heapq.heappush(pq, (new_g + h, new_g, (nx, ny), first_move))

    return safe_random_agent(env)