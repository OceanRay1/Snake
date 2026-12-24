"""
snapshot_stats.py - publish the speed-run bot's pace stats to the static site

The bot (src/speed_run/run.py) keeps writing src/speed_run/best_runs/stats.json while it plays.
The static site can't read that folder, so this copies a snapshot to src/visual/web/data/stats.json,
which the build ships as /web/data/stats.json and the training page fetches at every new game.
Commit the snapshot and push: the host rebuilds, no server and no keep-alive pings.

  python scripts/snapshot_stats.py                         # refresh the snapshot from best_runs/
  python scripts/snapshot_stats.py --site https://snake-star.vercel.app   # also point the README links there
  python scripts/snapshot_stats.py --check                 # exit 1 if the snapshot is behind best_runs/ (CI)

Only the newest 600 apple times are published: Pacer.chance() and server.py never look further back, so the
odds on the site are the same numbers server.py gives with the full file.
"""
from pathlib import Path
import argparse
import datetime as dt
import hashlib
import json
import math
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src' / 'speed_run' / 'best_runs' / 'stats.json'
OUT = ROOT / 'src' / 'visual' / 'web' / 'data' / 'stats.json'
README = ROOT / 'README.md'
POOL = 600        # Pacer.chance: pool = self.durs[-600:]


def load_source(path):
    try:
        d = json.loads(Path(path).read_text())
    except FileNotFoundError:
        raise SystemExit(f'{path} not found: run the bot first (python src/speed_run/run.py)')
    durs, times = d.get('durs', []), d.get('times', [])
    for name, xs in (('durs', durs), ('times', times)):
        if not isinstance(xs, list) or not all(isinstance(x, (int, float)) and math.isfinite(x) and x >= 0 for x in xs):
            raise SystemExit(f'{path}: "{name}" must be a list of non-negative numbers')
    return durs, times


def build_snapshot(durs, times):
    pool = durs[-POOL:]
    body = {'durs': pool, 'times': times[-500:]}
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:12]
    meta = {
        'published': dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
        'source': 'src/speed_run/best_runs/stats.json',
        'apple_times_total': len(durs),
        'apple_times_published': len(pool),
        'finished_runs': len(times),
        'avg_per_apple': round(sum(pool) / len(pool), 4) if pool else None,
        'digest': digest,
    }
    return {**body, 'meta': meta}


def same_data(a, b):
    return a.get('durs') == b.get('durs') and a.get('times') == b.get('times')


def update_readme(site):
    site = site.rstrip('/')
    if not re.match(r'^https?://', site):
        raise SystemExit('--site needs a full url, e.g. https://snake-star.vercel.app')
    text = README.read_text()
    new = re.sub(r'(\[Watch the run\]\()[^)]*(\))', rf'\g<1>{site}/\g<2>', text)
    new = re.sub(r'(\[try the live training site\]\()[^)]*(\))', rf'\g<1>{site}/training\g<2>', new)
    if new != text:
        README.write_text(new)
        print(f'README links -> {site}/ and {site}/training')
    else:
        print('README links already up to date')


def main():
    ap = argparse.ArgumentParser(description='publish best_runs/stats.json to the static site')
    ap.add_argument('--from', dest='src', default=str(SRC), help='stats.json to publish (default: the bot\'s)')
    ap.add_argument('--site', help='deployed site url: rewrites the two README links to it')
    ap.add_argument('--check', action='store_true', help='only check the snapshot is current, write nothing')
    args = ap.parse_args()

    durs, times = load_source(args.src)
    snap = build_snapshot(durs, times)
    old = json.loads(OUT.read_text()) if OUT.is_file() else {}

    if args.check:
        if same_data(snap, old):
            print(f'snapshot current: {len(snap["durs"])} apple times, published {old.get("meta", {}).get("published")}')
            return
        print('snapshot is behind best_runs/stats.json: run  python scripts/snapshot_stats.py  and commit it')
        sys.exit(1)

    if same_data(snap, old):
        print(f'no new pace data since {old.get("meta", {}).get("published")}: snapshot left as is')
    else:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(snap, separators=(',', ':')) + '\n')
        m = snap['meta']
        print(f'wrote {OUT.relative_to(ROOT)}: {m["apple_times_published"]} of {m["apple_times_total"]} apple times '
              f'(avg {m["avg_per_apple"]} s/apple), {m["finished_runs"]} finished runs')
    if args.site:
        update_readme(args.site)


if __name__ == '__main__':
    main()
