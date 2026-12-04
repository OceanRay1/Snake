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
#basic approach of rand choice and no cut dead ends rn
def find_cycle(env):
    path = []
    hx, hy = env.gamesnake.head
    env.board[hx][hy] = 3

    step = 0

    while True:
        #check if board solved
        if not any(cell != 3 for row in env.board for cell in row):
            print("cycle found!")
            return path

        valid_moves = next_move_in_cycle(env, (hx, hy))

        if not valid_moves:
            print("no cycle not found")
            break

        next_move, (nx, ny) = choice(valid_moves)
        hx, hy = nx, ny
        path.append(next_move)
        env.board[hx][hy] = 3

        step += 1
        print(step)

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

def test_cycle(board_size, trials):
    wins = 0
    for i in range(trials):
        env = Env(rad=board_size)
        env.setup()
        if find_cycle(env):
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
test_cycle(4, 1000)