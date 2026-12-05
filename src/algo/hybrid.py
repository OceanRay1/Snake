#import snake 
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.game.snake import *

#safe random fallback
from src.algo.safe_random import safe_random_agent
from src.algo.astar import astar_agent
from src.algo.hamiltonian import hamiltonian_agent

#simple hybrid agent that uses astar early and hamiltonian later
def hybrid_agent(env):
    board_size = env.rad ** 2

    #phase 1 astar
    if env.gamesnake.size < board_size / 4:
        move = astar_agent(env)
        
        if move is not None:
            return move

    #phase 2 hamiltonian
    move = hamiltonian_agent(env)
    if move is not None:
        return move

    return safe_random_agent(env)
