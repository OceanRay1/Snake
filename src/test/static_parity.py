"""
static_parity.py - checks that the static site's engine (src/visual/web/engine.js) plays exactly like server.py

Both sides get the same deterministic random stream (a 32-bit LCG standing in for Python's `random` and the
browser's Math.random), the same pace stats and the same scenario script. Every snapshot the page would receive
(board, snake, fruits, score, odds, target updates, finish) is compared field by field.

run:  python src/test/static_parity.py            (needs node on PATH)
      python src/test/static_parity.py --games 5 --steps 900
"""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import argparse
import json
import math
import random
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]
NODE_SIDE = Path(__file__).resolve().parent / 'static_parity.js'


class LCG(random.Random):
    """same stream as the JS side: random() = next 32-bit LCG state / 2**32, _randbelow(n) = floor(random() * n)"""
    def __init__(self, seed):
        super().__init__(0)
        self.state = seed & 0xFFFFFFFF

    def random(self):
        self.state = (self.state * 1664525 + 1013904223) % 4294967296
        return self.state / 4294967296

    def _randbelow(self, n):
        return int(self.random() * n)


SCENARIOS = [
    {'name': 'classic 12 Safe random', 'new': {'size': 12, 'gamemode': 'classic'}, 'mode': 'agent', 'agent': 'Safe random'},
    {'name': 'classic 12 DFS', 'new': {'size': 12, 'gamemode': 'classic'}, 'mode': 'agent', 'agent': 'DFS'},
    {'name': 'classic 12 BFS', 'new': {'size': 12, 'gamemode': 'classic'}, 'mode': 'agent', 'agent': 'BFS'},
    {'name': 'classic 12 Greedy', 'new': {'size': 12, 'gamemode': 'classic'}, 'mode': 'agent', 'agent': 'Greedy'},
    {'name': 'classic 12 A*', 'new': {'size': 12, 'gamemode': 'classic'}, 'mode': 'agent', 'agent': 'A*'},
    {'name': 'classic 5 A*', 'new': {'size': 5, 'gamemode': 'classic'}, 'mode': 'agent', 'agent': 'A*'},
    {'name': 'classic 12 human', 'new': {'size': 12, 'gamemode': 'classic'}, 'mode': 'human'},
    {'name': 'portal standard A* (target 30, changed to 27.5)', 'new': {'gamemode': 'portal', 'map': 'standard', 'target': 30},
     'mode': 'agent', 'agent': 'A*', 'retarget': [40, 27.5]},
    {'name': 'portal small A* (target 25)', 'new': {'gamemode': 'portal', 'map': 'small', 'target': 25}, 'mode': 'agent', 'agent': 'A*'},
    {'name': 'portal large A* (target 40)', 'new': {'gamemode': 'portal', 'map': 'large', 'target': 40}, 'mode': 'agent', 'agent': 'A*'},
    {'name': 'portal standard A*, no pace stats yet (prior)', 'new': {'gamemode': 'portal', 'map': 'standard', 'target': 30},
     'mode': 'agent', 'agent': 'A*', 'stats': {'durs': [], 'times': []}},
    {'name': 'portal standard A*, 12 pace samples (mixed)', 'new': {'gamemode': 'portal', 'map': 'standard', 'target': 32},
     'mode': 'agent', 'agent': 'A*', 'stats': 'first12'},
    {'name': 'portal standard human (portal 180s)', 'new': {'gamemode': 'portal', 'map': 'standard', 'target': None}, 'mode': 'human'},
]


def python_side(scenarios, seed, games, steps, stats):
    import src.game.snake as snake_mod
    import src.game.portal as portal_mod
    import src.algo.safe_random as safe_mod
    import src.speed_run.pacer as pacer_mod
    import src.visual.server as srv

    out = []
    for si, sc in enumerate(scenarios):
        rng = LCG(seed + si)
        snake_mod.randint = rng.randint
        portal_mod.choice = rng.choice
        safe_mod.choice = rng.choice
        pacer_mod.random = rng
        # the stats come from the same file the browser fetches, not from whatever best_runs/ holds right now
        sc_stats = scenario_stats(sc, stats)
        srv.load_pacer = lambda st=sc_stats: _load(srv, pacer_mod, st)
        keys = LCG(seed * 7 + si)  # human key presses, its own stream so it never shifts the game stream
        trace = []
        for _ in range(games):
            s = srv.new_game(sc['new'].get('size', 12), sc['new'].get('gamemode', 'portal'),
                             sc['new'].get('map', 'standard'), sc['new'].get('target'))
            trace.append(s)
            for i in range(steps):
                if sc.get('retarget') and i == sc['retarget'][0]:
                    trace.append(srv.set_target(sc['retarget'][1]))
                action = None
                if sc['mode'] == 'human':
                    action = ['up', 'down', 'left', 'right'][keys._randbelow(4)]
                s = srv.do_step(sc['mode'], sc.get('agent'), action)
                trace.append(s)
                if not s['alive'] or (s['run'] and s['run']['done']):
                    break
        out.append(trace)
    return out


