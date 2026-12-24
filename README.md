<div align="center">

# Snake-Star

**A bot that beat Google Snake's portal mode world record in 6 hours: 25 apples in 22.680 s**


**[Watch the run](https://oceanray1.github.io/Snake/)** or **[try the live training site](https://oceanray1.github.io/Snake/training)**

![Python](https://img.shields.io/badge/python-3-6d9289)
![Best run](https://img.shields.io/badge/best%20run-22.680%20s-52736b)
![License](https://img.shields.io/github/license/OceanRay1/Snake?color=6d9289)

<img src="docs/run.gif" width="380" alt="The bot's record run on Google Snake portal mode">

</div>

## The run
 
Every time on the [Speedrun.com leaderboard](https://www.speedrun.com/snake_game) is a whole number of 135 ms ticks. The bot needed **168 tiles**; the record took **181**.
 
<div align="center">
<img src="docs/gap.svg" width="760" alt="Each run counted in tiles: the bot finishes 13 tiles before the previous record">
</div>
 
> Speedrun.com doesn't allow bots, so the run was never submitted. Purely proof of concept.
 
## How it works

```mermaid
flowchart LR
    A["Screenshot<br/>(mss)"] --> B["Vision<br/>snake, fruit, grid"]
    B --> C["Mirror env<br/>(PortalEnv)"]
    C --> D["A* planner<br/>portal-aware"]
    D --> E["Key press<br/>(pyautogui)"]
    E -.-> A
    C --> F["Pacer<br/>Monte Carlo odds"]
    F -- "odds under 3%" --> G["Restart run"]
```

- **Sees:** reads the board from screenshots only. The bot never touches the browser.
- **Plans:** A\* over a mirrored game state, treating portal jumps as shortcuts.
- **Judges itself:** a Monte Carlo pacer scores runs live against the time to beat and dumps unlucky ones early. Fastest 3 runs are kept in `best_runs/`.

## Try it

```bash
pip install -r requirements.txt
```

**The bot** (Mac: give Terminal Screen Recording and Accessibility access first)

```bash
python src/speed_run/run.py --calibrate   # check what the bot sees
python src/speed_run/run.py               # start screen up, press Enter, hands off
```

**The training site**: watch agents play live, or take over yourself. Portal mode shows the live chance of beating a target time, using the bot's exact agent and pacer.

```bash
python src/visual/server.py               # opens http://127.0.0.1:8000
```

| Flag | Does |
|---|---|
| `--target 25` | apples to race to |
| `--min-chance 0.03` | restart a run when its odds drop below this |
| `--keep 3` | how many fastest runs to save |
| `--once` | one game, then stop |

```bash
python scripts/snapshot_stats.py          # best_runs/stats.json -> src/visual/web/data/stats.json
git add src/visual/web/data/stats.json && git commit -m "pace stats" && git push   # host rebuilds
```

**Parity check** (needs Node): `python src/test/static_parity.py` plays the same seeded games through `server.py` and `engine.js` and compares every snapshot, odds included.

## Architecture

```
src/
├── speed_run/   the bot: vision, mirror env, pacer, recorder
│   └── best_runs/   fastest runs (mp4) and pace stats
├── algo/        search agents (BFS, DFS, A*, greedy, Hamiltonian) and portal A
├── game/        snake and portal-mode environments
├── visual/      website, live training server, and engine.js (its in-browser port)
└── test/        testing for old search agents, and the static parity check
scripts/         static build (dist/) and the stats snapshot
vercel.json      static deploy settings
```

<sub>Leaderboard data from [speedrun.com](https://www.speedrun.com/).</sub>
