"""
training_page.py - the live training page (and the local server for the whole site)

run python training_page.py
starts a small local server (standard library only) and opens the site.
  /          the world record page (record_page.py)
  /training  the live game viewer where the agents play
Gamemodes: portal (default, Google snake portal rules) and classic (Env).
"""
from pathlib import Path
import sys
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

#record page
from record_page import RECORD_PAGE
import mimetypes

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

ASSETS = Path(__file__).resolve().parent / 'assets'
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

    def do_GET(self):
        url = urlparse(self.path)
        if url.path in ('/', '/index.html', '/record'):
            self.send(200, RECORD_PAGE, 'text/html; charset=utf-8')
        elif url.path == '/training':
            self.send(200, PAGE, 'text/html; charset=utf-8')
        elif url.path == '/api/agents':
            mode = parse_qs(url.query).get('mode', ['classic'])[0]
            self.send_json({'agents': list(agents_for(mode))})
        elif url.path.startswith('/assets/'):
            f = (ASSETS / url.path[len('/assets/'):]).resolve()
            if ASSETS.resolve() in f.parents and f.is_file():
                ctype = mimetypes.guess_type(f.name)[0] or 'application/octet-stream'
                self.send(200, f.read_bytes(), ctype)
            else:
                self.send(404, 'Not found', 'text/plain')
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


PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Snake</title>
<style>
  :root {
  /* Light Mode: Warm Alabaster + Sage Pop */
  --page: #f5f3ef;
  --panel: #ffffff;
  --ink: #222124;
  --ink-soft: #6b6870;
  --line: #e2dfd9;
  --tile-a: #ebe8e2;
  --tile-b: #e2dfd8;
  --snake: #6d9289;
  --snake-dark: #52736b;
  --dead: #9c99a1;
  --dead-dark: #74717a;
  --food: #d96b52;
  --leaf: #5e8279;
  --accent: #6d9289;
  --accent-ink: #ffffff;
  --overlay: rgba(24, 23, 26, 0.55);
  --veil: rgba(245, 243, 239, 0.5);
  color-scheme: light;
}

