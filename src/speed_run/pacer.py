"""
pacer.py - chance a run finishes under the time to beat, from how long apples usually take
"""
#import snake
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import json
import os
import random

from src.speed_run.screen import Recorder


#pace tracker - restarts runs that are unlikely to beat t3
class Pacer:
    def __init__(self, folder='best_runs', keep=3, target=25, min_chance=0.03):
        self.folder = folder
        self.keep = keep
        self.target = target
        self.min_chance = min_chance
        self.path = os.path.join(folder, 'stats.json')
        self.streak = 0  #runs dumped in a row
        self.durs = []  #secs per apple, every run so far
        self.times = []  #secs to target apples, runs that finished
        try:
            d = json.load(open(self.path))
            self.durs, self.times = d.get('durs', []), d.get('times', [])
        except Exception:
            pass

    def save(self):
        os.makedirs(self.folder, exist_ok=True)
        json.dump({'durs': self.durs[-3000:], 'times': self.times[-500:]}, open(self.path, 'w'))

    #times of the runs saved in the folder, fastest first
    def saved(self):
        if not os.path.isdir(self.folder):
            return []
        return sorted(Recorder.secs_of(f) for f in os.listdir(self.folder) if f.startswith('run_') and f.endswith('.mp4'))

    #time to beat: 3rd best saved run, or a guess while t3 isn't full yet
    def t3(self):
        saved = self.saved()
        if len(saved) >= self.keep:
            return saved[self.keep - 1]
        if len(self.times) >= 5:
            return sorted(self.times)[len(self.times) // 2]
        return 1.3 * self.target * 1.25

    #chance this run finishes under t3, from how long apples usually take
    def chance(self, apples, t, since_apple, t3, sims=300):
        n = self.target - apples
        if n <= 0:
            return 1.0 if t < t3 else 0.0
        pool = self.durs[-600:]
        p_prior = max(0.0, 1 - len(pool) / 30)

        def draw():
            if random.random() < p_prior:
                return random.gammavariate(4.7, 0.277)  #prior ~1.3s/apple, sd 0.6
            return random.choice(pool)

        win = 0
        for _ in range(sims):
            first = draw()
            for _ in range(20):
                if first >= since_apple:
                    break
                first = draw()
            first = max(first, since_apple)
            total = t - since_apple + first + sum(draw() for _ in range(n - 1))
            win += total < t3
        return win / sims

    def should_abort(self, apples, t, since_apple):
        #too early to judge, or dumped a lotta runs in a row -> let this one play so it can learn real pace
        if self.min_chance <= 0 or apples >= self.target or apples < 4 or self.streak >= 8:
            return False, 1.0, 0.0
        t3 = self.t3()
        ch = self.chance(apples, t, since_apple, t3)
        return ch < self.min_chance, ch, t3

    def add_run(self, apple_times, dumped=False):
        self.streak = self.streak + 1 if dumped else 0
        prev = 0.0
        for t in apple_times:
            self.durs.append(t - prev)
            prev = t
        if len(apple_times) >= self.target:
            self.times.append(apple_times[self.target - 1])
        self.save()

    #one line for the terminal so you can see what got loaded
    def describe(self):
        saved = self.saved()
        t3 = self.t3()
        if self.min_chance <= 0:
            pace = 'pace restarts OFF (--min-chance 0)'
        else:
            pace = f'pace restarts ON: a run gets dumped once its chance to beat t3 is under {self.min_chance * 100:g}% (after 4 apples)'
        if len(saved) >= self.keep:
            top = ', '.join(f'{t:.2f}s' for t in saved[:self.keep])
            return f'loaded {len(saved)} saved runs from {self.folder}: {top}\nt3 to beat = {t3:.2f}s\n{pace}'
        return (f'{len(saved)} saved runs in {self.folder} (need {self.keep} to set t3), using a guess of {t3:.1f}s for now\n{pace}')
