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

AGENTS = {
    'Safe random': safe_random_agent,
    'DFS': dfs_agent,
    'BFS': bfs_agent,
    'Greedy': greedy_agent,
    'A*': astar_agent,
    'Hamiltonian': hamiltonian_agent
}

#agents that can play portal mode - empty for now, add them here as you build them
PORTAL_AGENTS = {
    'A*': astar_portal_agent,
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

REDIRECTS = {               # short url -> real path (pages use relative links, so they must live under /web/)
    '/': '/web/record.html',
    '/index.html': '/web/record.html',
    '/record': '/web/record.html',
    '/training': '/web/training.html',
}
LOCK = threading.Lock()
GAME = {'env': None, 'last': 'right', 'gamemode': 'portal'}


def new_game(size, gamemode='portal', map_name='standard'):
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
        if url.path in REDIRECTS:
            self.send_response(302)
            self.send_header('Location', REDIRECTS[url.path])
            self.send_header('Content-Length', '0')
            self.end_headers()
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
                                            body.get('map', 'standard')))
                elif self.path == '/api/step':
                    self.send_json(do_step(body.get('mode', 'agent'),
                                           body.get('agent'), body.get('action')))
                else:
                    self.send(404, 'Not found', 'text/plain')
        except Exception as exc:     # surface agent/env errors in the terminal and the page
            print('Error:', repr(exc))
            self.send_json({'error': str(exc)}, 500)


def main():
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