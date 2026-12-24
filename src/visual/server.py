import os
from pathlib import Path
import sys
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
import mimetypes

mimetypes.add_type('text/javascript', '.js')
mimetypes.add_type('video/mp4', '.mp4')

#import game & agents
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.game.snake import *
from src.game.portal import *     
from src.algo.safe_random import safe_random_agent
from src.algo.dfs import dfs_agent
from src.algo.bfs import bfs_agent
from src.algo.greedy import greedy_agent
from src.algo.astar import astar_agent
from src.algo.hamiltonian import hamiltonian_agent
from src.algo.portal_astar import astar_portal_agent

#the speed-run bot's own pieces: its agent and the Monte Carlo pace maths. optional, training still runs without them
try:
    from src.speed_run.bot import Bot as SpeedRunBot
except Exception as exc:
    SpeedRunBot = None
    print(f'[training] src/speed_run/bot.py not loaded ({exc!r}): A* uses the same settings but is not linked to the bot')
try:
    from src.speed_run.pacer import Pacer
except Exception as exc:
    Pacer = None
    print(f'[training] src/speed_run/pacer.py not loaded ({exc!r}): the chance readout is off (it needs pillow: pip install pillow)')

AGENTS = {
    'Safe random': safe_random_agent,
    'DFS': dfs_agent,
    'BFS': bfs_agent,
    'Greedy': greedy_agent,
    'A*': astar_agent,
    'Hamiltonian': hamiltonian_agent
}

#the agent the speed-run bot really plays with (bot.py builds it in Bot.__init__ and never touches the screen to do so).
#if bot.py can't be imported, fall back to the same settings by hand
def speedrun_agent():
    if SpeedRunBot is not None:
        try:
            agent = SpeedRunBot(None, 15, 17).agent
            print('[training] portal A* = the speed-run bot\'s agent (src/speed_run/bot.py)')
            return agent
        except Exception as exc:
            print(f'[training] could not read the bot\'s agent ({exc!r}), using its default settings instead')
    return lambda env: astar_portal_agent(env, tail_margin=1, safe_exit=True, allow_reverse=False)

#agents that can play portal mode - add more here as you build them
PORTAL_AGENTS = {
    'A*': speedrun_agent(),
}

def agents_for(gamemode):
    return PORTAL_AGENTS if gamemode == 'portal' else AGENTS


#portal map sizes as (rows, cols): standard 17 wide x 15 tall, small 10x9, large 24x21
PORTAL_MAPS = {
    'standard': (15, 17),
    'small': (9, 10),
    'large': (21, 24),
}

HERE = Path(__file__).resolve().parent
WEB = HERE / 'web'          # html / css / js
ASSETS = HERE / 'assets'    # images and videos

LOCK = threading.Lock()
GAME = {'env': None, 'last': 'right', 'gamemode': 'portal', 'run': None}

#---------- speed-run odds (portal + agent): the chance that this run reaches 25 apples under the target ----------
GOAL = 25                  #apples to race to, same as the speed-run bot's --target
BASE_SIZE = 3              #snake length at the start, so apples = size - 3
TICK = 0.135               #Normal Speed in Google Snake: one tile every 135 ms. pace stats were recorded at this speed,
                           #so game time = tiles x 0.135 whatever speed the viewer is set to
MIN_TARGET, MAX_TARGET, DEFAULT_TARGET = 25.0, 40.0, 30.0
RUN_EVERY = 3              #recompute the chance every 3 tiles (~0.4 s of game time, the bot re-checks every 0.4 s)
SIMS = 1000                #Monte Carlo runs per estimate (pacer default is 300, more = steadier number)
MIN_CHANCE = 0.03          #run.py --min-chance default: below this (after 4 apples) the bot restarts the run
STATS_DIR = HERE.parent / 'speed_run' / 'best_runs'   #same folder run.py saves stats.json in

PACER = None
POOL_N, POOL_AVG = 0, None


#(re)load the bot's pace stats. done at every new game, so runs the bot finishes meanwhile are picked up without a restart.
#only reads: training never writes stats.json
def load_pacer():
    global PACER, POOL_N, POOL_AVG
    if Pacer is None:
        return
    try:
        PACER = Pacer(str(STATS_DIR), keep=3, target=GOAL, min_chance=MIN_CHANCE)
        pool = PACER.durs[-600:]
        POOL_N = len(pool)
        POOL_AVG = sum(pool) / len(pool) if pool else None
    except Exception as exc:
        PACER = None
        print(f'[training] could not load pace stats from {STATS_DIR}: {exc!r}')