@media (prefers-color-scheme: dark) {
  :root {
    /* Dark Mode: Matte Charcoal + Sage Pop */
    --page: #141316;
    --panel: #1b1a1e;
    --ink: #f4f1de;
    --ink-soft: #9e9b95;
    --line: #2c2b30;
    --tile-a: #242327;
    --tile-b: #1d1c20;
    --snake: #84a59d;
    --snake-dark: #63827a;
    --dead: #6e6c73;
    --dead-dark: #4e4d52;
    --food: #e07a5f;
    --leaf: #73948c;
    --accent: #84a59d;
    --accent-ink: #141316;
    --overlay: rgba(12, 11, 14, 0.72);
    --veil: rgba(20, 19, 22, 0.7);
    color-scheme: dark;
  }
}
    .title-row { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; }
  a.button {
    font: inherit; border-radius: 10px; padding: 8px 16px; text-decoration: none;
    background: var(--accent); color: var(--accent-ink); font-weight: 600;
  }
  a.button:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }

  * { box-sizing: border-box; }
  html, body { min-height: 100%; }
  body {
    margin: 0; color: var(--ink); background: transparent;
    font-family: "Trebuchet MS", "Segoe UI", system-ui, -apple-system, sans-serif;
    display: flex; justify-content: center; padding: 16px;
  }
  .bg-video {
    position: fixed; inset: 0; width: 100%; height: 100%;
    object-fit: cover; z-index: 0; pointer-events: none;
  }
  .bg-veil {
    position: fixed; inset: 0; background: var(--veil);
    z-index: 1; pointer-events: none;
  }
  .app {
    position: relative; z-index: 2;
    width: 100%; max-width: 760px; display: flex; flex-direction: column; gap: 14px;
  }

  .scores { display: flex; gap: 10px; flex-wrap: wrap; }
  .chip {
    background: var(--panel); border: 1px solid var(--line); border-radius: 999px;
    padding: 6px 14px; font-size: 0.95rem; display: flex; gap: 8px; align-items: baseline;
  }
  .chip b { font-size: 1.15rem; font-variant-numeric: tabular-nums; }
  .chip span { color: var(--ink-soft); }
  .stage {
    position: relative; background: var(--panel); border: 1px solid var(--line);
    border-radius: 14px; padding: 10px; display: flex; justify-content: center;
  }
  .canvas-wrap { position: relative; line-height: 0; }
  canvas { border-radius: 8px; touch-action: none; display: block; }
  .overlay {
    position: absolute; inset: 0; background: var(--overlay); color: #fff;
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    gap: 10px; text-align: center; line-height: 1.35; border-radius: 8px; padding: 16px;
  }
  .overlay[hidden] { display: none; }
  .overlay h2 { margin: 0; font-size: 1.5rem; }
  .overlay p { margin: 0; max-width: 30ch; opacity: 0.92; }
  button {
    font: inherit; cursor: pointer; border-radius: 10px; border: 1px solid var(--line);
    background: var(--panel); color: var(--ink); padding: 8px 16px;
  }
  button.primary { background: var(--accent); color: var(--accent-ink); border-color: transparent; font-weight: 600; }
  button:focus-visible, select:focus-visible, input:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }
  .controls {
    background: var(--panel); border: 1px solid var(--line); border-radius: 14px;
    padding: 12px 14px; display: flex; flex-wrap: wrap; gap: 14px; align-items: end;
  }
  .field { display: flex; flex-direction: column; gap: 4px; font-size: 0.85rem; color: var(--ink-soft); }
  .field input, .field select {
    font: inherit; color: var(--ink); background: var(--page); border: 1px solid var(--line);
    border-radius: 8px; padding: 7px 9px; width: 130px;
  }
  .field.check { flex-direction: row; align-items: center; gap: 8px; padding-bottom: 9px; }
  .field.check input { width: auto; }
  .status { font-size: 0.85rem; color: var(--ink-soft); flex: 1 1 100%; margin: 0; }
  .status code { font-family: ui-monospace, Menlo, Consolas, monospace; color: var(--ink); }
  option:disabled { color: var(--ink-soft); opacity: 0.5; font-style: italic; }
  .hint { font-size: 0.85rem; color: var(--ink-soft); margin: 0; }
  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    flex-wrap: wrap;
    background: var(--panel);
    border: 1px solid var(--line);
    border-radius: 14px;
    padding: 10px 14px;
  }
  .title-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    width: 100%;
    gap: 12px;
    flex-wrap: wrap;
  }
  h1 {
    margin: 0;
    font-size: 1.45rem;
  }
  a.button {
    font: inherit;
    font-size: 0.9rem;
    border-radius: 10px;
    padding: 7px 14px;
    text-decoration: none;
    background: var(--accent);
    color: var(--accent-ink);
    font-weight: 600;
  }
</style>
</head>
<body>
<video class="bg-video" autoplay loop muted playsinline>
  <source src="/assets/train_bg.mp4" type="video/mp4">
</video>
<div class="bg-veil"></div>
<main class="app">
  <header>
    <div class="title-row">
  <h1>Snaking Ground</h1>
  <a class="button" href="/">Back to world record</a>
