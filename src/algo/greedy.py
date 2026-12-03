#import snake 
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.game.snake import *

#safe random fallback
from src.algo.safe_random import safe_random_agent

#takes get manhattan distance individual
def get_manhattan(env, pos):
    fx, fy = env.fruitlocation
    return abs(fx - pos[0]) + abs(fy - pos[1])

#sort manhattan
def manhattan_dist(env, locations):
    return sorted(locations, key=lambda loc: get_manhattan(env, loc[0]))

#1-move greedy
def greedy_agent(env):
    hx, hy = env.gamesnake.head
    moves = []

    for directions, (dx, dy) in  DIRECTIONS.items():
        newx, newy = hx + dx, hy + dy
        if (newx, newy) not in env.gamesnake.past:
            if 0 <= newx < env.rad and 0 <= newy < env.rad:
                moves.append(((newx, newy), directions))

    moves = manhattan_dist(env, moves)

    if len(moves) > 0:
        (dx, dy), directions = moves[0]
        return directions
    
    return safe_random_agent(env)
    

    

    
