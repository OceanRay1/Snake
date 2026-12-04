from pathlib import Path
import sys


sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

#import agents to test
from src.game.snake import Env
from src.algo.safe_random import safe_random_agent
from src.algo.dfs import dfs_agent
from src.algo.bfs import bfs_agent
from src.algo.greedy import greedy_agent
from src.algo.astar import astar_agent

#benchmarking test function
def test(board_size, trials, agent):
    wins = 0
    for i in range(trials):
        env = Env(rad=board_size)
        result = env.play(agent)
        if result['won']:
            wins += 1

    losses = trials - wins
    win_percent = round((wins / trials * 100), 2)
    lose_percent = 100 - win_percent

    print(f"Win %: {win_percent}, Loss % {lose_percent}")

test(4, 10000, greedy_agent)
test(4, 10000, safe_random_agent)
test(4, 10000, dfs_agent)
test(4, 10000, bfs_agent)
test(4, 10000, astar_agent)