</div>
    <div class="scores">
      <div class="chip"><span>Score</span><b id="score">3</b></div>
      <div class="chip"><span>Time</span><b id="timer">0:00.0</b></div>
      <div class="chip"><span>Squares Traveled</span><b id="steps">0</b></div>
      <div class="chip"><span>Best</span><b id="best">0</b></div>
    </div>
  </header>

  <section class="stage" aria-label="Game board">
    <div class="canvas-wrap">
      <canvas id="board" aria-label="Snake board"></canvas>
      <div class="overlay" id="overlay">
        <h2 id="ov-title">Loading…</h2>
        <p id="ov-text"></p>
        <button class="primary" id="ov-btn">Start</button>
      </div>
    </div>
  </section>

  <section class="controls" aria-label="Settings">
    <label class="field">Gamemode
      <select id="gamemode">
        <option value="portal" selected>Portal</option>
        <option value="classic">Classic</option>
      </select>
    </label>
    <label class="field" id="map-field">Map
      <select id="map">
        <option value="standard" selected>Standard (17×15)</option>
        <option value="small">Small (10×9)</option>
        <option value="large">Large (24×21)</option>
      </select>
    </label>
    <label class="field">Mode
      <select id="mode">
        <option value="agent" selected>Agent plays</option>
        <option value="human">I play</option>
      </select>
    </label>
    <label class="field" id="agent-field">Agent
      <select id="agent"></select>
    </label>
    <label class="field" id="size-field">Grid size
      <input id="size" type="number" min="3" max="40" value="12">
    </label>
    <label class="field">Speed
      <select id="speed">
        <option value="179.55">Slow</option>
        <option value="135" selected>Normal</option>
        <option value="89.1">Fast</option>
        <option value="35">Training: very fast</option>
        <option value="12">Training: max</option>
      </select>
    </label>
    <label class="field check" id="auto-field"><input id="auto" type="checkbox" checked> Auto-restart</label>
    <button id="apply" class="primary">New game</button>
    <button id="pause">Pause</button>
    <p class="status" id="status" aria-live="polite"></p>
  </section>
</main>

