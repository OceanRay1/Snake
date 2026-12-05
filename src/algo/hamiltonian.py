#import snake 
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.game.snake import *

#safe random fallback
from src.algo.safe_random import safe_random_agent

#path global so 1-time compute per board 
hamil_path = None

#agent that uses hamiltonian path (if exists) to guarantee win
def hamiltonian_agent(env):
    global hamil_path
    #1 time comman to see if hamiltonian path
    if not env.hamil_path:

        hamil_path = find_hamil(env)

        #if hamiltonian path doesn't exist
        if not hamil_path:
            return None
        
        env.hamil_path = True
    
    first_move = hamil_path[0]
    hamil_path.append(hamil_path.pop(0))
    return first_move

#finds hamiltonian cycle in env and returns path 
#better approach w/recursion that should work on even grids
def find_hamil(env):
    hx, hy = env.gamesnake.head
    path = []
    explored = {(hx, hy)}

    def backtrack(cx, cy):
        #see if cycle complete
        if len(path) == (env.rad ** 2) - len(env.gamesnake.past):
            for direction, (dx, dy) in DIRECTIONS.items():
                if (cx + dx, cy + dy) == (hx, hy):
                    path.append(direction)
                    return True
                
            #all squared reach but start/end non-adj
            return False

        for direction, (dx, dy) in DIRECTIONS.items():
            nx, ny = (cx + dx, cy + dy)

            if 0 <= nx < env.rad and 0 <= ny < env.rad and (nx, ny) not in explored and (nx, ny) not in env.gamesnake.past:

                #add to explored & path
                explored.add((nx, ny))
                path.append(direction)

                #recursive call:
                if backtrack(nx, ny):
                    return True

                path.pop()
                explored.remove((nx, ny))
        
        return False

    #return final path of complete hamiltonian cycle
    if backtrack(hx, hy):
        return path 

    return None

#finds hamiltonian cycle in env and returns path 
#basic approach of rand choice and no cut dead ends rn
def find_cycle(env):
    path = []
    hx, hy = env.gamesnake.head
    env.board[hx][hy] = 3

    while True:
        #check if board solved
        if not any(cell != 3 for row in env.board for cell in row):
            return path

        valid_moves = next_move_in_cycle(env, (hx, hy))

        if not valid_moves:
            break

        next_move, (nx, ny) = choice(valid_moves)
        hx, hy = nx, ny
        path.append(next_move)
        env.board[hx][hy] = 3

def next_move_in_cycle(env, current_position):
    next_moves = []

    for direction, (dx, dy) in DIRECTIONS.items():
        next_position = (current_position[0] + dx, current_position[1] + dy)
        if 0 <= next_position[0] < env.rad and 0 <= next_position[1] < env.rad:

            #explore if not alr in path
            if env.board[next_position[0]][next_position[1]] != 3:
                next_moves.append((direction, (next_position)))

    if next_moves:
        return next_moves
    else:
        return None
