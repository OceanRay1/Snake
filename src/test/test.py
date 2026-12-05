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
from src.algo.hamiltonian import hamiltonian_agent
from src.algo.hybrid import hybrid_agent

#benchmarking test function
def test(board_size, trials, agent):
    wins = 0
    avg_win_steps = 0
    fastest = None
    for i in range(trials):
        env = Env(rad=board_size)
        result = env.play(agent)

        if result['won']:
            wins += 1
            avg_win_steps += result['steps']

            if not fastest:
                fastest = result['steps']

            elif result['steps'] < fastest:
                fastest = result['steps']

    losses = trials - wins
    win_percent = round((wins / trials * 100), 2)
    lose_percent = round((100 - win_percent), 2)
    avg_win_steps = round((avg_win_steps / wins), 2)

    print(f"Agent: {agent} Win %: {win_percent}, Loss % {lose_percent}, Average Win Steps {avg_win_steps}, Fastest Run {fastest}")

test(4, 1000, greedy_agent)
test(4, 1000, safe_random_agent)
test(4, 1000, dfs_agent)
test(4, 1000, bfs_agent)
test(4, 1000, astar_agent)
test(4, 1000, hamiltonian_agent)
test(4, 1000, hybrid_agent)
