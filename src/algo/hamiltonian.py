#import snake 
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.game.snake import *

#safe random fallback
from src.algo.safe_random import safe_random_agent

#TODO: agent using cycles
 
def hamiltonian_agent(env):
    pass 


#finds hamiltonian cycle in env and returns path 
#better approach w/recursion that should work on even grids
def find_cycle_2(env):
    hx, hy = env.gamesnake.head
    path = []
    explored = {(hx, hy)}

    def backtrack(cx, cy):
        #see if cycle complete
        if len(path) == (env.rad ** 2) - 1:
            for direction, (dx, dy) in DIRECTIONS.items():
                if (cx + dx, cy + dy) == (hx, hy):
                    path.append(direction)
                    return True
                
                #all squared reach but start/end non-adj
                return False

        for direction, (dx, dy) in DIRECTIONS.items():
            nx, ny = (cx + dx, cy + dy)

            if 0 <= nx < env.rad and 0 <= ny < env.rad and (nx, ny) not in explored:

                #add to explored & path
                explored.add((nx, ny))
                path.append(direction)

                #recursive call:
                if backtrack(nx, ny):
                    return True

                path.pop()
                explored.remove((nx, ny))
        
        return False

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

def test_cycle(board_size, trials, cycle_finder):
    wins = 0
    for i in range(trials):
        env = Env(rad=board_size)
        env.setup()
        if cycle_finder(env):
            wins += 1

    losses = trials - wins
    win_percent = round((wins / trials * 100), 2)
    lose_percent = 100 - win_percent

    print(f"Win %: {win_percent}, Loss % {lose_percent}")

#basic test cases
game = Env(4)
game.setup()
print(next_move_in_cycle(game, game.gamesnake.head))
print(find_cycle(game))
print("-----------")
print(find_cycle_2(game))
print("-----------")
test_cycle(8, 300, find_cycle)
test_cycle(8, 300, find_cycle_2)