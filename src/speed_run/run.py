"""
run.py - speedrun bot for google snake portal mode, races to 25 apples and keeps the 3 fastest runs as video

setup: pip install mss pyautogui pillow imageio imageio-ffmpeg numpy
mac: system settings -> privacy -> give terminal screen recording + accessibility, reopen terminal

run python src/speed_run/run.py
put the game on its start screen (portal mode, snake + 2 fruits, no key pressed) then hit enter and dont touch anything
ctrl+c in the terminal to stop (or fling the mouse into a screen corner, pyautogui failsafe)
runs that hit 25 apples get saved to src/speed_run/best_runs/ (fastest 3), slow/unlucky runs get dumped and restarted
"""
#import snake
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import argparse
import importlib
import os
import shutil
import time

from src.algo.portal_astar import astar_portal_agent
from src.speed_run.vision import Vision
from src.speed_run.screen import ScreenIO, Recorder
from src.speed_run.pacer import Pacer
from src.speed_run.bot import Bot

#(rows, cols)
MAPS = {'standard': (15, 17), 'small': (9, 10), 'large': (21, 24)}


#--agent module[:fn] ex src.algo.portal_astar:astar_portal_agent (fn defaults to the first *_agent in it)
def load_agent(spec):
    mod_name, _, fname = spec.partition(':')
    mod = importlib.import_module(mod_name)
    if fname:
        return getattr(mod, fname)
    fns = [v for k, v in vars(mod).items() if callable(v) and k.endswith('_agent') and getattr(v, '__module__', '') == mod.__name__]
    if not fns:
        raise SystemExit(f'no function ending in _agent in {mod_name}, use --agent {mod_name}:your_function')
    return fns[0]


#after a death press space/enter till start screen is back
def restart_game(io_, vision, tries=4):
    for i in range(tries):
        if i >= 2 and hasattr(io_, 'click_center'):
            io_.click_center()
        io_.press('space' if i % 2 == 0 else 'enter')
        time.sleep(1.0)
        blue, fruits = vision.parse(io_.grab())
        if Vision.start_snake(blue) and len(fruits) == 2:
            return True
    return False