def clamp_target(value):
    try:
        v = float(value)
    except (TypeError, ValueError):
        v = DEFAULT_TARGET
    return round(max(MIN_TARGET, min(MAX_TARGET, v)), 1)


def fresh_run(target):
    return {'target': clamp_target(target), 'apple_steps': [], 'done': False, 'finish': None, 'beat': None,
            'chance': None, 'at_step': -99, 'at_apples': -1, 'at_target': None}


#note the tile count each time an apple is eaten; the 25th apple ends the run
def track_run(env):
    run = GAME['run']
    if run is None or run['done']:
        return
    apples = max(0, env.gamesnake.size - BASE_SIZE)
    while len(run['apple_steps']) < min(apples, GOAL):
        run['apple_steps'].append(env.count)
    if apples >= GOAL:
        run['done'] = True
        run['finish'] = run['apple_steps'][GOAL - 1] * TICK
        run['beat'] = run['finish'] < run['target']


def run_snapshot(env):
    run = GAME['run']
    if run is None:
        return None
    apples = max(0, env.gamesnake.size - BASE_SIZE)
    steps = env.count
    t = steps * TICK
    since = (steps - (run['apple_steps'][-1] if run['apple_steps'] else 0)) * TICK
    target = run['target']
    left = max(0, GOAL - apples)
    if run['done']:
        chance = 1.0 if run['beat'] else 0.0
    elif PACER is None:
        chance = None
    else:
        stale = (run['chance'] is None or apples != run['at_apples'] or target != run['at_target']
                 or steps - run['at_step'] >= RUN_EVERY)
        if stale:   #Pacer.chance(apples, time so far, time since the last apple, time to beat)
            run['chance'] = PACER.chance(apples, t, since, target, sims=SIMS)
            run['at_step'], run['at_apples'], run['at_target'] = steps, apples, target
        chance = run['chance']
    return {
        'goal': GOAL, 'target': target, 'apples': apples, 'left': left,
        'time': t, 'since': since, 'tick': TICK,
        'need': (target - t) / left if left and target > t else None,   #seconds per apple needed from here
        'avg': POOL_AVG, 'samples': POOL_N, 'sims': SIMS,
        'chance': chance, 'floor': MIN_CHANCE,
        'dump': bool(chance is not None and not run['done'] and 4 <= apples < GOAL and chance < MIN_CHANCE),
        'done': run['done'], 'beat': run['beat'], 'finish': run['finish'],
        'error': None if PACER is not None else 'chance needs src/speed_run/pacer.py (and pillow) to load',
    }


#the target can change while a run is going: the odds update on the spot, nothing restarts
def set_target(value):
    run, env = GAME['run'], GAME['env']
    if run is None or env is None:
        return {'run': None}
    run['target'] = clamp_target(value)
    run['at_target'] = None
    if run['done']:
        run['beat'] = run['finish'] < run['target']
    return {'run': run_snapshot(env)}


def new_game(size, gamemode='portal', map_name='standard', target=None):
    if gamemode == 'portal':
        rows, cols = PORTAL_MAPS.get(map_name, PORTAL_MAPS['standard'])   # the three real game sizes
        env = PortalEnv(rows=rows, cols=cols)
        print(f'[portal] {env.rows} rows x {env.cols} cols')
    else:
        gamemode = 'classic'
        size = max(3, min(40, int(size)))
        env = Env(rad=size)
    env.setup()
    GAME['env'] = env
    GAME['last'] = getattr(env.gamesnake, 'direction', None) or 'right'
    GAME['gamemode'] = gamemode
    load_pacer()
    GAME['run'] = fresh_run(target) if (gamemode == 'portal' and target is not None) else None
    return snapshot()


def snapshot():
    env = GAME['env']
    rows = getattr(env, 'rows', env.rad)
    cols = getattr(env, 'cols', env.rad)
    inside = lambda p: 0 <= p[0] < rows and 0 <= p[1] < cols
    # past is the snake body, tail first and head last
    body = [list(p) for p in env.gamesnake.past if inside(p)]
    head = env.gamesnake.head
    # make sure the (dead) head is drawn even if the env didn't append it
    if not env.gamestate and not env.gamewon and inside(head):
        if not body or body[-1] != list(head):
            body.append(list(head))
    fruits = [list(p) for p in getattr(env, 'fruits', {})]
    if not fruits:
        for r in range(rows):
            for c in range(cols):
                if env.board[r][c] == 2:
                    fruits.append([r, c])
    cause = None
    if not env.gamestate and not env.gamewon:
        cause = 'wall' if not inside(head) else 'self'
    return {
        'rows': rows,
        'cols': cols,
        'snake': body,
        'fruits': fruits,
        'pair': getattr(env, 'pair_id', 0),
        'teleported': bool(getattr(env, 'just_teleported', False)),
        'score': env.gamesnake.size,
        'steps': env.count,
        'alive': env.gamestate,
        'won': env.gamewon,
        'cause': cause,
        'last': GAME['last'],
        'gamemode': GAME['gamemode'],
        'run': run_snapshot(env),
    }


