"""
record_page.py - the main "bot vs world record" page, served at / by training_page.py
"""

RECORD_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World record · Snake</title>
<style>
  :root {
    --page: #f5f3ef; --panel: #ffffff; --ink: #222124; --ink-soft: #6b6870; --line: #e2dfd9;
    --tile-a: #ebe8e2; --tile-b: #e2dfd8; --snake: #6d9289; --snake-dark: #52736b;
    --food: #d96b52; --accent: #6d9289; --accent-ink: #ffffff;
    color-scheme: light;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --page: #141316; --panel: #1b1a1e; --ink: #f4f1de; --ink-soft: #9e9b95; --line: #2c2b30;
      --tile-a: #242327; --tile-b: #1d1c20; --snake: #84a59d; --snake-dark: #63827a;
      --food: #e07a5f; --accent: #84a59d; --accent-ink: #141316;
      color-scheme: dark;
    }
  }
  *, *::before, *::after { box-sizing: border-box; }
  body {
    margin: 0; background: var(--page); color: var(--ink);
    font-family: "Trebuchet MS", "Segoe UI", system-ui, -apple-system, sans-serif;
    display: flex; justify-content: center; padding: 16px;
  }
  .app { width: 100%; max-width: 980px; display: flex; flex-direction: column; gap: 14px; }
  .btn {
    font: inherit; cursor: pointer; border-radius: 10px; border: 1px solid var(--line);
    background: var(--panel); color: var(--ink); padding: 8px 16px; text-decoration: none;
    display: inline-block;
  }
  .btn.primary { background: var(--accent); color: var(--accent-ink); border-color: transparent; font-weight: 600; }
  .btn:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }

  .top { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
  .top .brand { font-size: 1.1rem; font-weight: 700; color: var(--ink-soft); }

  /* hero text: big title, then the small explanation */
  .hero { padding: 18px 4px 4px; }
  h1 { margin: 0; font-size: clamp(2.2rem, 6vw, 3.8rem); line-height: 1.02; letter-spacing: -0.02em; }
  .lede { margin: 12px 0 0; max-width: 62ch; color: var(--ink-soft); font-size: 1.02rem; line-height: 1.55; }

  /* centerpiece video */
  .stage {
    background: var(--panel); border: 1px solid var(--line); border-radius: 14px; padding: 10px;
  }
  .screen {
    position: relative; aspect-ratio: 16 / 9; border-radius: 8px; overflow: hidden;
    background:
      repeating-conic-gradient(var(--tile-a) 0 25%, var(--tile-b) 0 50%) 0 0 / 56px 56px;
    display: flex; align-items: center; justify-content: center;
  }
  .screen video { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; background: #000; }
  .placeholder { text-align: center; display: flex; flex-direction: column; align-items: center; gap: 12px; padding: 16px; }
  .play {
    width: 72px; height: 72px; border-radius: 50%; background: var(--accent);
    display: grid; place-items: center;
  }
  .play::after {
    content: ""; margin-left: 6px; border-left: 22px solid var(--accent-ink);
    border-top: 14px solid transparent; border-bottom: 14px solid transparent;
  }
  .placeholder b { font-size: 1.25rem; }
  .placeholder span { color: var(--ink-soft); font-size: 0.9rem; }
  .placeholder code { font-family: ui-monospace, Menlo, Consolas, monospace; color: var(--ink); }
  .caption { margin: 10px 4px 2px; font-size: 0.85rem; color: var(--ink-soft); }

  /* comparison chips, same look as the main page score chips */
  .chips { display: flex; gap: 10px; flex-wrap: wrap; }
  .chip {
    background: var(--panel); border: 1px solid var(--line); border-radius: 999px;
    padding: 6px 14px; font-size: 0.95rem; display: flex; gap: 8px; align-items: baseline;
  }
  .chip b { font-size: 1.15rem; font-variant-numeric: tabular-nums; }
  .chip span { color: var(--ink-soft); }
  .chip.win b { color: var(--snake-dark); }
  @media (prefers-color-scheme: dark) { .chip.win b { color: var(--snake); } }

  /* previous record strip + notes */
  .panel { background: var(--panel); border: 1px solid var(--line); border-radius: 14px; padding: 16px; }
  .panel h2 { margin: 0 0 4px; font-size: 1.25rem; }
  .panel p { margin: 0 0 12px; color: var(--ink-soft); font-size: 0.92rem; line-height: 1.55; max-width: 70ch; }
  .strip {
    display: block; width: 100%; height: auto; border-radius: 8px; border: 1px solid var(--line);
    background: var(--tile-a);
  }
  .strip-missing {
    display: none; padding: 22px; text-align: center; border: 1px dashed var(--line);
    border-radius: 8px; color: var(--ink-soft); font-size: 0.9rem;
  }
  .strip-missing code { font-family: ui-monospace, Menlo, Consolas, monospace; color: var(--ink); }

  .notes { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 14px; }
  .notes .panel h2 { font-size: 1.05rem; }
  .notes .panel p { margin: 0; }
  footer { color: var(--ink-soft); font-size: 0.8rem; padding: 4px; }
</style>
</head>
<body>
<main class="app">
  <div class="top">
    <span class="brand">Snaking Ground</span>
    <a class="btn primary" href="/training">See the training</a>
  </div>

  <section class="hero">
    <h1>Bot vs the world record</h1>
    <p class="lede">
      My portal-mode speedrun bot plays and goes up against the fastest human runs
      on speedrun.com. Recorded run and comparison to top global times below.
    </p>
  </section>

  <section class="stage" aria-label="World record run">
    <div class="screen" id="screen">
      <div class="placeholder" id="placeholder">
        <div class="play" aria-hidden="true"></div>
        <b>Video coming soon</b>
        <span>Add <code>assets/wr_run.mp4</code> and it will show up here.</span>
      </div>
    </div>
    <p class="caption" id="caption"></p>
  </section>

  <div class="chips" aria-label="Run times">
    <div class="chip win"><span>Bot time</span><b id="bot-time">–</b></div>
    <div class="chip"><span>Previous record</span><b id="old-time">–</b></div>
    <div class="chip"><span>Margin</span><b id="margin">–</b></div>
    <div class="chip"><span>Apples</span><b id="apples">–</b></div>
  </div>

  <section class="panel" aria-label="Previous world record">
    <h2>Top 3 Runs Globally</h2>
    <p> speedrun.com leaderboard (Portal Mode / 25 Apples / Normal Speed & Size)
    </p>
    <img class="strip" id="strip" src="/assets/prev_record.png" alt="Portal mode leaderboard: first place 0m 24s 435ms">
    <div class="strip-missing" id="strip-missing">Add the leaderboard crop as <code>assets/prev_record.png</code>.</div>
  </section>

  <section class="notes" aria-label="About this run">
    <div class="panel">
      <h2>The Rules</h2>
      <p>Portal mode, Normal Size (17×15 board), Normal Speed (135 ms per tile), One-Apple spawn.</p>
    </div>
    <div class="panel">
      <h2>Bot Strategy</h2>
      <p>A* search over the board accounting for portal jumps as shortcuts. Uses Monte Carlo to abort unlucky runs.</p>
    </div>
    <div class="panel">
      <h2>Leaderboard Status</h2>
      <p>Speedrun.com doesn't allow bots, so the run wasn't formally submitted (Video is purely proof-of-concept).</p>
    </div>
  </section>

  <footer>Leaderboard data from speedrun.com.</footer>
</main>

<script>
(function () {
  // edit these once you have the real numbers
  const RECORD = {
    botTime: '0m 25s 722ms',
    oldTime: '0m 24s 435ms',
    margin: '+1.287s',
    apples: '25',
    caption: 'Bot run, portal mode, standard board.',
    video: '/assets/wr_run.mp4',
  };

  const $ = id => document.getElementById(id);
  $('bot-time').textContent = RECORD.botTime;
  $('old-time').textContent = RECORD.oldTime;
  $('margin').textContent = RECORD.margin;
  $('apples').textContent = RECORD.apples;
  $('caption').textContent = RECORD.caption;

  const v = document.createElement('video');
  v.src = RECORD.video;
  v.controls = true;
  v.playsInline = true;
  v.preload = 'metadata';
  v.addEventListener('loadedmetadata', () => {
    $('placeholder').style.display = 'none';
  });
  v.addEventListener('error', () => {
    v.remove();
    $('placeholder').style.display = '';
  });
  $('screen').appendChild(v);

  $('strip').addEventListener('error', () => {
    $('strip').style.display = 'none';
    $('strip-missing').style.display = 'block';
  });
})();
</script>
</body>
</html>
"""