def scenario_stats(sc, stats):
    s = sc.get('stats')
    if s == 'first12':
        return {'durs': stats.get('durs', [])[:12], 'times': []}
    return s if isinstance(s, dict) else stats


def _load(srv, pacer_mod, stats):
    p = pacer_mod.Pacer.__new__(pacer_mod.Pacer)
    p.target, p.keep, p.min_chance, p.streak = srv.GOAL, 3, srv.MIN_CHANCE, 0
    p.durs, p.times = list(stats.get('durs', [])), list(stats.get('times', []))
    srv.PACER = p
    pool = p.durs[-600:]
    srv.POOL_N = len(pool)
    srv.POOL_AVG = sum(pool) / len(pool) if pool else None


def diff(a, b, path=''):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k == 'error':      # message text differs on purpose (python names pacer.py, the site names stats.json)
                continue
            d = diff(a.get(k), b.get(k), f'{path}.{k}')
            if d:
                return d
        return None
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        for i, (x, y) in enumerate(zip(a, b)):
            d = diff(x, y, f'{path}[{i}]')
            if d:
                return d
        return None if len(a) == len(b) else f'{path}: length {len(a)} != {len(b)}'
    if isinstance(a, bool) or isinstance(b, bool):
        return None if a is b or a == b else f'{path}: {a!r} != {b!r}'
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return None if a == b or (math.isnan(a) and math.isnan(b)) else f'{path}: {a!r} != {b!r}'
    return None if a == b else f'{path}: {a!r} != {b!r}'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--seed', type=int, default=20261223)
    ap.add_argument('--games', type=int, default=3)
    ap.add_argument('--steps', type=int, default=700)
    ap.add_argument('--stats', default=str(ROOT / 'src' / 'visual' / 'web' / 'data' / 'stats.json'),
                    help='the published snapshot (falls back to best_runs/stats.json)')
    args = ap.parse_args()

    node = shutil.which('node')
    if not node:
        raise SystemExit('node is not on PATH: install Node.js to run the parity check')
    stats_path = Path(args.stats)
    if not stats_path.is_file():
        stats_path = ROOT / 'src' / 'speed_run' / 'best_runs' / 'stats.json'
    stats = json.loads(stats_path.read_text())

    py = python_side(SCENARIOS, args.seed, args.games, args.steps, stats)
    for sc in SCENARIOS:
        sc['stats_resolved'] = scenario_stats(sc, stats)
    job = {'scenarios': SCENARIOS, 'seed': args.seed, 'games': args.games, 'steps': args.steps, 'stats': stats}
    res = subprocess.run([node, str(NODE_SIDE)], input=json.dumps(job), capture_output=True, text=True, check=True)
    js = json.loads(res.stdout)

    failed = 0
    print(f'pace stats: {stats_path.relative_to(ROOT)} ({len(stats.get("durs", []))} apple times)')
    for sc, a, b in zip(SCENARIOS, py, js):
        d = diff(a, b) or (None if len(a) == len(b) else f'trace length {len(a)} != {len(b)}')
        last = a[-1]
        snaps = sum(1 for s in a if "score" in s)
        extra = ''
        runs = [s['run'] for s in a if 'score' in s and s.get('run') and s['run']['done']]
        if runs:
            extra = f', {len(runs)} finished run(s), e.g. {runs[0]["finish"]:.3f} s'
        status = 'OK  ' if not d else 'FAIL'
        failed += bool(d)
        print(f'{status} {sc["name"]:<48} {snaps:>5} snapshots, last score {last.get("score", "-")}{extra}'
              + (f'\n     first difference: {d}' if d else ''))
    total = sum(len(t) for t in py)
    print(f'\n{len(SCENARIOS) - failed}/{len(SCENARIOS)} scenarios identical ({total} snapshots compared)')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
