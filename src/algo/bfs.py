#import snake 
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.game.snake import *

#safe random fallback
from src.algo.safe_random import safe_random_agent

#bfs agent
def bfs_agent(env):
    hx, hy = env.gamesnake.head
    current_dir = env.gamesnake.direction
    explored = set()
    valid_locations = deque()

    #initial valid locations to explore from start pos
    for direction, (dx, dy) in DIRECTIONS.items():
        #prevent snake run into itself
        if direction == OPPOSITES.get(current_dir):
            continue
        sx, sy = hx + dx, hy + dy
        if 0 <= sx < env.rad and 0 <= sy < env.rad and env.board[sx][sy] != 1:
            valid_locations.append(((sx, sy), direction))
            explored.add((sx, sy))

    while valid_locations:
            curr_pos, first_move = valid_locations.popleft()
            cx, cy = curr_pos

            if env.board[cx][cy] == 2:
                return first_move
    
            for direction, (dx, dy) in DIRECTIONS.items():
                nx, ny = cx + dx, cy + dy
                if 0 <= nx < env.rad and 0 <= ny < env.rad and env.board[nx][ny] != 1:
                    if (nx, ny) not in explored:
                        explored.add((nx, ny))
                        valid_locations.append(((nx, ny), first_move))
    
    return safe_random_agent(env)