def main():
    ap = argparse.ArgumentParser(description='speedrun bot for google snake portal mode')
    ap.add_argument('--map', choices=['auto'] + list(MAPS), default='auto',
                    help='board size. default auto: the bot measures it from the board, so you can ignore this')
    ap.add_argument('--calibrate', action='store_true', help='save pictures showing what the bot sees, then exit')
    ap.add_argument('--seconds', type=float, help='stop after this many seconds')
    ap.add_argument('--countdown', type=int, default=3, help='seconds before the bot starts')
    ap.add_argument('--mouse-stop', action='store_true', help='moving the mouse stops the bot (off by default, use ctrl+c)')
    ap.add_argument('--no-record', action='store_true', help='do not record videos')
    ap.add_argument('--folder', default=str(Path(__file__).resolve().parent / 'best_runs'), help='where the fastest runs are saved as mp4')
    ap.add_argument('--target', type=int, default=25, help='apples to race to (default 25)')
    ap.add_argument('--keep', type=int, default=3, help='how many fastest runs to keep (default 3)')
    ap.add_argument('--keep-playing', action='store_true', help='after a run is recorded, keep playing instead of ending it')
    ap.add_argument('--min-chance', type=float, default=0.03, help='restart a run when its chance to beat t3 drops below this (0 = never restart early)')
    ap.add_argument('--debug', action='store_true', help='also save screenshots + log of each game to bot_debug_gameN/ (off by default)')
    ap.add_argument('--agent', help='use another agent: module[:fn] ex src.algo.portal_astar:astar_portal_agent')
    ap.add_argument('--once', action='store_true', help='play one game only (default: restart after every death until you stop it)')
    ap.add_argument('--exact', action='store_true',
                    help='play with the plain practice agent (no extra lag-safety rules): shortest paths, 180-degree exits allowed')
    args = ap.parse_args()

    print('\nIn Chrome: google "snake game" -> Play -> gear -> PORTAL mode, the map you passed in --map, and the speed.')
    print('Leave the game on its start screen (snake + 2 fruits, no arrow key pressed), whole board visible.')
    print('The bot clicks the green border next to the board itself to give Chrome the keyboard, so you do not have to.')
    input('Press Enter here, then do not touch anything ... ')
    for i in range(args.countdown, 0, -1):
        print(f'  starting in {i}...', flush=True)
        time.sleep(1)

    io_ = ScreenIO(mouse_stop=args.mouse_stop)
    io_.locate()
    first = io_.grab()
    grid = Vision.detect_grid(first)
    if args.map != 'auto':
        asked = MAPS[args.map]
        if grid and grid != asked:
            print(f'note: you asked for map {args.map} {asked[1]}x{asked[0]} but the board measures {grid[1]} cols x {grid[0]} rows - using the measured size')
        rows, cols = grid or asked
    elif grid:
        rows, cols = grid
    else:
        raise SystemExit('could not measure the board grid (saved screen_raw.png). pass --map small / standard / large')
    print(f'grid: {cols} columns x {rows} rows (cells {io_.region["width"] / cols:.1f} x {io_.region["height"] / rows:.1f} pts)')
    vision = Vision(rows, cols)

    if args.calibrate:
        img = io_.grab()
        blue, fruits = vision.parse(img)
        img.save('calib_raw.png')
        vision.overlay(img, blue, fruits).save('calib_overlay.png')
        print(f'board image {img.size}, start snake {Vision.start_snake(blue)} (want 3 cells in one row), '
              f'fruits {sorted(fruits)} (want 2)')
        print('look at calib_overlay.png: S = snake cells, F = fruit cells, grid should line up with the board')
        return

    agent = (lambda env: astar_portal_agent(env)) if args.exact else None
    if args.agent:
        agent = load_agent(args.agent)
        print(f'using agent {getattr(agent, "__name__", "?")} from {args.agent}')
    if args.exact:
        print('--exact: using the plain practice agent')
    if not args.once:
        print('Auto-restart is ON: after every death the bot restarts the game and plays again.')
        print('to stop: ctrl+c in the terminal (or fling the mouse into a screen corner). --mouse-stop = any mouse move stops it')
    backend = None if args.no_record else Recorder.find_backend()
    if not args.no_record and not backend:
        print('\nVideo recording is OFF: install it with   pip install imageio imageio-ffmpeg   (or use --no-record to hide this)')
    elif backend:
        print(f'\nRecording ON: every run is filmed; runs that reach {args.target} apples are kept (fastest {args.keep}) in {args.folder}/')
    pacer = Pacer(args.folder, args.keep, args.target, args.min_chance)
    print('\n' + pacer.describe())
    sizes = []
    try:
        while True:
            n = len(sizes) + 1
            print(f'\n=== game {n} (this session) ===')
            rec = Recorder(args.folder, args.keep, 30, args.target, args.target + 1) if backend else None
            bot = Bot(io_, rows, cols, agent=agent, tag=f'game{n}', recorder=rec, debug=args.debug,
                      end_after_record=not args.keep_playing, pacer=pacer)
            size = bot.run(args.seconds)
            sizes.append(size)
            old = f'bot_debug_game{n - 3}'  #(--debug) keep last 3 games only
            if os.path.isdir(old):
                shutil.rmtree(old)
            print(f'game {n}: size {size} | best {max(sizes)} | average {sum(sizes) / len(sizes):.1f}')
            if bot.user_stop:
                print('stopped by mouse movement')
                break
            if args.once or args.seconds:
                break
            if not restart_game(io_, vision):
                print('could not restart the game automatically (no start screen after pressing Space/Enter). stopping.')
                break
    except KeyboardInterrupt:
        print('\nstopped')
    except Exception as e:  #e.g. mouse into a corner (pyautogui failsafe)
        print('\nstopped:', repr(e))
    if sizes:
        print(f'\n{len(sizes)} game(s): best {max(sizes)}, average {sum(sizes) / len(sizes):.1f}, all {sizes}')


if __name__ == '__main__':
    main()
