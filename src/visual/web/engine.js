/* engine.js - the whole training backend in the browser, so the site can be hosted as static files.
 *
 * A line-for-line port of:
 *   src/game/snake.py, src/game/portal.py            (Env, PortalEnv)
 *   src/algo/*.py                                    (Safe random, DFS, BFS, Greedy, A*, Hamiltonian, portal A*)
 *   src/speed_run/pacer.py  Pacer.chance             (Monte Carlo pace odds, incl. Python's gammavariate)
 *   src/visual/server.py    new_game / do_step / set_target / snapshot / run tracking
 *
 * createEngine() returns an object with the same three calls the page used to POST to server.py
 * (new, step, target) plus agents(mode); every return value has exactly the JSON shape server.py sends.
 * Keep this file in step with the Python when either side changes: src/test/static_parity.py checks it.
 *
 * Works in the browser (window.SnakeEngine) and in Node (module.exports) for the parity test.
 */
(function (root) {
  'use strict';

  /* ---------------- randomness: one stream, swappable for the parity test ---------------- */
  const mathRng = { random: () => Math.random() };
  // Python's random.choice / randint / _randbelow, driven by rng.random()
  const below = (rng, n) => Math.floor(rng.random() * n);
  const choice = (rng, seq) => { if (!seq.length) throw new Error('Cannot choose from an empty sequence'); return seq[below(rng, seq.length)]; };
  const randint = (rng, a, b) => a + below(rng, b - a + 1);

  // CPython random.gammavariate, alpha > 1 branch (R.C.H. Cheng), so the pacer prior is the same distribution
  const LOG4 = Math.log(4.0), SG_MAGICCONST = 1.0 + Math.log(4.5);
  function gammavariate(rng, alpha, beta) {
    const ainv = Math.sqrt(2.0 * alpha - 1.0), bbb = alpha - LOG4, ccc = alpha + ainv;
    for (;;) {
      const u1 = rng.random();
      if (!(1e-7 < u1 && u1 < 0.9999999)) continue;
      const u2 = 1.0 - rng.random();
      const v = Math.log(u1 / (1.0 - u1)) / ainv;
      const x = alpha * Math.exp(v);
      const z = u1 * u1 * u2;
      const r = bbb + ccc * v - x;
      if (r + SG_MAGICCONST - 4.5 * z >= 0.0 || r >= Math.log(z)) return x * beta;
    }
  }

  /* ---------------- shared bits (src/game/snake.py) ---------------- */
  // dict order matters (agents iterate it): up, down, left, right
  const DIRECTIONS = [['up', [-1, 0]], ['down', [1, 0]], ['left', [0, -1]], ['right', [0, 1]]];
  const DIR = Object.fromEntries(DIRECTIONS);
  const isDir = a => typeof a === 'string' && Object.prototype.hasOwnProperty.call(DIR, a);
  const OPPOSITES = { up: 'down', down: 'up', left: 'right', right: 'left' };
  const K = (x, y) => x * 4096 + y;            // cell key (coords are small; negatives only off-board)
  const eq = (a, b) => a[0] === b[0] && a[1] === b[1];

  // python tuple ordering, for heapq parity
  function cmp(a, b) {
    if (Array.isArray(a)) {
      const n = Math.min(a.length, b.length);
      for (let i = 0; i < n; i++) { const c = cmp(a[i], b[i]); if (c) return c; }
      return a.length - b.length;
    }
    return a < b ? -1 : a > b ? 1 : 0;
  }
  // heapq.heappush / heappop
  function heappush(h, item) {
    h.push(item);
    let pos = h.length - 1;
    while (pos > 0) {
      const parent = (pos - 1) >> 1;
      if (cmp(item, h[parent]) < 0) { h[pos] = h[parent]; pos = parent; } else break;
    }
    h[pos] = item;
  }
  function heappop(h) {
    const last = h.pop();
    if (!h.length) return last;
    const ret = h[0];
    // CPython _siftup: walk the smaller child down to a leaf, then _siftdown
    const end = h.length;
    let pos = 0, child = 1;
    h[0] = last;
    const newitem = last;
    while (child < end) {
      const right = child + 1;
      if (right < end && !(cmp(h[child], h[right]) < 0)) child = right;
      h[pos] = h[child]; pos = child; child = 2 * pos + 1;
    }
    h[pos] = newitem;
    while (pos > 0) {
      const parent = (pos - 1) >> 1;
      if (cmp(newitem, h[parent]) < 0) { h[pos] = h[parent]; pos = parent; } else break;
    }
    h[pos] = newitem;
    return ret;
  }

  class Snake {
    constructor(head) { this.size = 1; this.head = head; this.past = [head]; this.direction = null; }
    move(direction) {
      this.direction = direction;
      const [dx, dy] = DIR[direction];
      this.head = [this.head[0] + dx, this.head[1] + dy];
    }
  }

  /* ---------------- classic (src/game/snake.py Env) ---------------- */
  class Env {
    constructor(rad, rng) {
      this.rng = rng || mathRng;
      this.rad = rad;
      this.board = null;
      this.gamestate = true;
      this.gamesnake = new Snake([Math.floor(rad / 2), Math.floor(rad / 2)]);
      this.count = 0;
      this.fruitstate = false;
      this.fruitlocation = null;
      this.gamewon = false;
      this.stepsincefruit = 0;
      this.hamil_path = false;
    }
    setup() {
      this.board = [];
      for (let r = 0; r < this.rad; r++) this.board.push(new Array(this.rad).fill(0));
      const mid = Math.floor(this.rad / 2), base = this.rad >= 6 ? 1 : 0;
      const start = [0, 1, 2].map(i => [mid, base + i]);
      this.gamesnake.head = start[2];
      this.gamesnake.past = start.slice();
      this.gamesnake.size = 3;
      this.gamesnake.direction = 'right';
      for (const [x, y] of start) this.board[x][y] = 1;
      this.gamestate = true; this.gamewon = false; this.count = 0; this.stepsincefruit = 0;
      this.fruit();
      this.fruitstate = true;
    }
    step(action) {
      if (!this.gamestate) return;
      this.count += 1;
      this.gamesnake.move(action);
      const [x, y] = this.gamesnake.head;
      this.gamesnake.past.push([x, y]);
      if (x >= 0 && x < this.rad && y >= 0 && y < this.rad) {
        if (this.board[x][y] !== 1) {
          if (this.board[x][y] === 2) {
            this.gamesnake.size += 1;
            this.fruitstate = false;
          } else {
            const [a, b] = this.gamesnake.past.shift();
            this.board[a][b] = 0;
          }
          this.board[x][y] = 1;
        } else this.gamestate = false;
      } else this.gamestate = false;
      if (this.gamesnake.size === this.rad * this.rad) {
        this.gamewon = true; this.gamestate = false;
        return this.count;
      }
      if (!this.fruitstate) { this.fruit(); this.fruitstate = true; }
    }
    fruit() {
      let fx = randint(this.rng, 0, this.rad - 1), fy = randint(this.rng, 0, this.rad - 1);
      while (this.board[fx][fy] === 1) { fx = randint(this.rng, 0, this.rad - 1); fy = randint(this.rng, 0, this.rad - 1); }
      this.stepsincefruit = 0;
      this.fruitlocation = [fx, fy];
      this.board[fx][fy] = 2;
    }
  }

  /* ---------------- portal mode (src/game/portal.py PortalEnv) ---------------- */
  class PortalEnv extends Env {
    constructor(rows, cols, rng) {
      if (rows < 3 || cols < 5) throw new Error('portal map needs at least 3 rows and 5 columns');
      super(Math.max(rows, cols), rng);
      this.rows = rows; this.cols = cols;
      this.fruits = [];            // [[A, B], [B, A]]: python dict {A: B, B: A} in insertion order
      this.fruitlocations = [];
      this.pair_id = 0;
      this.just_teleported = false;
      this.pending_exit = null;
    }
    twinOf(p) { for (const [k, v] of this.fruits) if (eq(k, p)) return v; return null; }
    isFruit(p) { return this.twinOf(p) !== null; }
    setup() {
      const rows = this.rows, cols = this.cols, mid = Math.floor(rows / 2), base = cols >= 6 ? 1 : 0;
      const start = [0, 1, 2].map(i => [mid, base + i]);
      const snake = new Snake(start[2]);
      snake.past = start.slice(); snake.size = 3; snake.direction = 'right';
      this.gamesnake = snake;
      this.board = [];
      for (let r = 0; r < rows; r++) this.board.push(new Array(cols).fill(0));
      for (const [x, y] of start) this.board[x][y] = 1;
      this.gamestate = true; this.gamewon = false; this.count = 0; this.stepsincefruit = 0;
      this.just_teleported = false; this.pending_exit = null; this.pair_id = 0; this.fruits = [];

      let right = [];
      for (let x = 0; x < rows; x++) for (let y = 0; y < cols; y++)
        if (y >= Math.floor((2 * cols) / 3) && this.board[x][y] === 0) right.push([x, y]);
      if (right.length < 2) {
        right = [];
        for (let x = 0; x < rows; x++) for (let y = 0; y < cols; y++) if (this.board[x][y] === 0) right.push([x, y]);
      }
      const a = choice(this.rng, right);
      right.splice(right.indexOf(a), 1);
      const b = choice(this.rng, right);
      this.place_pair(a, b);
      this.fruitstate = true;
    }
    place_pair(a, b) {
      this.fruits = [[a, b], [b, a]];
      this.fruitlocations = [a, b];
      const [hx, hy] = this.gamesnake.head;
      const da = Math.abs(a[0] - hx) + Math.abs(a[1] - hy), db = Math.abs(b[0] - hx) + Math.abs(b[1] - hy);
      this.fruitlocation = db < da ? b : a;               // python min(): first one wins a tie
      this.board[a[0]][a[1]] = 2;
      this.board[b[0]][b[1]] = 2;
      this.pair_id += 1;
      this.stepsincefruit = 0;
    }
    spawn_pair() {
      const [hx, hy] = this.gamesnake.head;
      const cand = [];
      for (let x = 0; x < this.rows; x++) for (let y = 0; y < this.cols; y++)
        if (this.board[x][y] === 0 && Math.abs(x - hx) + Math.abs(y - hy) > 3) cand.push([x, y]);
      if (cand.length < 2) return false;
      const a = choice(this.rng, cand);
      cand.splice(cand.indexOf(a), 1);
      const b = choice(this.rng, cand);
      this.place_pair(a, b);
      return true;
    }
    resolve_action(action) {
      const snake = this.gamesnake, cur = snake.direction;
      const pending = this.pending_exit;
      this.pending_exit = null;
      if (cur === null || !isDir(action)) return cur || 'right';
      if (this.just_teleported) {
        if (action === cur && pending) return pending;
        return action;
      }
      if (OPPOSITES[action] === cur && snake.size > 1) {
        const [dx, dy] = DIR[cur];
        const nxt = [snake.head[0] + dx, snake.head[1] + dy];
        if (this.isFruit(nxt)) this.pending_exit = action;
        return cur;
      }
      return action;
    }
    step(action) {
      if (!this.gamestate) return;
      const snake = this.gamesnake;
      action = this.resolve_action(action);
      this.just_teleported = false;
      this.count += 1;
      snake.move(action);
      const [x, y] = snake.head;
      if (!(x >= 0 && x < this.rows && y >= 0 && y < this.cols)) { this.gamestate = false; return; }
      const cell = this.board[x][y];

      if (cell === 2) {
        const [bx, by] = this.twinOf([x, y]);
        for (const [[fx, fy]] of this.fruits) this.board[fx][fy] = 0;
        this.fruits = [];
        snake.past.push([x, y]);
        this.board[x][y] = 1;
        snake.head = [bx, by];
        snake.past.push([bx, by]);
        this.board[bx][by] = 1;
        snake.size += 1;
        while (snake.past.length > snake.size) { const [a, b] = snake.past.shift(); this.board[a][b] = 0; }
        this.just_teleported = true;
        if (snake.size >= this.rows * this.cols || !this.spawn_pair()) {
          this.gamewon = true; this.gamestate = false;
          return this.count;
        }
        this.fruitstate = true;
        return;
      }
      if (cell === 1) {
        if (!(eq(snake.past[0], [x, y]) && snake.past.length >= snake.size)) { this.gamestate = false; return; }
      }
      snake.past.push([x, y]);
      while (snake.past.length > snake.size) { const [a, b] = snake.past.shift(); this.board[a][b] = 0; }
      this.board[x][y] = 1;
    }
  }

  /* ---------------- classic agents (src/algo/*.py) ---------------- */
  const inRad = (env, x, y) => x >= 0 && x < env.rad && y >= 0 && y < env.rad;
  const open = (env, x, y) => inRad(env, x, y) && env.board[x][y] !== 1;

  function safe_random_agent(env) {
    const [hx, hy] = env.gamesnake.head, cur = env.gamesnake.direction;
    const valid = [];
    for (const [d, [dx, dy]] of DIRECTIONS) {
      if (d === OPPOSITES[cur]) continue;
      if (open(env, hx + dx, hy + dy)) valid.push(d);
    }
    return valid.length ? choice(env.rng, valid) : 'up';
  }

  function graph_agent(env, lifo) {           // dfs (stack) and bfs (queue) share everything else
    const [hx, hy] = env.gamesnake.head, cur = env.gamesnake.direction;
    const explored = new Set(), list = [];
    for (const [d, [dx, dy]] of DIRECTIONS) {
      if (d === OPPOSITES[cur]) continue;
      const sx = hx + dx, sy = hy + dy;
      if (open(env, sx, sy)) { list.push([[sx, sy], d]); explored.add(K(sx, sy)); }
    }
    let qi = 0;
    while (lifo ? list.length : qi < list.length) {
      const [[cx, cy], first] = lifo ? list.pop() : list[qi++];
      if (env.board[cx][cy] === 2) return first;
      for (const [, [dx, dy]] of DIRECTIONS) {
        const nx = cx + dx, ny = cy + dy;
        if (open(env, nx, ny) && !explored.has(K(nx, ny))) { explored.add(K(nx, ny)); list.push([[nx, ny], first]); }
      }
    }
    return safe_random_agent(env);
  }
  const dfs_agent = env => graph_agent(env, true);
  const bfs_agent = env => graph_agent(env, false);

  const get_manhattan = (env, p) => Math.abs(env.fruitlocation[0] - p[0]) + Math.abs(env.fruitlocation[1] - p[1]);

  function greedy_agent(env) {
    const [hx, hy] = env.gamesnake.head;
    const past = new Set(env.gamesnake.past.map(p => K(p[0], p[1])));
    let moves = [];
    for (const [d, [dx, dy]] of DIRECTIONS) {
      const nx = hx + dx, ny = hy + dy;
      if (!past.has(K(nx, ny)) && inRad(env, nx, ny)) moves.push([[nx, ny], d]);
    }
    moves = moves.map((m, i) => [get_manhattan(env, m[0]), i, m]).sort((a, b) => a[0] - b[0] || a[1] - b[1]).map(m => m[2]);
    return moves.length ? moves[0][1] : safe_random_agent(env);
  }

  function astar_agent(env) {
    const [hx, hy] = env.gamesnake.head, cur = env.gamesnake.direction;
    const pq = [], best_g = new Map();
    for (const [d, [dx, dy]] of DIRECTIONS) {
      if (d === OPPOSITES[cur]) continue;
      const sx = hx + dx, sy = hy + dy;
      if (open(env, sx, sy)) {
        const g = 1, h = get_manhattan(env, [sx, sy]);
        heappush(pq, [g + h, g, [sx, sy], d]);
        best_g.set(K(sx, sy), g);
      }
    }
    while (pq.length) {
      const [, g, [cx, cy], first] = heappop(pq);
      if (env.board[cx][cy] === 2) return first;
      for (const [, [dx, dy]] of DIRECTIONS) {
        const nx = cx + dx, ny = cy + dy;
        if (open(env, nx, ny)) {
          const ng = g + 1, k = K(nx, ny);
          if (!best_g.has(k) || ng < best_g.get(k)) {
            best_g.set(k, ng);
            heappush(pq, [ng + get_manhattan(env, [nx, ny]), ng, [nx, ny], first]);
          }
        }
      }
    }
    return safe_random_agent(env);
  }

  // src/algo/hamiltonian.py keeps the path in a module global; same here. (Locked in the UI: too slow.)
  let hamil_path = null;
  function find_hamil(env) {
    const [hx, hy] = env.gamesnake.head, path = [], explored = new Set([K(hx, hy)]);
    const past = new Set(env.gamesnake.past.map(p => K(p[0], p[1])));
    const need = env.rad * env.rad - env.gamesnake.past.length;
    const backtrack = (cx, cy) => {
      if (path.length === need) {
        for (const [d, [dx, dy]] of DIRECTIONS) if (cx + dx === hx && cy + dy === hy) { path.push(d); return true; }
        return false;
      }
      for (const [d, [dx, dy]] of DIRECTIONS) {
        const nx = cx + dx, ny = cy + dy, k = K(nx, ny);
        if (inRad(env, nx, ny) && !explored.has(k) && !past.has(k)) {
          explored.add(k); path.push(d);
          if (backtrack(nx, ny)) return true;
          path.pop(); explored.delete(k);
        }
      }
      return false;
    };
    return backtrack(hx, hy) ? path : null;
  }
  function hamiltonian_agent(env) {
    if (!env.hamil_path) {
      hamil_path = find_hamil(env);
      if (!hamil_path) return null;
      env.hamil_path = true;
    }
    const first = hamil_path[0];
    hamil_path.push(hamil_path.shift());
    return first;
  }

  /* ---------------- portal A* (src/algo/portal_astar.py) ---------------- */
  const manhattan = (a, b) => Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]);
  const in_bounds = (env, x, y) => x >= 0 && x < env.rows && y >= 0 && y < env.cols;

  function flood_area(env, start, blocked) {
    if (blocked.has(K(start[0], start[1])) || !in_bounds(env, start[0], start[1])) return 0;
    const seen = new Set([K(start[0], start[1])]), q = [start];
    let qi = 0;
    while (qi < q.length) {
      const [cx, cy] = q[qi++];
      for (const [, [dx, dy]] of DIRECTIONS) {
        const nx = cx + dx, ny = cy + dy, k = K(nx, ny);
        if (!seen.has(k) && in_bounds(env, nx, ny) && !blocked.has(k)) { seen.add(k); q.push([nx, ny]); }
      }
    }
    return seen.size;
  }

  function search(env, start, goal, other, body_idx, first_ok, tail_margin) {
    const pq = [[manhattan(start, goal), 0, start]];
    const best_g = new Map([[K(start[0], start[1]), 0]]), parent = new Map();
    while (pq.length) {
      const [, g, cur] = heappop(pq);
      const ck = K(cur[0], cur[1]);
      if (g > (best_g.has(ck) ? best_g.get(ck) : Infinity)) continue;
      if (eq(cur, goal)) {
        const path = [cur];
        for (;;) { const p = parent.get(K(path[path.length - 1][0], path[path.length - 1][1])); if (!p) break; path.push(p); }
        path.reverse();
        return path.slice(1);
      }
      for (const [d, [dx, dy]] of DIRECTIONS) {
        if (g === 0 && !first_ok(d)) continue;
        const n = [cur[0] + dx, cur[1] + dy];
        if (!in_bounds(env, n[0], n[1]) || eq(n, other)) continue;
        const ng = g + 1, nk = K(n[0], n[1]);
        const idx = body_idx.get(nk);
        if (idx !== undefined && idx + tail_margin >= ng) continue;
        if (ng < (best_g.has(nk) ? best_g.get(nk) : Infinity)) {
          best_g.set(nk, ng); parent.set(nk, cur);
          heappush(pq, [ng + manhattan(n, goal), ng, n]);
        }
      }
    }
    return null;
  }

  function direction_to(a, b) {
    const d0 = b[0] - a[0], d1 = b[1] - a[1];
    for (const [name, v] of DIRECTIONS) if (v[0] === d0 && v[1] === d1) return name;
    return null;
  }

  function astar_portal_agent(env, tail_margin = 0, safe_exit = false, allow_reverse = true) {
    const snake = env.gamesnake, head = snake.head, body = snake.past.slice();
    const body_idx = new Map();
    body.forEach((c, i) => body_idx.set(K(c[0], c[1]), i));
    const cur_dir = snake.direction, free_turn = !!env.just_teleported;
    const first_ok = d => (free_turn && allow_reverse) || d !== OPPOSITES[cur_dir];
    const cellSet = cells => new Set(cells.map(c => K(c[0], c[1])));

    const options = [];
    for (const [goal, twin] of env.fruits) {
      const path = search(env, head, goal, twin, body_idx, first_ok, tail_margin);
      if (path && path.length) options.push([path.length, goal, twin, path]);
    }
    options.sort((a, b) => a[0] - b[0]);       // stable, like python's sort on the length key

    const pick = require_exit => {
      for (const [k, goal, twin, path] of options) {
        const blocked = cellSet(body.slice(k).concat(path));
        const free_cells = env.rows * env.cols - blocked.size;
        const need = Math.min(snake.size + 1, free_cells);
        if (flood_area(env, twin, blocked) < need) continue;
        if (require_exit) {
          const last = k > 1 ? path[path.length - 2] : head;
          const ex = [twin[0] + goal[0] - last[0], twin[1] + goal[1] - last[1]];
          if (!in_bounds(env, ex[0], ex[1]) || blocked.has(K(ex[0], ex[1]))) continue;
          const b2 = new Set(blocked); b2.add(K(twin[0], twin[1]));
          if (flood_area(env, ex, b2) < need) continue;
        }
        return direction_to(head, path[0]);
      }
      return null;
    };

    const move = (safe_exit && pick(true)) || pick(false);
    if (move) return move;

    let best = null, best_key = null;
    const blocked = cellSet(tail_margin ? body : body.slice(1));
    for (const [d, [dx, dy]] of DIRECTIONS) {
      if (!first_ok(d)) continue;
      const n = [head[0] + dx, head[1] + dy];
      if (!in_bounds(env, n[0], n[1]) || blocked.has(K(n[0], n[1]))) continue;
      const b2 = new Set(blocked); b2.add(K(head[0], head[1]));
      const area = flood_area(env, n, b2);
      const near = env.fruits.length ? Math.min(...env.fruits.map(([f]) => manhattan(n, f))) : 0;
      const key = [area, -near];
      if (best_key === null || cmp(key, best_key) > 0) { best = d; best_key = key; }
    }
    if (best) return best;
    return cur_dir || 'right';
  }

  /* ---------------- pace odds (src/speed_run/pacer.py, chance() only: the site never writes stats) ---------------- */
  class Pacer {
    constructor(stats, target, rng) {
      this.target = target;
      this.rng = rng || mathRng;
      this.durs = (stats && Array.isArray(stats.durs)) ? stats.durs.slice() : [];
      this.times = (stats && Array.isArray(stats.times)) ? stats.times.slice() : [];
    }
    chance(apples, t, since_apple, t3, sims = 300) {
      const n = this.target - apples;
      if (n <= 0) return t < t3 ? 1.0 : 0.0;
      const pool = this.durs.slice(-600), rng = this.rng;
      const p_prior = Math.max(0.0, 1 - pool.length / 30);
      const draw = () => (rng.random() < p_prior ? gammavariate(rng, 4.7, 0.277) : choice(rng, pool));
      let win = 0;
      for (let s = 0; s < sims; s++) {
        let first = draw();
        for (let i = 0; i < 20; i++) { if (first >= since_apple) break; first = draw(); }
        first = Math.max(first, since_apple);
        let rest = 0;
        for (let i = 0; i < n - 1; i++) rest += draw();
        const total = t - since_apple + first + rest;
        if (total < t3) win += 1;
      }
      return win / sims;
    }
  }

  /* ---------------- the server (src/visual/server.py) ---------------- */
  const PORTAL_MAPS = { standard: [15, 17], small: [9, 10], large: [21, 24] };
  const GOAL = 25, BASE_SIZE = 3, TICK = 0.135;
  const MIN_TARGET = 25.0, MAX_TARGET = 40.0, DEFAULT_TARGET = 30.0;
  const RUN_EVERY = 3, SIMS = 1000, MIN_CHANCE = 0.03;

  // python round(x, 1): correctly rounded, exact ties (x.x5 that are exact in binary: .25 / .75) go to even
  function round1(v) {
    if (Number.isInteger(v * 4) && !Number.isInteger(v * 2)) {
      const f = Math.floor(v * 10);
      return (f % 2 === 0 ? f : f + 1) / 10;
    }
    return Number(v.toFixed(1));
  }

  function createEngine(opts = {}) {
    const rng = opts.rng || mathRng;
    let stats = opts.stats || null;      // {durs, times} straight from stats.json; null = pace odds off
    const GAME = { env: null, last: 'right', gamemode: 'portal', run: null };
    let PACER = null, POOL_N = 0, POOL_AVG = null;

    const speedrunAgent = env => astar_portal_agent(env, 1, true, false);   // Bot(...).agent in src/speed_run/bot.py
    const AGENTS = {
      'Safe random': safe_random_agent, 'DFS': dfs_agent, 'BFS': bfs_agent,
      'Greedy': greedy_agent, 'A*': astar_agent, 'Hamiltonian': hamiltonian_agent,
    };
    const PORTAL_AGENTS = { 'A*': speedrunAgent };
    const agents_for = gm => (gm === 'portal' ? PORTAL_AGENTS : AGENTS);

    function load_pacer() {
      if (!stats) { PACER = null; return; }
      PACER = new Pacer(stats, GOAL, rng);
      const pool = PACER.durs.slice(-600);
      POOL_N = pool.length;
      POOL_AVG = pool.length ? pool.reduce((a, b) => a + b, 0) / pool.length : null;
    }

    function clamp_target(value) {
      let v = Number(value);
      if (value === null || value === undefined || (typeof value === 'string' && !value.trim()) || Number.isNaN(v)) v = DEFAULT_TARGET;
      return round1(Math.max(MIN_TARGET, Math.min(MAX_TARGET, v)));
    }
    const fresh_run = target => ({ target: clamp_target(target), apple_steps: [], done: false, finish: null, beat: null,
                                   chance: null, at_step: -99, at_apples: -1, at_target: null });

    function track_run(env) {
      const run = GAME.run;
      if (!run || run.done) return;
      const apples = Math.max(0, env.gamesnake.size - BASE_SIZE);
      while (run.apple_steps.length < Math.min(apples, GOAL)) run.apple_steps.push(env.count);
      if (apples >= GOAL) {
        run.done = true;
        run.finish = run.apple_steps[GOAL - 1] * TICK;
        run.beat = run.finish < run.target;
      }
    }

    function run_snapshot(env) {
      const run = GAME.run;
      if (!run) return null;
      const apples = Math.max(0, env.gamesnake.size - BASE_SIZE), steps = env.count, t = steps * TICK;
      const since = (steps - (run.apple_steps.length ? run.apple_steps[run.apple_steps.length - 1] : 0)) * TICK;
      const target = run.target, left = Math.max(0, GOAL - apples);
      let chance;
      if (run.done) chance = run.beat ? 1.0 : 0.0;
      else if (!PACER) chance = null;
      else {
        const stale = run.chance === null || apples !== run.at_apples || target !== run.at_target || steps - run.at_step >= RUN_EVERY;
        if (stale) {
          run.chance = PACER.chance(apples, t, since, target, SIMS);
          run.at_step = steps; run.at_apples = apples; run.at_target = target;
        }
        chance = run.chance;
      }
      return {
        goal: GOAL, target, apples, left, time: t, since, tick: TICK,
        need: left && target > t ? (target - t) / left : null,
        avg: POOL_AVG, samples: POOL_N, sims: SIMS, chance, floor: MIN_CHANCE,
        dump: !!(chance !== null && !run.done && apples >= 4 && apples < GOAL && chance < MIN_CHANCE),
        done: run.done, beat: run.beat, finish: run.finish,
        error: PACER ? null : 'chance needs the pace stats snapshot (web/data/stats.json) to load',
      };
    }

    function snapshot() {
      const env = GAME.env;
      const rows = env.rows !== undefined ? env.rows : env.rad, cols = env.cols !== undefined ? env.cols : env.rad;
      const inside = p => p[0] >= 0 && p[0] < rows && p[1] >= 0 && p[1] < cols;
      const body = env.gamesnake.past.filter(inside).map(p => [p[0], p[1]]);
      const head = env.gamesnake.head;
      if (!env.gamestate && !env.gamewon && inside(head)) {
        if (!body.length || !eq(body[body.length - 1], head)) body.push([head[0], head[1]]);
      }
      let fruits = env.fruits ? env.fruits.map(([p]) => [p[0], p[1]]) : [];
      if (!fruits.length) {
        for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) if (env.board[r][c] === 2) fruits.push([r, c]);
      }
      let cause = null;
      if (!env.gamestate && !env.gamewon) cause = inside(head) ? 'self' : 'wall';
      return {
        rows, cols, snake: body, fruits,
        pair: env.pair_id || 0,
        teleported: !!env.just_teleported,
        score: env.gamesnake.size, steps: env.count,
        alive: env.gamestate, won: env.gamewon, cause,
        last: GAME.last, gamemode: GAME.gamemode,
        run: run_snapshot(env),
      };
    }

    function new_game({ size = 12, gamemode = 'portal', map = 'standard', target = null } = {}) {
      let env;
      if (gamemode === 'portal') {
        const [rows, cols] = PORTAL_MAPS[map] || PORTAL_MAPS.standard;
        env = new PortalEnv(rows, cols, rng);
      } else {
        gamemode = 'classic';
        size = Math.max(3, Math.min(40, Math.trunc(Number(size))));
        if (!isFinite(size)) throw new Error('invalid grid size');
        env = new Env(size, rng);
      }
      env.setup();
      GAME.env = env;
      GAME.last = env.gamesnake.direction || 'right';
      GAME.gamemode = gamemode;
      load_pacer();
      GAME.run = (gamemode === 'portal' && target !== null && target !== undefined) ? fresh_run(target) : null;
      return snapshot();
    }

    function set_target({ target } = {}) {
      const run = GAME.run, env = GAME.env;
      if (!run || !env) return { run: null };
      run.target = clamp_target(target);
      run.at_target = null;
      if (run.done) run.beat = run.finish < run.target;
      return { run: run_snapshot(env) };
    }

    function do_step({ mode = 'agent', agent = null, action = null } = {}) {
      const env = GAME.env;
      if (!env) return new_game({ size: 12, gamemode: GAME.gamemode });
      if (env.gamestate) {
        if (mode === 'agent') {
          const pool = agents_for(GAME.gamemode), names = Object.keys(pool);
          if (!names.length) throw new Error(`no agents available for ${GAME.gamemode} mode yet`);
          const fn = (typeof agent === 'string' && Object.prototype.hasOwnProperty.call(pool, agent)) ? pool[agent] : pool[names[0]];
          action = fn(env);
        }
        if (!isDir(action)) action = GAME.last;
        env.step(action);
        GAME.last = env.gamesnake.direction || action;
        track_run(env);
      }
      return snapshot();
    }

    return {
      agents: mode => ({ agents: Object.keys(agents_for(mode)) }),
      new: new_game,
      step: do_step,
      target: set_target,
      setStats: s => { stats = s || null; },
      get hasStats() { return !!stats; },
    };
  }

  const api = { createEngine, Env, PortalEnv, Pacer, astar_portal_agent, gammavariate };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.SnakeEngine = api;
})(typeof self !== 'undefined' ? self : this);
