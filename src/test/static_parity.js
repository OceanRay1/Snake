// static_parity.js - node side of static_parity.py: plays the same scenarios with src/visual/web/engine.js
// reads the job as JSON on stdin, prints one trace of snapshots per scenario as JSON on stdout
const path = require('path');
const { createEngine } = require(path.join(__dirname, '..', 'visual', 'web', 'engine.js'));

function lcg(seed) {
  let state = seed >>> 0;
  return {
    random() { state = (Math.imul(state, 1664525) + 1013904223) >>> 0; return state / 4294967296; },
  };
}

let input = '';
process.stdin.on('data', c => { input += c; });
process.stdin.on('end', () => {
  const job = JSON.parse(input);
  const out = job.scenarios.map((sc, si) => {
    const engine = createEngine({ rng: lcg(job.seed + si), stats: sc.stats_resolved || job.stats });
    const keys = lcg(job.seed * 7 + si);
    const trace = [];
    for (let g = 0; g < job.games; g++) {
      let s = engine.new(sc.new);
      trace.push(s);
      for (let i = 0; i < job.steps; i++) {
        if (sc.retarget && i === sc.retarget[0]) trace.push(engine.target({ target: sc.retarget[1] }));
        let action;
        if (sc.mode === 'human') action = ['up', 'down', 'left', 'right'][Math.floor(keys.random() * 4)];
        s = engine.step({ mode: sc.mode, agent: sc.agent, action });
        trace.push(s);
        if (!s.alive || (s.run && s.run.done)) break;
      }
    }
    return trace;
  });
  process.stdout.write(JSON.stringify(out));
});
