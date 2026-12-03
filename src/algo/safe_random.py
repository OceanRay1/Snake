#import snake 
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.game.snake import *

def safe_random_agent(env):
    hx, hy = env.gamesnake.head
    current_dir = env.gamesnake.direction
    valid_moves = []

    for direction, (dx, dy) in DIRECTIONS.items():
        if direction == OPPOSITES.get(current_dir):
            continue
        nx, ny = hx + dx, hy + dy
        if 0 <= nx < env.rad and 0 <= ny < env.rad and env.board[nx][ny] != 1:
            valid_moves.append(direction)

    #if trap w/no valid move pick any direction to end the game
    if valid_moves:
        return choice(valid_moves) 
    else: 
        return 'up'
