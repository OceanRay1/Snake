"""
bot.py - the bot: mirrors the game in a PortalEnv from what's on screen, picks moves w/ astar, presses keys
"""
#import snake
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import os
import time
from collections import deque
from PIL import Image

from src.game.snake import DIRECTIONS, OPPOSITES
from src.game.portal import PortalEnv
from src.algo.portal_astar import astar_portal_agent, direction_to, flood_area, in_bounds
from src.speed_run.vision import Vision, SNAKE_MIN, NEW_HEAD_MIN

RECENT_TAIL_S = 0.15  #cell tail just left still looks blue a sec
PENDING_TTL_S = 0.5  #unused key counts as lost after this
START_STALL_S = 3.0  #game didnt start within this
SURPRISE_POLLS = 8  #unexpected move must stay lit this many polls (~1 tick)
RESYNC_AFTER_S = 0.45  #no events this long while running = lost the head
STALL_S = 1.5  #no movement this long = game over / lost sync
EAT_WAIT_S = 0.065  #after an eat wait this long for the new fruits before picking the exit blind (they show up ~60ms after)


def set_fruits(env, a, b):
    for (x, y) in list(env.fruits):
        env.board[x][y] = 0
    env.fruits = {}
    env.place_pair(a, b)


class Bot:
    def __init__(self, io_, rows, cols, agent=None, log=print, tag='', recorder=None, debug=False, end_after_record=True, pacer=None):
        self.io = io_
        self.vision = Vision(rows, cols)
        self.rows, self.cols = rows, cols
        self.agent = agent or (lambda env: astar_portal_agent(env, tail_margin=1, safe_exit=True, allow_reverse=False))
        self._out = log
        self.tag = tag
        self.rec = recorder
        self.pacer = pacer
        self.apple_times = []
        self.aborted = False
        self.last_pace = 0
        self.debug = debug
        self.end_after_record = end_after_record
        self.t_first_move = None
        self.time25 = None
        self.apples = 0
        self.suicide = False
        self.surprise = 0
        self.user_stop = False
        self.t0 = time.time()
        self.events = []  #timestamped notes (--debug log.txt)
        self.frames = deque(maxlen=80)  #last ~1.3s of screenshots (--debug)
        self.polls = []
        self.eat_pending = False
        self.eaten_old = frozenset()
        self.gone_count = 0
        self.diff_count = 0
        self.resyncs = 0
        self.cur = None
        self.agent_failed = False
        self.t_press = None
        self.eat_t = 0
        self.mismatch = 0
        self.nohead = 0
        self.verify_after = 0
        self.sheets = []
        self.last_resync = 0
        self.move_times = []
        self.env = None
        self.pending = []  #[(dir, time sent)] keys game hasnt used yet
        self.recent_tail = {}  #{cell: until}
        self.prev_fruits = None
        self.last_decide = 0
        self.moves = 0

    def log(self, msg):
        self.note(msg)
        if self.suicide and msg.startswith(('lost sync', 'ate ->', 'new fruits')):  #quiet wind-down after a saved run
            return
        self._out(msg)

    def note(self, msg):
        self.events.append(f'{time.time() - self.t0:7.2f}s {msg}')

    #frames in one picture (half size)
    def sheet(self, frames):
        from PIL import ImageDraw
        if not frames:
            return Image.new('RGB', (10, 10))
        tw, th = frames[0][1].width // 2, frames[0][1].height // 2
        sheet = Image.new('RGB', (tw * 4, th * ((len(frames) + 3) // 4)), (30, 30, 30))
        dr = ImageDraw.Draw(sheet)
        for i, (t, img) in enumerate(frames):
            x, y = (i % 4) * tw, (i // 4) * th
            sheet.paste(img.resize((tw, th)), (x, y))
            dr.rectangle([x, y, x + 60, y + 14], fill=(0, 0, 0))
            dr.text((x + 3, y + 1), f'{t - self.t0:.2f}s', fill=(255, 255, 255))
        return sheet

    def dump_debug(self, folder=None):
        import os
        folder = folder or (f'bot_debug_{self.tag}' if self.tag else 'bot_debug')
        os.makedirs(folder, exist_ok=True)
        for f in os.listdir(folder):
            os.remove(os.path.join(folder, f))
        with open(os.path.join(folder, 'log.txt'), 'w') as fh:
            if self.polls:
                fh.write(f'avg poll {sum(self.polls) / len(self.polls) * 1000:.0f} ms over {len(self.polls)} polls\n')
            fh.write('\n'.join(self.events) + '\n')
        for i, (t, img) in enumerate(self.frames):
            img.save(os.path.join(folder, f'frame_{i:02d}_{t - self.t0:.2f}s.png'))
        last = list(self.frames)[-8:]  #last 8 frames in one picture
        if last:
            self.sheet(last).save(os.path.join(folder, 'contact_sheet.png'))
        for label, im in self.sheets[-6:]:  #screen right before each recovery
            im.save(os.path.join(folder, f'{label}.png'))
        self._out(f'saved {folder}/ . if the run went wrong, send me log.txt and contact_sheet.png from that folder')

    #start state
    #wait for len 3 snake + 1 fruit pair then mirror it
    def initial_sync(self, timeout=10):
        t_end = time.time() + timeout
        seen = None
        while time.time() < t_end:
            blue, fruits = self.vision.parse(self.io.grab())
            snake = Vision.start_snake(blue)
            if snake and len(fruits) == 2:
                cur = (tuple(snake), tuple(sorted(fruits)))
                if cur == seen:
                    break
                seen = cur
            time.sleep(0.05)
        else:
            raise SystemExit('could not read a starting board (3 snake cells + 2 fruits). is the game on its start screen with the '
                             'whole board visible - not covered by the Terminal window? run with --calibrate to see what the bot sees')

        snake = list(snake)  #tail ... head, facing right
        env = PortalEnv(rows=self.rows, cols=self.cols)
        env.setup()
        for x in range(self.rows):
            for y in range(self.cols):
                env.board[x][y] = 0
        env.fruits = {}
        s = env.gamesnake
        s.past = deque(snake)
        s.head = snake[-1]
        s.size = 3
        s.direction = 'right'
        for (x, y) in snake:
            env.board[x][y] = 1
        env.place_pair(*sorted(fruits))
        self.env = env
        self.prev_fruits = frozenset(fruits)
        self.log(f'start: snake {snake}, fruits {sorted(fruits)}')

    #tracking
    #next move dir: unused key we pressed, else straight
    def expected_dir(self):
        if self.pending:
            return self.pending[0][0]
        return self.env.gamesnake.direction

    def next_head(self, blue, img=None):
        env = self.env
        hx, hy = env.gamesnake.head
        body = set(env.gamesnake.past)
        now = time.time()
        cands = []
        for d, (dx, dy) in DIRECTIONS.items():
            n = (hx + dx, hy + dy)
            if not (0 <= n[0] < self.rows and 0 <= n[1] < self.cols):
                continue
            if n in body or n in env.fruits or self.recent_tail.get(n, 0) > now:
                continue
            if blue.get(n, 0) >= NEW_HEAD_MIN:
                #body cell can look as blue as head, only head has eyes
                if img is not None and self.vision.white_count(img, n) < 3:
                    continue
                cands.append((blue[n], n, d))
        if not cands:
            return None
        #next move dir is known from our keys (or straight), a turning head swings its eyes into neighbor cells = fake move
        #so prefer expected cell, only believe a surprise if it stays lit a full tick
        exp = self.expected_dir()
        if cands:
            if any(c[2] == exp for c in cands):
                self.surprise = 0
                return exp
            self.surprise += 1
            if self.surprise < SURPRISE_POLLS:
                return None
            self.surprise = 0
        else:
            self.surprise = 0
        cands.sort(reverse=True)
        if len(cands) > 1 and cands[0][0] - cands[1][0] <= 1:
            #turn lights 2 neighbors equally, go w/ pressed key or straight
            pref = self.pending[0][0] if self.pending else env.gamesnake.direction
            for c in cands[:2]:
                if c[2] == pref:
                    return pref
            return None  #not clear yet
        return cands[0][2]

    def mirror_step(self, d):
        if d not in DIRECTIONS:
            self.note(f'ignored an invalid mirror step {d!r}')
            return False
        env = self.env
        tail = env.gamesnake.past[0]
        env.step(d)
        if tail not in env.gamesnake.past:
            self.recent_tail[tail] = time.time() + RECENT_TAIL_S
        self.moves += 1
        self.move_times.append(time.time())
        if self.t_first_move is None:
            self.t_first_move = time.time()
        self.note(f'move {d} -> head {env.gamesnake.head}, size {env.gamesnake.size}')
        #key we sent got used, drop it if it matches
        if self.pending and self.pending[0][0] == d:
            self.pending.pop(0)
        return True

    #fruit pair changed but head isnt next to an old fruit, missed a move or 2: shortest free path (<=3) to old fruit
    def catch_up(self, old, max_depth=3):
        env = self.env
        head = env.gamesnake.head
        body = set(env.gamesnake.past)
        best = None
        for goal in old:
            q = deque([(head, [])])
            seen = {head}
            while q:
                cur, path = q.popleft()
                if cur == goal:
                    if best is None or len(path) < len(best[0]):
                        best = (path, goal)
                    break
                if len(path) >= max_depth:
                    continue
                for d, (dx, dy) in DIRECTIONS.items():
                    n = (cur[0] + dx, cur[1] + dy)
                    if n in seen or not (0 <= n[0] < self.rows and 0 <= n[1] < self.cols):
                        continue
                    if n in body or (n in old and n != goal):
                        continue
                    seen.add(n)
                    q.append((n, path + [d]))
        return best

    #lost track of head: re-find from eyes + rebuild body by walking blue cells
    def resync(self, img, blue, fruits):
        env = self.env
        head = self.vision.find_head(img, blue)
        if not head or head == env.gamesnake.head:
            return False
        s_cells = {c for c, n in blue.items() if n >= SNAKE_MIN} | {head}
        walk, seen, cur, prefer = [head], {head}, head, None
        while len(walk) < env.gamesnake.size:
            nxt = [(cur[0] + dx, cur[1] + dy) for dx, dy in DIRECTIONS.values()]
            nxt = [n for n in nxt if n in s_cells and n not in seen]
            if not nxt:
                break
            if prefer:
                nxt.sort(key=lambda n: (n[0] - cur[0], n[1] - cur[1]) != prefer)  #keep straight if possible
            n = nxt[0]
            prefer = (n[0] - cur[0], n[1] - cur[1])
            walk.append(n)
            seen.add(n)
            cur = n
        far = [c for c in env.gamesnake.past if c in s_cells and c not in seen]  #older body we cant walk to
        new_past = (far + list(reversed(walk)))[-env.gamesnake.size:]
        for (x, y) in env.gamesnake.past:
            env.board[x][y] = 0
        for (x, y) in new_past:
            env.board[x][y] = 1
        snake = env.gamesnake
        self.note(f'RESYNC: mirror head {snake.head} -> {head} (walked {len(walk)} cells, {len(far)} older body cells kept)')
        snake.past = deque(new_past)
        snake.head = head
        if len(walk) > 1 and abs(walk[1][0] - head[0]) + abs(walk[1][1] - head[1]) == 1:
            snake.direction = direction_to(walk[1], head) or snake.direction
        self.pending = []
        cur_f = frozenset(fruits)
        if len(cur_f) == 2 and not (cur_f & set(new_past)):
            self.clear_fruits()
            set_fruits(env, *sorted(cur_f))
            self.eat_pending = False
        self.verify_after = time.time() + 0.3
        self.moves = max(self.moves, 2)  #game is running (first moves prob missed)
        if self.t_first_move is None and self.t_press:
            self.t_first_move = self.t_press + 0.55  #game starts moving ~.5s after the key
        if self.debug:
            self.sheets.append((f'resync{len(self.sheets) + 1}', self.sheet(list(self.frames)[-60::8])))
        self.log(f'lost sync - re-found the head at {head}')
        return True

    #before a key press: do eyes agree w/ mirror head? if not re-find first
    def confirm_head(self):
        if not self.cur or self.eat_pending or time.time() < self.verify_after or not self.moves:
            return
        img, blue, fruits = self.cur
        head = self.env.gamesnake.head
        near = {c: n for c, n in blue.items() if abs(c[0] - head[0]) + abs(c[1] - head[1]) <= 4}
        h = self.vision.find_head(img, near)
        if h and abs(h[0] - head[0]) + abs(h[1] - head[1]) >= 2:
            self.note(f'before pressing: eyes at {h} but mirror head {head} -> re-finding the head first')
            self.resync(img, blue, fruits)

    #every poll: eyes vs mirror head, re-find if off for a few polls
    def verify(self, img, blue, fruits):
        env = self.env
        now = time.time()
        if self.eat_pending or now < self.verify_after or not env.gamestate or self.t_press is None:
            return False
        if not self.moves and now - self.t_press < 0.9:  #very start, game needs a sec
            return False
        head = env.gamesnake.head
        near = {c: n for c, n in blue.items() if abs(c[0] - head[0]) + abs(c[1] - head[1]) <= 4}
        h = self.vision.find_head(img, near)
        if h is None:
            self.nohead += 1
            self.mismatch = 0
        elif abs(h[0] - head[0]) + abs(h[1] - head[1]) >= 2:
            self.mismatch += 1
            self.nohead = 0
        else:
            self.mismatch = self.nohead = 0
            return False
        if self.mismatch >= 3 or self.nohead >= 8:
            self.note(f'verify: eyes at {h} but mirror head {head} (mismatch {self.mismatch}, no eyes {self.nohead})')
            self.mismatch = self.nohead = 0
            return self.resync(img, blue, fruits)
        return False

    def clear_fruits(self):
        env = self.env
        for (x, y) in list(env.fruits):
            env.board[x][y] = 0
        env.fruits = {}

    #both old fruits vanished = ate one. mirror it now (head jumps to twin), dont wait for new fruits (they grow in slow)
    def begin_eat(self, old):
        env = self.env
        head = env.gamesnake.head
        if head in old or not old:  #mirror confused (head on a fruit), dont guess
            self.note(f'not treating this as an eat: head {head} is on a fruit cell / no fruits known (old {sorted(old)})')
            return False
        near = [f for f in old if abs(f[0] - head[0]) + abs(f[1] - head[1]) == 1]
        if len(near) > 1:
            ahead = DIRECTIONS[env.gamesnake.direction]
            near = [f for f in near if (f[0] - head[0], f[1] - head[1]) == ahead] or near
        if not near:
            found = self.catch_up(old)
            if not found:
                return False
            path, goal = found
            if not path:
                return False
            self.note(f'missed {len(path) - 1} move(s) before the fruit, catching up: {path}')
            for d in path[:-1]:
                self.mirror_step(d)
            head = env.gamesnake.head
            near = [goal]
        step_dir = direction_to(head, near[0])
        if not step_dir or not self.mirror_step(step_dir):  #mirror teleports + grows
            return False
        self.recent_tail[near[0]] = time.time() + 0.1  #head still slides into that cell a moment
        self.clear_fruits()  #new pair unknown till it shows up
        self.apples = env.gamesnake.size - 3
        if self.t_first_move:
            self.apple_times.append(time.time() - self.t_first_move)
        if self.rec and self.rec.active and self.t_first_move:
            if self.apples == self.rec.target:
                self.time25 = time.time() - self.t_first_move
                self.log(f'{self.apples} apples in {self.time25:.2f}s')
            if self.apples >= self.rec.until:
                self.finish_recording()
        self.verify_after = time.time() + 0.45  #head still sliding into fruit
        self.eat_pending = True
        self.eat_t = time.time()
        self.eaten_old = frozenset(old)
        self.log(f'ate -> size {env.gamesnake.size}, head {env.gamesnake.head} (waiting for the new fruits)')
        return True

    #sync mirror w/ screen, True if game advanced
    def update(self, blue, fruits, img=None):
        env = self.env
        progressed = False

        #1) head moves (loop in case a tick was missed)
        for _ in range(3):
            d = self.next_head(blue, img)
            if not d:
                break
            self.mirror_step(d)
            progressed = True

        #2) fruits
        cur = frozenset(fruits)
        stable = (cur == self.prev_fruits and len(cur) == 2)
        self.prev_fruits = cur
        old = set(env.fruits)

        body = set(env.gamesnake.past)
        plausible = stable and not (cur & body)  #real pair is never inside snake
        if self.eat_pending:
            if plausible and cur != self.eaten_old:  #new pair showed up
                set_fruits(env, *sorted(cur))
                self.eat_pending = False
                progressed = True
                self.log(f'new fruits {sorted(cur)}')
        else:
            gone = bool(old) and not (old & cur)  #neither old fruit visible
            self.gone_count = self.gone_count + 1 if gone else 0
            #fallback: new pair sat on screen a while, never saw old one vanish
            self.diff_count = self.diff_count + 1 if (plausible and old and cur != old) else 0
            if self.gone_count >= 2 or self.diff_count >= 4:
                self.gone_count = self.diff_count = 0
                if self.begin_eat(old):  #only starts the wait, new pair applied above
                    progressed = True
        return progressed

    #acting
    def finish_recording(self):
        if not (self.rec and self.rec.active):
            return
        if self.time25 is None:
            self.rec.discard()
            return
        self.rec.finish(self.time25, self.apples)
        if self.end_after_record:
            self.suicide = True  #run is on tape, end it so the next can start

    #steer at nearest wall (never a reversal) to end the game fast
    def suicide_move(self):
        env = self.env
        hx, hy = env.gamesnake.head
        dist = {'up': hx, 'down': self.rows - 1 - hx, 'left': hy, 'right': self.cols - 1 - hy}
        cur = env.gamesnake.direction
        opts = [d for d in dist if d != OPPOSITES.get(cur)]
        return min(opts, key=lambda d: (dist[d], d != cur))

    #exit move when we cant see the new fruits yet: most room, then toward the board center (fruits spawn anywhere >3 away), then straight
    def blind_move(self):
        env = self.env
        hx, hy = env.gamesnake.head
        body = set(env.gamesnake.past)
        cur = env.gamesnake.direction
        cx, cy = self.rows // 2, self.cols // 2
        best, best_key = None, None
        for d, (dx, dy) in DIRECTIONS.items():
            if d == OPPOSITES.get(cur):
                continue
            n = (hx + dx, hy + dy)
            if not in_bounds(env, *n) or n in body:
                continue
            key = (flood_area(env, n, body | {(hx, hy)}), -(abs(n[0] - cx) + abs(n[1] - cy)), d == cur)
            if best_key is None or key > best_key:
                best, best_key = d, key
        return best or cur

    #is going straight on for a tick safe (so a late key isnt a crash)
    def straight_safe(self):
        env = self.env
        hx, hy = env.gamesnake.head
        dx, dy = DIRECTIONS[env.gamesnake.direction]
        n = (hx + dx, hy + dy)
        return in_bounds(env, *n) and n not in set(env.gamesnake.past)

    #run agent, fall back to built in one if a custom one crashes
    def safe_agent(self, env):
        if not env.fruits:
            return self.blind_move()
        try:
            return self.agent(env)
        except Exception as e:
            if not self.agent_failed:
                self.agent_failed = True
                self.log(f'your agent raised {e!r} on the mirror env - using the built-in agent instead')
            return astar_portal_agent(env, tail_margin=1, safe_exit=True, allow_reverse=False)

    def decide(self):
        env = self.env
        now = time.time()
        self.pending = [p for p in self.pending if now - p[1] < PENDING_TTL_S]
        self.last_decide = now
        if self.pending or not env.gamestate:
            return
        if self.moves < 2 and not self.suicide:  #let snake get going first, early keys get used late
            return
        if self.eat_pending and not self.suicide and now - self.eat_t < EAT_WAIT_S and self.straight_safe():
            return  #new fruits usually show up in ~60ms, worth the wait
        self.confirm_head()
        act = self.suicide_move() if self.suicide else self.safe_agent(env)
        if act and act != env.gamesnake.direction:
            self.io.press(act)
            self.pending.append((act, now))
            self.note(f'PRESS {act} (head {env.gamesnake.head}, heading {env.gamesnake.direction})')

    def run(self, max_seconds=None):
        self.initial_sync()
        if self.rec:
            self.rec.begin()
        focus = getattr(self.io, 'focus', None)
        if focus:
            focus()  #click game so browser (not terminal) gets the keys
            time.sleep(0.4)
        self.io.press('right')  #first arrow starts the game
        t_start = last_event = self.t_press = time.time()
        tries = 1
        while True:
            now = time.time()
            if max_seconds and now - t_start > max_seconds:
                self.log('time limit reached')
                break
            if self.pacer and not self.suicide and self.t_first_move and now - self.last_pace > 0.4:
                self.last_pace = now
                t = now - self.t_first_move
                last = self.apple_times[-1] if self.apple_times else 0.0
                bad, ch, t3 = self.pacer.should_abort(self.apples, t, t - last)
                if bad:
                    self.aborted = self.suicide = True
                    if self.rec and self.rec.active:
                        self.rec.discard()
                    self.log(f'{self.apples} apples in {t:.1f}s, {ch * 100:.1f}% to beat {t3:.1f}s - restarting')
            mm = getattr(self.io, 'mouse_moved', None)
            if mm and mm():
                self.user_stop = True
                self.log('mouse moved - stopping (that is the stop signal)')
                break
            if now - last_event > (STALL_S if self.moves else START_STALL_S):
                if self.moves == 0:
                    self.log('the game never started - the arrow key did not reach the browser. click the browser window '
                             'during the countdown, and check Terminal has Accessibility permission (see instructions)')
                elif self.aborted:
                    self.log('run dumped (unlucky), restarting')
                elif self.suicide:
                    self.log('run finished (ended on purpose after the video was saved)')
                else:
                    self.log('no movement - game over (or the bot lost sync)')
                try:
                    self.io.grab().save('debug_stall.png')
                    self.log('saved debug_stall.png (what the bot saw when it stopped)')
                except Exception:
                    pass
                break
            if self.moves == 0 and tries < 4 and now - last_event > 1.6 * tries:
                tries += 1  #nothing moved, key prob went to wrong window
                self.log(f'game has not started, clicking the board and pressing Right again (try {tries})')
                if focus:
                    focus()
                    time.sleep(0.3)
                self.io.press('right')
            t_poll = time.time()
            img = self.io.grab()
            if self.debug:
                self.frames.append((t_poll, img))
            if self.rec and self.rec.active:
                t_game = (t_poll - self.t_first_move) if self.t_first_move else 0.0
                self.rec.add(getattr(self.io, 'last_wide', None) or img, f'apples {self.apples}  bot {t_game:.1f}s')
            blue, fruits = self.vision.parse(img)
            self.polls.append(time.time() - t_poll)
            self.cur = (img, blue, fruits)
            if self.update(blue, fruits, img):
                last_event = time.time()
                self.decide()
            elif self.verify(img, blue, fruits):
                self.resyncs += 1
                last_event = time.time()
                self.decide()
            elif ((self.moves or time.time() - self.t_press > 0.9) and not self.eat_pending
                  and time.time() - last_event > RESYNC_AFTER_S
                  and self.resyncs < 6 and time.time() - self.last_resync > 1.0):
                self.last_resync = time.time()
                if self.resync(img, blue, fruits):
                    self.resyncs += 1
                    last_event = time.time()
                    self.decide()
            elif self.eat_pending and not self.pending and time.time() - self.eat_t >= EAT_WAIT_S and time.time() - self.last_decide > 0.02:
                self.decide()  #wait is over, new fruits still not seen: exit blind
            elif not self.pending and time.time() - self.last_decide > 0.25:
                self.decide()
            if not self.env.gamestate:
                #mirror says dead but screen shows a snake elsewhere, mirror is wrong not the game: re-find head
                if self.resyncs < 6 and self.resync(img, blue, fruits):
                    self.env.gamestate = True
                    self.resyncs += 1
                    last_event = time.time()
                    self.decide()
                    continue
                self.log('mirror says the snake died')
                break
        s = self.env.gamesnake
        self.log(f'done: size {s.size}, {self.moves} moves, {time.time() - t_start:.1f}s')
        if self.polls:
            self.log(f'average poll {sum(self.polls) / len(self.polls) * 1000:.0f} ms (the bot must see a move and press a key within one game tick)')
        gaps = sorted(b - a for a, b in zip(self.move_times, self.move_times[1:]) if b - a < 1)
        if gaps:
            self.log(f'median time between moves {gaps[len(gaps) // 2] * 1000:.0f} ms (that is the game tick)')
        if self.rec and self.rec.active:
            self.finish_recording() if self.time25 is not None else self.rec.discard()
        if self.pacer:
            self.pacer.add_run(self.apple_times, self.aborted)
        if self.debug:
            self.dump_debug()
        return s.size
