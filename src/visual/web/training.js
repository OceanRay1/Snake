(function () {
  const $ = id => document.getElementById(id);
  const canvas = $('board'), ctx = canvas.getContext('2d');
  const overlay = $('overlay'), ovTitle = $('ov-title'), ovText = $('ov-text'), ovBtn = $('ov-btn');
  const modeSel = $('mode'), agentSel = $('agent'), sizeIn = $('size'), speedSel = $('speed');
  const gamemodeSel = $('gamemode'), mapSel = $('map'), targetIn = $('target');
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
  let best = 0, bestTime = 0, games = 0, wins = 0, total = 0, runs = 0, hits = 0;   // runs/hits: 25-apple runs this session, and how many beat their target
  let runElapsed = 0, runStamp = 0, timerText = '', agentsAvailable = true;
  const bg = document.createElement('canvas'), bgx = bg.getContext('2d');
  const C = {};

  const interval = () => Number(speedSel.value);
  const human = () => modeSel.value === 'human';
  const portal = () => gamemodeSel.value === 'portal';
  // the target + odds only exist when the speed-run bot's agent is playing portal mode
  const tracked = () => portal() && !human();
  const TARGET_MIN = 25, TARGET_MAX = 40;
  const TARGET_KEY = 'snake-py-target';
  function readTarget() {
    const v = Math.max(TARGET_MIN, Math.min(TARGET_MAX, Math.round((parseFloat(targetIn.value) || 30) * 10) / 10));
    targetIn.value = v;
    return v;
  }

  // run timer: counts only while the game is actually running (not while paused or after it ends)
  function fmtTime(ms) {
    const tenths = Math.floor(ms / 100), m = Math.floor(tenths / 600), s = Math.floor((tenths % 600) / 10);
    return `${m}:${String(s).padStart(2, '0')}.${tenths % 10}`;
  }
  const stopClock = () => { if (runStamp) { runElapsed += performance.now() - runStamp; runStamp = 0; } };
  const startClock = () => { if (!runStamp) runStamp = performance.now(); };
  const clockMs = () => (tracked() && st && st.run) ? st.run.time * 1000 : runElapsed + (runStamp ? performance.now() - runStamp : 0);
  function showClock() {
    const txt = fmtTime(clockMs());
    if (txt !== timerText) { timerText = txt; $('timer').textContent = txt; }
  }

  /* ---------- backend: server.py over HTTP, or engine.js right here in the page (static hosting) ----------
     the static build adds <meta name="snake-backend" content="static">; ?engine=static / ?engine=server overrides it,
     so `python src/visual/server.py` + /training?engine=static runs the browser engine against the local server's files */
  const BACKEND = (() => {
    const q = new URLSearchParams(location.search).get('engine');
    const meta = document.querySelector('meta[name="snake-backend"]');
    const want = q || (meta && meta.content) || 'server';
    return want === 'static' && window.SnakeEngine ? 'static' : 'server';
  })();
  const STATS_URLS = (() => {
    const p = location.pathname;
    const base = p.endsWith('/training/') ? p.slice(0, -'training/'.length)
               : p.endsWith('/training')  ? p.slice(0, -'training'.length) + '/'
               : p.slice(0, p.lastIndexOf('/') + 1);
    const urls = [`${base}web/data/stats.json`];
    if (!urls.includes('/web/data/stats.json')) urls.push('/web/data/stats.json');
    if (!urls.includes('data/stats.json')) urls.push('data/stats.json');
    return urls;
  })();
  let engine = null, statsMeta = null;
  // server.py re-reads stats.json at every new game; the static page re-fetches the snapshot (a cheap 304 when unchanged)
  async function loadStats() {
    for (const url of STATS_URLS) {
      try {
        const r = await fetch(url, { cache: 'no-cache' });
        if (!r.ok) continue;
        const d = await r.json();
        if (!Array.isArray(d.durs)) continue;
        statsMeta = d.meta || null;
        return d;
      } catch (e) {}
    }
    return null;
  }
  async function staticEngine() {
    if (!engine) engine = window.SnakeEngine.createEngine({ stats: await loadStats() });
    return engine;
  }

  // each gamemode has its own agent list (portal has none yet, so the dropdown stays blank)
  async function loadAgents() {
    const d = BACKEND === 'static'
      ? (await staticEngine()).agents(gamemodeSel.value)
      : await (await fetch('/api/agents?mode=' + gamemodeSel.value)).json();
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
  // in portal (speed-run) the bottom stat is the fastest 25-apple run; everywhere else it is the best score
  const bestTimeKey = () => 'snake-py-besttime-' + mapSel.value;
  function showBest() {
    if (tracked()) {
      $('best-label').textContent = 'Best time';
      $('best').textContent = bestTime ? bestTime.toFixed(2) + ' s' : '–';
    } else {
      $('best-label').textContent = 'Best';
      $('best').textContent = best;
    }
  }
  function loadBest() {
    try { best = Number(localStorage.getItem(bestKey())) || 0; } catch (e) { best = 0; }
    try { bestTime = Number(localStorage.getItem(bestTimeKey())) || 0; } catch (e) { bestTime = 0; }
    showBest();
  }

  function syncFields() {
    $('map-field').style.display = portal() ? '' : 'none';
    $('size-field').style.display = portal() ? 'none' : '';   // portal uses the three real map sizes; grid size is classic only
    $('agent-field').style.display = human() ? 'none' : '';
    $('auto-field').style.display = human() ? 'none' : '';
    const on = tracked();
    $('target-field').style.display = on ? '' : 'none';
    $('run-hud').style.display = on ? '' : 'none';
    $('run-note').style.display = on ? '' : 'none';
  }

  async function api(path, body) {
    if (BACKEND === 'static') {
      const e = await staticEngine();
      const call = { '/api/new': e.new, '/api/step': e.step, '/api/target': e.target }[path];
      if (!call) throw new Error('Not found: ' + path);
      return call(body || {});
    }
    const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
    const data = await r.json();
    if (data.error) throw new Error(data.error);
    return data;
  }

  async function newGame() {
    stopLoop(); gen++;
    syncFields(); loadBest();
    runElapsed = 0; runStamp = 0; showClock();
    games = 0; wins = 0; total = 0; runs = 0; hits = 0;   // session stats are per gamemode
    const size = Math.max(3, Math.min(40, parseInt(sizeIn.value, 10) || 12));
    sizeIn.value = size;
    try {
      await loadAgents();
      if (BACKEND === 'static') { const s = await loadStats(); if (s) engine.setStats(s); }
      st = await api('/api/new', { size, gamemode: gamemodeSel.value, map: mapSel.value, target: tracked() ? readTarget() : null });
    } catch (err) { return showOverlay(BACKEND === 'static' ? 'Can’t start the game' : 'Can’t reach snake.py', String(err.message || err), 'Retry', newGame); }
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
    const g = games, w = wins, t = total, r = runs, h = hits;
    await newGame();
    games = g; wins = w; total = t; runs = r; hits = h; hud();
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
      return showOverlay(BACKEND === 'static' ? 'Error in the game engine' : 'Error in snake.py', String(err.message || err), 'New game', newGame);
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
    if (st.run && st.run.done) return finishRun();   // 25 apples: the run is over, whatever the snake does next

    // fixed tick: next step is exactly one interval after the previous one was due
    nextAt += interval();
    if (nextAt < now - interval()) nextAt = now;   // fell far behind (e.g. hidden tab): don't burst to catch up
    let delay = Math.max(0, nextAt - now);
    if (EARLY_TURN && human() && queue.length) delay = Math.min(delay, Math.max(0, interval() * MIN_GAP - (now - t0)));
    timer = setTimeout(tick, delay);
  }

  function finish() {
    phase = 'over'; stopClock(); showClock();
    const tm = fmtTime(clockMs());
    games++; total += st.score;
    if (st.won) wins++;
    if (st.run) runs++;
    if (st.score > best) {
      best = st.score; showBest();
      try { localStorage.setItem(bestKey(), String(best)); } catch (e) {}
    }
    hud();
    if (st.won) showOverlay('You filled the board', `Final score ${st.score} in ${st.steps} steps, ${tm}.`, 'Play again', newGame);
    else if (st.cause === 'wall') showOverlay('Hit the wall', `Score ${st.score} in ${st.steps} steps, ${tm}.`, 'Try again', newGame);
    else showOverlay('Ran into itself', `Score ${st.score} in ${st.steps} steps, ${tm}.`, 'Try again', newGame);
    if (!human() && autoIn.checked) { const g = gen; setTimeout(() => { if (g === gen && phase === 'over') restartKeepStats(); }, 1100); }
  }

  // the 25th apple: judge the run against the target
  function finishRun() {
    phase = 'over'; stopClock(); showClock();
    const r = st.run;
    games++; total += st.score; runs++;
    if (r.beat) hits++;
    if (st.score > best) {
      best = st.score;
      try { localStorage.setItem(bestKey(), String(best)); } catch (e) {}
    }
    if (!bestTime || r.finish < bestTime) {
      bestTime = r.finish;
      try { localStorage.setItem(bestTimeKey(), String(bestTime)); } catch (e) {}
    }
    showBest();
    hud();
    const gap = Math.abs(r.target - r.finish).toFixed(2);
    showOverlay(r.beat ? 'Under the target' : 'Over the target',
                `${r.goal} apples in ${r.finish.toFixed(2)} s against a ${r.target.toFixed(1)} s target (${gap} s ${r.beat ? 'under' : 'over'}).`,
                'Run again', newGame);
    if (!human() && autoIn.checked) { const g = gen; setTimeout(() => { if (g === gen && phase === 'over') restartKeepStats(); }, 1500); }
  }

  /* ---------- run odds: the numbers come from src/speed_run/pacer.py (via server.py, or its port in engine.js) ---------- */
  const R = {
    stat: $('run-hud'), head: $('chance-label'), flag: $('rh-flag'), value: $('chance'), tiles: $('run-tiles'), note: $('run-note'), lit: -1,
    items: [...document.querySelectorAll('.rh-stats > div')].map(d => ({ dt: d.children[0], dd: d.children[1], sub: d.children[2] })),
  };
  for (let i = 0; i < 25; i++) R.tiles.appendChild(document.createElement('i'));
  const put = (el, txt) => { if (el.textContent !== txt) el.textContent = txt; };
  const setItem = (i, dt, dd, sub) => { const it = R.items[i]; put(it.dt, dt); put(it.dd, dd); put(it.sub, sub); };
  function pctText(p) {
    if (p == null) return '–';
    if (p > 0 && p < 0.01) return '<1%';
    if (p < 1 && p > 0.99) return '>99%';
    return Math.round(p * 100) + '%';
  }
  function renderRun() {
    const r = st && st.run;
    if (!r) return;
    const lit = Math.min(r.goal, r.apples);
    if (lit !== R.lit) {
      R.lit = lit;
      [...R.tiles.children].forEach((t, i) => t.classList.toggle('on', i < lit));
    }
    const tally = runs ? `This session: ${hits} of ${runs} runs under target. ` : '';
    if (r.done) {
      put(R.head, `Finished ${r.goal} apples in`);
      put(R.value, r.finish.toFixed(2) + ' s');
      setItem(0, 'Result', r.beat ? 'Under' : 'Over', `target by ${Math.abs(r.target - r.finish).toFixed(2)} s`);
      setItem(1, 'Target', `${r.target.toFixed(1)} s`, `for ${r.goal} apples`);
      setItem(2, 'This session', `${hits} of ${runs}`, 'runs under target');
    } else {
      put(R.head, `Chance of ${r.goal} apples under ${r.target.toFixed(1)} s`);
      put(R.value, pctText(r.chance));
      setItem(0, 'Apples', `${r.apples} of ${r.goal}`, r.left ? `${r.left} to go` : 'done');
      setItem(1, 'Game time', `${r.time.toFixed(1)} s`, r.target > r.time ? `${(r.target - r.time).toFixed(1)} s left` : 'target passed');
      setItem(2, 'Needed per apple', r.need != null ? `${r.need.toFixed(2)} s` : '–', r.avg ? `bot avg ${r.avg.toFixed(2)} s` : 'bot pace unknown');
    }
    put(R.flag, r.dump ? `Under ${Math.round(r.floor * 100)}%: bot would restart` : '');
    R.stat.classList.toggle('low', !!r.dump);
    const when = statsMeta && statsMeta.published  ;
    put(R.note, tally + (r.error ? `Chance unavailable: ${r.error}.`
      : r.samples ? `Chance estimated with Monte Carlo simulation of ${r.sims} finishes (apples still to come from ${r.samples} recent apple times of the speed-run bot). Game time counts ${Math.round(r.tick * 1000)} ms per tile, whatever speed is selected.`
      : `No pace stats from the speed-run bot yet, so the chance uses its default guess of about 1.3 s per apple.`) + when);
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
    const availH = Math.max(420, window.innerHeight - 270 - (tracked() ? 96 : 0));   // leave room for the header above, the score row below (and the odds strip above the board)
    cell = Math.max(8, Math.floor(Math.min(availW / st.cols, availH / st.rows)));
    dpr = window.devicePixelRatio || 1;
    const w = cell * st.cols, h = cell * st.rows;
    canvas.style.width = w + 'px'; canvas.style.height = h + 'px';
    $('run-hud').style.width = w + 'px';   // odds strip lines up with the board's edges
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
    const pop = k < 1 ? Math.max(0, 1 + 2.2 * Math.pow(k - 1, 3) + 1.2 * Math.pow(k - 1, 2)) : 1;   // easeOutBack (clamped: at k=0 float error made the radius -4e-15 and arc() threw)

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
    renderRun();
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
  // the target applies to the run in progress: the odds update right away and nothing restarts
  targetIn.addEventListener('change', async () => {
    const v = readTarget();
    try { localStorage.setItem(TARGET_KEY, String(v)); } catch (e) {}
    targetIn.blur();
    if (!tracked() || !st || !st.run) return;
    try {
      const d = await api('/api/target', { target: v });
      if (d.run && st) { st.run = d.run; hud(); }
    } catch (err) { /* the next step brings the new target anyway */ }
  });
  window.addEventListener('resize', () => { if (st) fit(); });
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', loadColors);

  try { const saved = Number(localStorage.getItem(TARGET_KEY)); if (saved) targetIn.value = saved; } catch (e) {}
  readTarget();
  syncFields(); loadColors(); loadBest();
  requestAnimationFrame(frame);

  newGame();
})();