def do_step(mode, agent_name, action):
    env = GAME['env']
    if env is None:
        return new_game(12, GAME['gamemode'])
    if env.gamestate:
        if mode == 'agent':
            pool = agents_for(GAME['gamemode'])
            if not pool:
                raise ValueError(f"no agents available for {GAME['gamemode']} mode yet")
            fn = pool.get(agent_name) or next(iter(pool.values()))
            action = fn(env)
        if action not in DIRECTIONS:
            action = GAME['last']
        env.step(action)
        # the env may have ignored an illegal 180, so report the direction it really moved
        GAME['last'] = getattr(env.gamesnake, 'direction', None) or action
        track_run(env)
    return snapshot()


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'     # keep-alive: no new connection per step, much lower latency

    def log_message(self, *args):
        pass

    def send(self, code, body, ctype):
        data = body if isinstance(body, bytes) else body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, obj, code=200):
        self.send(code, json.dumps(obj), 'application/json')

    def send_file(self, base, rel):
        f = (base / rel).resolve()
        if base.resolve() in f.parents and f.is_file():
            ctype = mimetypes.guess_type(f.name)[0] or 'application/octet-stream'
            if ctype.startswith('text/') or ctype in ('application/javascript', 'application/json'):
                ctype += '; charset=utf-8'
            self.send(200, f.read_bytes(), ctype)
        else:
            self.send(404, 'Not found', 'text/plain')

    def do_GET(self):
        url = urlparse(self.path)
        if url.path in ('/health', '/ping'):
            self.send(200, 'ok', 'text/plain; charset=utf-8')
        elif url.path in ('/', '/index.html', '/record', '/record.html'):
            self.send_file(WEB, 'record.html')
        elif url.path in ('/training', '/training.html'):   #pages link with relative urls so the static build works too
            self.send_file(WEB, 'training.html')
        elif url.path.startswith('/web/'):
            self.send_file(WEB, url.path[len('/web/'):])
        elif url.path.startswith('/assets/'):
            self.send_file(ASSETS, url.path[len('/assets/'):])
        elif url.path == '/api/agents':
            mode = parse_qs(url.query).get('mode', ['classic'])[0]
            self.send_json({'agents': list(agents_for(mode))})
        else:
            self.send(404, 'Not found', 'text/plain')

    def do_POST(self):
        try:
            length = int(self.headers.get('Content-Length') or 0)
            body = json.loads(self.rfile.read(length) or b'{}')
            with LOCK:
                if self.path == '/api/new':
                    self.send_json(new_game(body.get('size', 12),
                                            body.get('gamemode', 'portal'),
                                            body.get('map', 'standard'),
                                            body.get('target')))
                elif self.path == '/api/target':
                    self.send_json(set_target(body.get('target')))
                elif self.path == '/api/step':
                    self.send_json(do_step(body.get('mode', 'agent'),
                                           body.get('agent'), body.get('action')))
                else:
                    self.send(404, 'Not found', 'text/plain')
        except Exception as exc:     # surface agent/env errors in the terminal and the page
            print('Error:', repr(exc))
            self.send_json({'error': str(exc)}, 500)


def main():
    load_pacer()
    if PACER is not None:
        print(f'[training] pace stats: {POOL_N} apple times from {STATS_DIR / "stats.json"}' if POOL_N
              else f'[training] no stats.json in {STATS_DIR}: odds use the bot\'s default pace guess until it has run')
    env_port = os.environ.get('PORT')
    if env_port:
        host = '0.0.0.0'
        port = int(env_port)
        server = ThreadingHTTPServer((host, port), Handler)
        print(f'Snake viewer listening on {host}:{port}')
    else:
        host = '127.0.0.1'
        start_port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
        server = None
        port = start_port
        for p in range(start_port, start_port + 10):
            try:
                server = ThreadingHTTPServer((host, p), Handler)
                port = p
                break
            except OSError:
                continue
        if server is None:
            raise SystemExit(f'No free port found starting at {start_port}.')
        url = f'http://{host}:{port}'
        print(f'Snake viewer running at {url}  (Ctrl+C to stop)')
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\nStopped.')


if __name__ == '__main__':
    main()