<script>
(function () {
  const $ = id => document.getElementById(id);
  const canvas = $('board'), ctx = canvas.getContext('2d');
  const overlay = $('overlay'), ovTitle = $('ov-title'), ovText = $('ov-text'), ovBtn = $('ov-btn');
  const modeSel = $('mode'), agentSel = $('agent'), sizeIn = $('size'), speedSel = $('speed');
  const gamemodeSel = $('gamemode'), mapSel = $('map');
  const pauseBtn = $('pause'), autoIn = $('auto');

  const DIRS = { up: [0, -1], down: [0, 1], left: [-1, 0], right: [1, 0] };   // [dx, dy] on screen
  const RC   = { up: [-1, 0], down: [1, 0], left: [0, -1], right: [0, 1] };   // [drow, dcol] on the board
  const OPP = { up: 'down', down: 'up', left: 'right', right: 'left' };
  const PAIR = ['#e8483b', '#ffb020', '#9b5de5', '#00b4d8', '#f15bb5', '#2ec4b6'];   // each fruit pair shares one color

  const MAX_QUEUE = 2;        // buffered turns per tick
  const EARLY_TURN = false;   // true = a queued turn pulls the next tick forward (snappier, but no longer a fixed tick)
  const MIN_GAP = 0.4;        // only used when EARLY_TURN is on

  let st = null, prev = null, cell = 24, dpr = 1, phase = 'loading', timer = null, busy = false;
  let last = 'right', sentDir = 'right', gen = 0, queue = [];
  let lastSend = 0, lastArrival = 0, animStart = 0, animDur = 100, nextAt = 0;
  let fruitKey = '', fruitBorn = 0;
  let best = 0, games = 0, wins = 0, total = 0;
  let runElapsed = 0, runStamp = 0, timerText = '', agentsAvailable = true;
  const bg = document.createElement('canvas'), bgx = bg.getContext('2d');
  const C = {};

  const interval = () => Number(speedSel.value);
  const human = () => modeSel.value === 'human';
  const portal = () => gamemodeSel.value === 'portal';

  // run timer: counts only while the game is actually running (not while paused or after it ends)
  function fmtTime(ms) {
    const tenths = Math.floor(ms / 100), m = Math.floor(tenths / 600), s = Math.floor((tenths % 600) / 10);
    return `${m}:${String(s).padStart(2, '0')}.${tenths % 10}`;
  }
  const stopClock = () => { if (runStamp) { runElapsed += performance.now() - runStamp; runStamp = 0; } };
  const startClock = () => { if (!runStamp) runStamp = performance.now(); };
  function showClock() {
    const txt = fmtTime(runElapsed + (runStamp ? performance.now() - runStamp : 0));
    if (txt !== timerText) { timerText = txt; $('timer').textContent = txt; }
  }

  // each gamemode has its own agent list (portal has none yet, so the dropdown stays blank)
  async function loadAgents() {
    const r = await fetch('/api/agents?mode=' + gamemodeSel.value);
    const d = await r.json();
    agentsAvailable = d.agents.length > 0;
    const chosen = agentSel.value;               // rebuilding the list used to reset this to the first agent
    const LOCKED = ['Hamiltonian'];              // shown greyed out, can't be picked
    const label = a => a === 'Hamiltonian' ? 'Hamiltonian (too much to calc)' : a;
    agentSel.innerHTML = agentsAvailable
      ? d.agents.map(a => `<option value="${a}"${LOCKED.includes(a) ? ' disabled' : ''}>${label(a)}</option>`).join('')
      : '<option value="" selected disabled>—</option>';
    if (d.agents.includes(chosen) && !LOCKED.includes(chosen)) agentSel.value = chosen;
    agentSel.disabled = !agentsAvailable;
  }

  /* colors are read once (and on theme change), not every frame */
  const COLOR_NAMES = ['tile-a', 'tile-b', 'snake', 'snake-dark', 'dead', 'dead-dark', 'food', 'leaf'];
  function loadColors() {
    const cs = getComputedStyle(document.documentElement);
    COLOR_NAMES.forEach(n => { C[n] = cs.getPropertyValue('--' + n).trim(); });
    if (st) buildBg();
  }

  // best score is stored separately per gamemode (and per map in portal mode)
  const bestKey = () => 'snake-py-best-' + gamemodeSel.value + (portal() ? '-' + mapSel.value : '');
  function loadBest() {
    try { best = Number(localStorage.getItem(bestKey())) || 0; } catch (e) { best = 0; }
    $('best').textContent = best;
  }

  function syncFields() {
    $('map-field').style.display = portal() ? '' : 'none';
    $('size-field').style.display = portal() ? 'none' : '';   // portal uses the three real map sizes; grid size is classic only
    $('agent-field').style.display = human() ? 'none' : '';
    $('auto-field').style.display = human() ? 'none' : '';
  }

  async function api(path, body) {
    const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
    const data = await r.json();
    if (data.error) throw new Error(data.error);
    return data;
  }

  async function newGame() {
    stopLoop(); gen++;
    syncFields(); loadBest();
    runElapsed = 0; runStamp = 0; showClock();
    games = 0; wins = 0; total = 0;   // session stats are per gamemode
    const size = Math.max(3, Math.min(40, parseInt(sizeIn.value, 10) || 12));
    sizeIn.value = size;
    try {
      await loadAgents();
      st = await api('/api/new', { size, gamemode: gamemodeSel.value, map: mapSel.value });
    } catch (err) { return showOverlay('Can’t reach snake.py', String(err.message || err), 'Retry', newGame); }
    prev = null; queue = []; last = sentDir = st.last || 'right'; lastArrival = 0; nextAt = 0;
    pauseBtn.textContent = 'Pause';
    fit(); hud();
    if (!human() && !agentsAvailable) {
      phase = 'idle';
      return showOverlay('No agents for ' + gamemodeSel.value + ' mode yet', 'Switch Mode to “I play” to play it yourself.', 'I’ll play',
                         () => { modeSel.value = 'human'; newGame(); });
    }
    if (human()) {
      phase = 'ready';
      showOverlay('Ready?', 'Press an arrow key, WASD, or swipe to start.', 'Start', () => beginPlay());
    } else {
      beginPlay();
    }
  }

  // restart without resetting session stats (used for auto-restart between games)
  async function restartKeepStats() {
    const g = games, w = wins, t = total;
    await newGame();
    games = g; wins = w; total = t; hud();
  }

  function beginPlay() {
    phase = 'playing'; hideOverlay(); pauseBtn.textContent = 'Pause';
    lastArrival = 0; nextAt = 0; prev = null;
    startClock();
    stopLoop(); tick();
  }
  function stopLoop() { clearTimeout(timer); timer = null; }

  async function tick() {
    if (busy || phase !== 'playing') return;
    busy = true;
    const myGen = gen;
    const t0 = performance.now();
    if (!nextAt) nextAt = t0;
    lastSend = t0;
    const action = human() ? (queue.shift() || sentDir) : undefined;
    if (action) sentDir = action;          // track what was SENT, not what has come back yet
    let res;
    try {
      res = await api('/api/step', { mode: modeSel.value, agent: agentSel.value, action });
    } catch (err) {
      busy = false; phase = 'over'; stopClock();
      return showOverlay('Error in snake.py', String(err.message || err), 'New game', newGame);
    }
    busy = false;
    if (myGen !== gen) return;               // a new game started meanwhile

    // animation length = real time between steps, so motion never stalls or snaps
    const now = performance.now();
    const period = lastArrival ? Math.min(1000, Math.max(16, now - lastArrival)) : interval();
    animDur = lastArrival ? animDur * 0.6 + period * 0.4 : interval();
    lastArrival = now; animStart = now;
    prev = st; st = res; last = st.last;
    if (!queue.length) sentDir = st.last;    // resync in case the env ignored an illegal 180

    hud();
    if (!st.alive) return finish();

    // fixed tick: next step is exactly one interval after the previous one was due
    nextAt += interval();
    if (nextAt < now - interval()) nextAt = now;   // fell far behind (e.g. hidden tab): don't burst to catch up
    let delay = Math.max(0, nextAt - now);
    if (EARLY_TURN && human() && queue.length) delay = Math.min(delay, Math.max(0, interval() * MIN_GAP - (now - t0)));
    timer = setTimeout(tick, delay);
  }

  function finish() {
    phase = 'over'; stopClock(); showClock();
    const tm = fmtTime(runElapsed);
    games++; total += st.score;
    if (st.won) wins++;
    if (st.score > best) {
      best = st.score; $('best').textContent = best;
      try { localStorage.setItem(bestKey(), String(best)); } catch (e) {}
    }
    hud();
    if (st.won) showOverlay('You filled the board', `Final score ${st.score} in ${st.steps} steps, ${tm}.`, 'Play again', newGame);
    else if (st.cause === 'wall') showOverlay('Hit the wall', `Score ${st.score} in ${st.steps} steps, ${tm}.`, 'Try again', newGame);
    else showOverlay('Ran into itself', `Score ${st.score} in ${st.steps} steps, ${tm}.`, 'Try again', newGame);
    if (!human() && autoIn.checked) { const g = gen; setTimeout(() => { if (g === gen && phase === 'over') restartKeepStats(); }, 1100); }
  }

  function togglePause() {
    if (phase === 'playing') {
      phase = 'paused'; stopLoop(); stopClock(); pauseBtn.textContent = 'Resume';
      showOverlay('Paused', 'Press Space or Resume to continue.', 'Resume', togglePause);
    } else if (phase === 'paused') {
      beginPlay();
    }
  }

  /* ---------- drawing (board data comes from snake.py via the server) ---------- */
  function fit() {
    const stage = document.querySelector('.stage');
    const availW = Math.max(200, stage.clientWidth - 22);
    const availH = Math.max(200, window.innerHeight * 0.62);
    cell = Math.max(8, Math.floor(Math.min(availW / st.cols, availH / st.rows)));
    dpr = window.devicePixelRatio || 1;
    const w = cell * st.cols, h = cell * st.rows;
    canvas.style.width = w + 'px'; canvas.style.height = h + 'px';
    canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
    buildBg();
  }

  // checkerboard is drawn once into an offscreen canvas, then just blitted every frame
  function buildBg() {
    bg.width = canvas.width; bg.height = canvas.height;
    bgx.setTransform(dpr, 0, 0, dpr, 0, 0);
    for (let r = 0; r < st.rows; r++) for (let c = 0; c < st.cols; c++) {
      bgx.fillStyle = (r + c) % 2 ? C['tile-b'] : C['tile-a'];
      bgx.fillRect(c * cell, r * cell, cell, cell);
    }
  }

  const lerp = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
  const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);

  // build the snake as [row, col] points, with the head and tail partway between cells.
  // a null entry means "lift the pen" (used at portal jumps so no line is drawn across the board)
  function snakePoints(t, anim) {
    const s = st.snake, n = s.length;
    if (!anim) return s.map(p => [p[0], p[1]]);

    const p = prev.snake, m = p.length;
    const pH = p[m - 1], nH = s[n - 1];
    const d = RC[st.last] || RC.right;

    // head: slides forward. on a portal tick it slides into the fruit, then appears on its twin
    let headPts;
    if (st.teleported) {
      const A = [pH[0] + d[0], pH[1] + d[1]];
      headPts = t < 0.5 ? [lerp(pH, A, t * 2)] : [A, null, [nH[0], nH[1]]];
    } else {
      headPts = [lerp(pH, nH, t)];
    }
    if (n === 1) return headPts;

    // tail: slides toward the next cell (stays put when the snake just grew)
    const tail = dist(p[0], s[0]) <= 1.5 ? lerp(p[0], s[0], t) : [s[0][0], s[0][1]];
    const pts = [tail];
    for (let i = 0; i < n - 1; i++) pts.push([s[i][0], s[i][1]]);   // i=0 keeps the corner the tail slides toward
    return pts.concat(headPts);
  }

  function frame(now) {
    requestAnimationFrame(frame);
    showClock();
    if (!st) return;
    const playing = phase === 'playing' && prev;
    const t = playing ? Math.min(1, (now - animStart) / Math.max(animDur, 1)) : 1;
    const anim = !!playing && t < 1 && st.alive && prev.snake.length && prev.rows === st.rows &&
                 prev.cols === st.cols && prev.gamemode === st.gamemode && prev.steps + 1 === st.steps;

    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.drawImage(bg, 0, 0);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    drawFruits(now, anim, t);
    drawSnake(snakePoints(t, anim));
  }

  function drawFruits(now, anim, t) {
    let list = st.fruits || [], pairIdx = st.pair, fresh = true;
    // while the head is still sliding into the fruit, keep showing the pair that was eaten
    if (anim && st.teleported && t < 0.5 && prev) { list = prev.fruits || []; pairIdx = prev.pair; fresh = false; }
    const key = list.map(f => f.join(',')).join('|');
    if (fresh && key !== fruitKey) { fruitKey = key; fruitBorn = now; }
    const k = fresh ? Math.min(1, (now - fruitBorn) / 220) : 1;
    const pop = k < 1 ? 1 + 2.2 * Math.pow(k - 1, 3) + 1.2 * Math.pow(k - 1, 2) : 1;   // easeOutBack

    const isPortal = st.gamemode === 'portal';
    const col = isPortal ? PAIR[pairIdx % PAIR.length] : C['food'];
    list.forEach(([r, c], i) => {
      const cx = (c + 0.5) * cell, cy = (r + 0.5) * cell;
      if (isPortal) {
        // glow + spinning ring in the pair's color, so the two linked fruits clearly belong together
        ctx.globalAlpha = 0.28; ctx.fillStyle = col;
        ctx.beginPath(); ctx.arc(cx, cy, cell * 0.47 * pop, 0, Math.PI * 2); ctx.fill();
        ctx.globalAlpha = 1;
        ctx.strokeStyle = col; ctx.lineWidth = Math.max(1.5, cell * 0.07);
        ctx.setLineDash([cell * 0.16, cell * 0.1]);
        ctx.lineDashOffset = -now / 45 * (i ? -1 : 1);
        ctx.beginPath(); ctx.arc(cx, cy, cell * 0.43 * pop, 0, Math.PI * 2); ctx.stroke();
        ctx.setLineDash([]);
      }
      const ay = cy + cell * 0.04, rad = cell * 0.27 * pop;
      ctx.fillStyle = col;
      ctx.beginPath(); ctx.arc(cx, ay, rad, 0, Math.PI * 2); ctx.fill();
      ctx.globalAlpha = 0.35; ctx.fillStyle = '#fff';
      ctx.beginPath(); ctx.arc(cx - rad * 0.35, ay - rad * 0.35, rad * 0.28, 0, Math.PI * 2); ctx.fill();
      ctx.globalAlpha = 1;
      ctx.fillStyle = C['leaf'];
      ctx.beginPath(); ctx.ellipse(cx + rad * 0.35, ay - rad * 1.0, rad * 0.42, rad * 0.22, -0.5, 0, Math.PI * 2); ctx.fill();
    });
  }

  function drawSnake(pts) {
    if (!pts.length) return;
    const dead = !st.alive && !st.won;
    const body = C[dead ? 'dead' : 'snake'], dark = C[dead ? 'dead-dark' : 'snake-dark'];
    const px = p => [(p[1] + 0.5) * cell, (p[0] + 0.5) * cell];   // [row, col] -> [x, y] pixels

    ctx.lineCap = 'round'; ctx.lineJoin = 'round';
    ctx.strokeStyle = body; ctx.lineWidth = cell * 0.74;
    // split into runs so a teleport never draws a line across the board
    let run = [], headPt = null;
    const flush = () => {
      if (!run.length) return;
      ctx.beginPath();
      run.forEach((q, k) => { const [x, y] = px(q); k ? ctx.lineTo(x, y) : ctx.moveTo(x, y); });
      if (run.length === 1) { const [x, y] = px(run[0]); ctx.lineTo(x + 0.01, y); }
      ctx.stroke(); run = [];
    };
    pts.forEach(q => {
      if (q === null) { flush(); return; }
      if (run.length && dist(q, run[run.length - 1]) > 1.5) flush();
      run.push(q); headPt = q;
    });
    flush();

    const [hx, hy] = px(headPt), d = DIRS[st.last] || DIRS.right;
    ctx.fillStyle = dark;
    ctx.beginPath(); ctx.arc(hx, hy, cell * 0.4, 0, Math.PI * 2); ctx.fill();
    const ox = -d[1], oy = d[0];
    for (const side of [-1, 1]) {
      const ex = hx + d[0] * cell * 0.12 + ox * side * cell * 0.17;
      const ey = hy + d[1] * cell * 0.12 + oy * side * cell * 0.17;
      ctx.fillStyle = '#fff'; ctx.beginPath(); ctx.arc(ex, ey, cell * 0.11, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#111'; ctx.beginPath(); ctx.arc(ex + d[0] * cell * 0.04, ey + d[1] * cell * 0.04, cell * 0.055, 0, Math.PI * 2); ctx.fill();
    }
  }

  function hud() {
    if (!st) return;
    $('score').textContent = st.score;
    $('steps').textContent = st.steps;
    const head = st.snake.length ? st.snake[st.snake.length - 1] : null;
    const state = st.won ? 'won' : st.alive ? 'running' : 'over';
    const avg = games ? (total / games).toFixed(1) : '–';
    const fr = (st.fruits || []).map(f => `(${f[0]}, ${f[1]})`).join(' ↔ ') || 'none';
    $('status').innerHTML =
      `Mode <code>${st.gamemode}</code> · grid <code>${st.cols}×${st.rows}</code> · head <code>${head ? `(${head[0]}, ${head[1]})` : '–'}</code> · ` +
      `fruit <code>${fr}</code> · state <code>${state}</code> · ` +
      `session: <code>${games}</code> games, <code>${wins}</code> wins, avg score <code>${avg}</code>`;
  }

  let ovAction = null;
  function showOverlay(title, text, btn, action) {
    ovTitle.textContent = title; ovText.textContent = text; ovBtn.textContent = btn;
    ovAction = action || null; overlay.hidden = false;
  }
  const hideOverlay = () => { overlay.hidden = true; };
  ovBtn.addEventListener('click', () => ovAction && ovAction());

  /* ---------- input ---------- */
  // a 180° is normally illegal, but legal right as the head enters a portal fruit or just after it pops out
  function reverseOK() {
    if (!portal() || st.gamemode !== 'portal' || busy || queue.length) return false;
    if (st.teleported) return true;
    const h = st.snake[st.snake.length - 1], d = RC[sentDir];
    return (st.fruits || []).some(f => f[0] === h[0] + d[0] && f[1] === h[1] + d[1]);
  }

  // up to MAX_QUEUE turns are buffered, so fast "up, left" taps run on consecutive ticks
  function steer(dir) {
    if (!human() || phase === 'over' || phase === 'paused' || phase === 'loading') return;
    const ref = queue.length ? queue[queue.length - 1] : sentDir;
    if (dir === ref) return phase === 'ready' ? beginPlay() : undefined;
    if (st.score > 1 && dir === OPP[ref] && !reverseOK()) return;
    if (queue.length < MAX_QUEUE) queue.push(dir);
    if (phase === 'ready') return beginPlay();
    if (EARLY_TURN && phase === 'playing' && !busy) {
      const wait = Math.max(0, interval() * MIN_GAP - (performance.now() - lastSend));
      stopLoop();
      wait > 0 ? (timer = setTimeout(tick, wait)) : tick();
    }
  }
  const KEYS = { ArrowUp: 'up', ArrowDown: 'down', ArrowLeft: 'left', ArrowRight: 'right',
                 w: 'up', s: 'down', a: 'left', d: 'right', W: 'up', S: 'down', A: 'left', D: 'right' };
  window.addEventListener('keydown', e => {
    const tag = (e.target && e.target.tagName) || '';
    if (tag === 'INPUT' || tag === 'SELECT') return;
    if (KEYS[e.key]) { e.preventDefault(); steer(KEYS[e.key]); }
    else if (e.key === ' ') { e.preventDefault(); phase === 'over' ? newGame() : togglePause(); }
    else if (e.key === 'r' || e.key === 'R') newGame();
  });
  let touch = null;
  canvas.addEventListener('touchstart', e => { const t = e.changedTouches[0]; touch = { x: t.clientX, y: t.clientY }; }, { passive: true });
  canvas.addEventListener('touchmove', e => {
    if (!touch) return;
    const t = e.changedTouches[0], dx = t.clientX - touch.x, dy = t.clientY - touch.y;
    if (Math.max(Math.abs(dx), Math.abs(dy)) < 18) return;
    steer(Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? 'right' : 'left') : (dy > 0 ? 'down' : 'up'));
    touch = { x: t.clientX, y: t.clientY };
  }, { passive: true });

  $('apply').addEventListener('click', newGame);
  pauseBtn.addEventListener('click', () => (phase === 'playing' || phase === 'paused') && togglePause());
  // release focus after changing a dropdown, otherwise it swallows the arrow keys
  [modeSel, agentSel, sizeIn, gamemodeSel, mapSel].forEach(el => el.addEventListener('change', () => { el.blur(); newGame(); }));
  speedSel.addEventListener('change', () => speedSel.blur());
  window.addEventListener('resize', () => { if (st) fit(); });
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', loadColors);

  syncFields(); loadColors(); loadBest();
  requestAnimationFrame(frame);

  newGame();
})();
</script>
</body>
</html>
"""


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    server = None
    for p in range(port, port + 10):
        try:
            server = ThreadingHTTPServer(('127.0.0.1', p), Handler)
            port = p
            break
        except OSError:
            continue
    if server is None:
        raise SystemExit(f'No free port found starting at {port}.')
    url = f'http://127.0.0.1:{port}'
    print(f'Snake viewer running at {url}  (Ctrl+C to stop)')
    threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\nStopped.')


if __name__ == '__main__':
    main()