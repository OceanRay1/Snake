(function () {
  'use strict';

  /* ---- edit the run here; everything on the page is derived from this ---- */
  const RECORD = {
    botMs: 22680,                       // bot time in ms
    tickMs: 135,                        // one tile = 135 ms at Normal Speed
    apples: 25,
    caption: 'Standard Puddling Mod shows when 25 apples hit (under 25 @ top-middle of screen)',
    video: '/assets/wr_run.mp4',
    board: [                            // top 3 on speedrun.com, best first
      { name: 'SpaceDoge',  ms: 24435 },
      { name: 'moterstorm', ms: 24705 },
      { name: 'DAIH',       ms: 25380 },
    ],
    axisStart: 160,                     // the tile ruler starts here (first 160 tiles are off the left edge)
    axisTiles: 30,
  };

  const $ = id => document.getElementById(id);
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
  const secs = ms => (ms / 1000).toFixed(3);
  const tilesOf = ms => Math.round(ms / RECORD.tickMs);

  const record = RECORD.board[0];
  const botTiles = tilesOf(RECORD.botMs), recTiles = tilesOf(record.ms);
  const saved = recTiles - botTiles;

  /* ---- numbers ---- */
  $('bot-time').textContent = secs(RECORD.botMs);
  $('old-time').textContent = secs(record.ms) + ' s';
  $('margin').textContent = secs(record.ms - RECORD.botMs) + ' s faster';
  $('tiles').textContent = `${botTiles} (record: ${recTiles})`;
  $('apples').textContent = RECORD.apples;
  $('caption').textContent = RECORD.caption;

  $('gap-title').textContent = `${saved} tiles ahead of the old record`;
  $('gap-intro').textContent =
    `Every time on the leaderboard is a whole number of ${RECORD.tickMs} ms ticks, so a run can be counted in tiles as well as seconds. ` +
    `The bot needed ${botTiles}. The previous record took ${recTiles}. The dashed squares are the ${saved} tiles in between.`;
  $('legend-saved').textContent = `Tiles saved (${saved})`;
  $('scale-note').textContent =
    `Each square is one tile, ${RECORD.tickMs} ms of game time. The scale starts at tile ${RECORD.axisStart}, so every run's first ${RECORD.axisStart} tiles sit off the left edge.`;

  /* ---- lanes: one row per run, counted in tiles ---- */
  const a = RECORD.axisStart, n = RECORD.axisTiles;
  const runners = [{ name: 'Bot', ms: RECORD.botMs, kind: 'bot' }]
    .concat(RECORD.board.map(r => ({ name: r.name, ms: r.ms, kind: 'other' })));
  const lanes = $('lanes');

  runners.forEach(r => {
    const tiles = tilesOf(r.ms);
    const lane = el('div', 'lane ' + r.kind);
    const label = el('div', 'lane-name');
    label.appendChild(el('span', 'who', r.name));
    label.appendChild(el('span', 'what', `${secs(r.ms)} s, ${tiles} tiles`));
    lane.appendChild(label);

    const track = el('div', 'track');
    track.setAttribute('aria-hidden', 'true');
    for (let i = 1; i <= n; i++) {
      const no = a + i, tile = el('span', 'tile');
      if (no <= tiles) {
        tile.classList.add('on');
        if (no === tiles) tile.classList.add('head');
        tile.style.setProperty('--n', i);
      } else if (r.kind === 'bot' && no <= recTiles) {
        tile.classList.add('saved');
        tile.style.setProperty('--n', i + 3);          // lands just after the bot's head
      }
      track.appendChild(tile);
    }
    const finish = el('span', 'finish');
    finish.style.setProperty('--k', Math.max(0, Math.min(n, recTiles - a)));
    track.appendChild(finish);
    lane.appendChild(track);
    lanes.appendChild(lane);
  });

  const ticks = $('ticks');
  for (let no = a + 5; no <= a + n; no += 5) {
    const t = el('span', null, no);
    t.style.setProperty('--c', no - a);
    ticks.appendChild(t);
  }

  // fill the lanes in once, when they scroll into view
  if ('IntersectionObserver' in window) {
    const io = new IntersectionObserver(entries => {
      if (entries.some(e => e.isIntersecting)) { lanes.classList.add('run'); io.disconnect(); }
    }, { threshold: 0.35 });
    io.observe(lanes);
  } else {
    lanes.classList.add('run');
  }

  /* ---- video: custom controls so the crop never clips the native bar ---- */
  const v = $('run-video'), screen = $('screen'), hit = $('screen-hit');
  const playBtn = $('play'), seek = $('seek'), ptime = $('ptime'), missing = $('missing'), player = $('player');
  const clock = s => {
    if (!isFinite(s)) return '0:00.0';
    const t = Math.floor(s * 10);
    return `${Math.floor(t / 600)}:${String(Math.floor((t % 600) / 10)).padStart(2, '0')}.${t % 10}`;
  };
  const paint = () => {
    const d = v.duration || 0, p = d ? (v.currentTime / d) * 100 : 0;
    seek.value = d ? Math.round((v.currentTime / d) * 1000) : 0;
    seek.style.setProperty('--p', p + '%');
    ptime.textContent = `${clock(v.currentTime)} / ${clock(d)}`;
  };
  const loop = () => { paint(); if (!v.paused && !v.ended) requestAnimationFrame(loop); };
  const state = playing => {
    screen.classList.toggle('playing', playing);
    playBtn.dataset.state = playing ? 'playing' : 'paused';
    playBtn.setAttribute('aria-label', playing ? 'Pause' : 'Play');
    hit.setAttribute('aria-label', playing ? 'Pause the run' : 'Play the run');
  };
  const toggle = () => {
    if (v.paused || v.ended) {
      if (v.ended) v.currentTime = 0;
      const p = v.play(); if (p && p.catch) p.catch(() => state(false));
    } else v.pause();
  };

  v.addEventListener('loadedmetadata', paint);
  v.addEventListener('play', () => { state(true); loop(); });
  v.addEventListener('pause', () => { state(false); paint(); });
  v.addEventListener('ended', () => { state(false); paint(); });
  v.addEventListener('seeked', paint);
  v.addEventListener('error', () => { missing.hidden = false; hit.hidden = true; player.style.display = 'none'; });
  hit.addEventListener('click', toggle);
  playBtn.addEventListener('click', toggle);
  seek.addEventListener('input', () => {
    if (v.duration) { v.currentTime = (seek.value / 1000) * v.duration; paint(); }
  });
  v.src = RECORD.video + '#t=0.001';      // the fragment makes browsers show the first frame as a poster

  /* ---- leaderboard screenshot fallback ---- */
  $('strip').addEventListener('error', () => {
    $('strip').style.display = 'none';
    $('strip-missing').style.display = 'block';
  });
})();
