// build-static.mjs - assembles the zero-backend site in dist/ (no dependencies, Node 18+)
//
//   node scripts/build-static.mjs
//
// dist/index.html          <- src/visual/web/record.html
// dist/training.html       <- src/visual/web/training.html  (+ <meta name="snake-backend" content="static">)
// dist/training/index.html <- root-relative rewrite of training.html (for /training/ on static hosts & http.server)
// dist/web/*               <- src/visual/web/*.js|mjs|css, incl. engine.js
// dist/web/data/stats.json <- src/visual/web/data/stats.json (scripts/snapshot_stats.py), else best_runs/stats.json
// dist/training/data/stats.json <- mirror of stats.json for nested /training/ fallback
// dist/assets/*            <- src/visual/assets/* (videos, leaderboard image)
//
// The source files are not changed, so python src/visual/server.py keeps serving them as before.
import { cp, mkdir, readFile, readdir, rm, stat, writeFile } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const WEB = path.join(ROOT, 'src/visual/web');
const ASSETS = path.join(ROOT, 'src/visual/assets');
const SNAPSHOT = path.join(WEB, 'data/stats.json');
const LIVE_STATS = path.join(ROOT, 'src/speed_run/best_runs/stats.json');
const OUT = path.join(ROOT, process.env.STATIC_OUT || 'dist');

const META = '<meta name="snake-backend" content="static">';

function rewriteRootRelative(html) {
  return html.replace(
    /(src|href|content)="(?!\/|https?:|data:|#|mailto:|tel:)([^"]+)"/g,
    (match, attr, val) => {
      if (attr === 'content' && !val.startsWith('web/') && !val.startsWith('assets/')) {
        return match;
      }
      return `${attr}="/${val}"`;
    }
  );
}

async function main() {
  await rm(OUT, { recursive: true, force: true });
  await mkdir(path.join(OUT, 'web/data'), { recursive: true });
  await mkdir(path.join(OUT, 'training/data'), { recursive: true });

  // scripts and styles
  for (const f of await readdir(WEB)) {
    if (/\.(m?js|css)$/.test(f)) {
      await cp(path.join(WEB, f), path.join(OUT, 'web', f));
    }
  }

  // pages
  const pages = {
    'index.html': path.join(WEB, 'record.html'),
    'training.html': path.join(WEB, 'training.html'),
  };
  for (const [outName, srcPath] of Object.entries(pages)) {
    let html = await readFile(srcPath, 'utf8');
    if (outName === 'training.html') {
      html = html.includes('name="snake-backend"')
        ? html
        : html.replace('<head>', `<head>\n  ${META}`);
      const nestedHtml = rewriteRootRelative(html);
      await writeFile(path.join(OUT, 'training/index.html'), nestedHtml);
    }
    await writeFile(path.join(OUT, outName), html);
  }

  // pace stats snapshot
  let statsFrom = SNAPSHOT;
  if (!existsSync(SNAPSHOT)) {
    statsFrom = LIVE_STATS;
    console.warn('! no published snapshot (src/visual/web/data/stats.json): copying best_runs/stats.json as is.' +
                 ' run  python scripts/snapshot_stats.py  to publish a trimmed one');
  }
  if (existsSync(statsFrom)) {
    const stats = JSON.parse(await readFile(statsFrom, 'utf8'));
    if (!Array.isArray(stats.durs)) throw new Error(`${statsFrom}: no "durs" list`);
    await cp(statsFrom, path.join(OUT, 'web/data/stats.json'));
    await cp(statsFrom, path.join(OUT, 'training/data/stats.json'));
  } else {
    console.warn('! no stats.json at all: the odds use the pacer\'s default guess (~1.3 s per apple)');
  }

  // media
  if (existsSync(ASSETS)) {
    await cp(ASSETS, path.join(OUT, 'assets'), {
      recursive: true,
      filter: s => !s.endsWith('.DS_Store'),
    });
  }

  await writeFile(path.join(OUT, '.nojekyll'), '');   // GitHub Pages: serve files as they are
  await writeFile(path.join(OUT, '404.html'),
    '<!DOCTYPE html><meta charset="utf-8"><title>Not found · Snake-Star</title>' +
    '<p style="font-family:system-ui;padding:2rem">Not found. <a href="/">World record</a> · <a href="/training">Training</a></p>\n');

  // every relative src/href in the pages must exist in dist/
  const missing = [];
  for (const page of Object.keys(pages)) {
    const html = await readFile(path.join(OUT, page), 'utf8');
    for (const [, ref] of html.matchAll(/(?:src|href)="([^"#?:]+)(?:[#?][^"]*)?"/g)) {
      if (ref.startsWith('/') || ref === './' || ref === 'training') continue;
      if (!existsSync(path.join(OUT, ref))) missing.push(`${page}: ${ref}`);
    }
  }
  for (const ref of ['assets/wr_run.mp4', 'web/engine.js', 'web/data/stats.json']) {
    if (!existsSync(path.join(OUT, ref))) missing.push(ref);
  }
  if (missing.length) throw new Error('missing from the build:\n  ' + missing.join('\n  '));

  let bytes = 0, files = 0;
  const walk = async d => {
    for (const e of await readdir(d, { withFileTypes: true })) {
      const p = path.join(d, e.name);
      if (e.isDirectory()) await walk(p);
      else { files++; bytes += (await stat(p)).size; }
    }
  };
  await walk(OUT);
  console.log(`built ${path.relative(ROOT, OUT)}/: ${files} files, ${(bytes / 1e6).toFixed(1)} MB (pace stats from ${path.relative(ROOT, statsFrom)})`);
}

main().catch(e => { console.error(e.message || e); process.exit(1); });