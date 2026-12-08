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
    const availH = Math.max(300, window.innerHeight - 270);   // leave room for the header above and the score row below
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