"""
screen.py - screenshots + real key presses (the bot never touches the browser) and the video recorder
"""
#import snake
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import os
import time
from PIL import Image

from src.speed_run.vision import Vision


#records screen (board + header w/ timer) to mp4, keeps fastest runs to target apples
#encodes on a thread so it never blocks the bot
class Recorder:
    def __init__(self, folder='best_runs', keep=3, fps=30, target=25, until=26):
        self.folder, self.keep, self.fps, self.target, self.until = folder, keep, fps, target, until
        self.path = None
        self.q = None
        self.thread = None
        self.last = 0
        self.written = 0
        self.backend = self.find_backend()

    @staticmethod
    def find_backend():
        try:
            import imageio.v2 as iio  #noqa
            import imageio_ffmpeg  #noqa
            return 'imageio'
        except Exception:
            pass
        try:
            import cv2  #noqa
            return 'cv2'
        except Exception:
            return None

    @property
    def active(self):
        return self.path is not None

    def begin(self):
        import queue
        import threading
        os.makedirs(self.folder, exist_ok=True)
        self.path = os.path.join(self.folder, '_recording.mp4')
        self.last, self.written = 0, 0
        self.q = queue.Queue(maxsize=150)
        self.thread = threading.Thread(target=self._worker, args=(self.q, self.path), daemon=True)
        self.thread.start()

    #frames get dropped if the encoder falls behind
    def add(self, img, label=''):
        if not self.active or img is None:
            return
        now = time.time()
        if now - self.last < 1.0 / self.fps:
            return
        self.last = now
        try:
            self.q.put_nowait((img, label))
        except Exception:
            pass

    def _worker(self, q, path):
        writer = None
        while True:
            item = q.get()
            if item is None:
                break
            img, label = item
            try:
                w, h = img.size
                w, h = w - w % 2, h - h % 2  #codecs want even sizes
                frame = img.crop((0, 0, w, h)) if (w, h) != img.size else img.copy()
                if label:
                    from PIL import ImageDraw
                    dr = ImageDraw.Draw(frame)
                    dr.rectangle([0, 0, 6 * len(label) + 8, 14], fill=(0, 0, 0))
                    dr.text((4, 1), label, fill=(255, 255, 255))
                import numpy as np
                arr = np.asarray(frame)
                if writer is None:
                    if self.backend == 'imageio':
                        import imageio.v2 as iio
                        writer = iio.get_writer(path, fps=self.fps, codec='libx264', quality=6, pixelformat='yuv420p',
                                                macro_block_size=1, ffmpeg_log_level='error',
                                                output_params=['-preset', 'ultrafast'])
                    else:
                        import cv2
                        writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*'mp4v'), self.fps, (w, h))
                if self.backend == 'imageio':
                    writer.append_data(arr)
                else:
                    writer.write(arr[:, :, ::-1])
                self.written += 1
            except Exception:
                pass
        if writer is not None:
            try:
                writer.close() if self.backend == 'imageio' else writer.release()
            except Exception:
                pass

    #wait till file is fully written
    def close(self):
        if self.q is not None:
            self.q.put(None)
            self.thread.join(timeout=60)
            self.q = self.thread = None

    def discard(self):
        self.close()
        if self.path and os.path.exists(self.path):
            os.remove(self.path)
        self.path = None

    #keep run named by its time, delete all but the fastest keep
    def finish(self, secs, apples):
        self.close()
        if not self.path or not os.path.exists(self.path) or self.written == 0:
            self.discard()
            return None
        name = f'run_{secs:07.3f}s_{apples}apples_{time.strftime("%H%M%S")}.mp4'
        final = os.path.join(self.folder, name)
        os.replace(self.path, final)
        self.path = None
        board = self.leaderboard()
        for fname in board[self.keep:]:
            os.remove(os.path.join(self.folder, fname))
        kept = board[:self.keep]
        print(f'\n  saved {final}')
        print(f'  fastest runs to {self.target} apples:')
        for i, f in enumerate(kept, 1):
            print(f'    {i}. {self.secs_of(f):.2f}s   {f}' + ('   <- this run' if f == name else ''))
        if name not in kept:
            print('    (this run was slower than the top', self.keep, 'so its video was deleted)')
        return name

    @staticmethod
    def secs_of(fname):
        import re
        m = re.match(r'run_(\d+\.\d+)s_', fname)
        return float(m.group(1)) if m else 1e9

    def leaderboard(self):
        files = [f for f in os.listdir(self.folder) if f.startswith('run_') and f.endswith('.mp4')]
        return sorted(files, key=self.secs_of)


#screenshots (mss) + real key presses (pyautogui), never touches the browser
class ScreenIO:
    def __init__(self, mouse_stop=False):
        import mss
        import pyautogui
        pyautogui.PAUSE = 0
        self.pg = pyautogui
        self.sct = mss.mss()
        self.mon = self.sct.monitors[1]  #main display
        self.region = None
        self.wide = None
        self.crop_box = None
        self.last_wide = None
        self.park = None  #where the bots last click left the mouse
        self.mouse_stop = mouse_stop  #--mouse-stop: moving the mouse stops the bot

    #mouse moved off where the bot left it = stop
    def mouse_moved(self):
        if not self.mouse_stop or self.park is None:
            return False
        p = self.pg.position()
        return abs(p.x - self.park.x) + abs(p.y - self.park.y) > 80

    def shot(self, region=None):
        s = self.sct.grab(region or self.mon)
        return Image.frombytes('RGB', s.size, s.bgra, 'raw', 'BGRX')

    #find green board on screen
    def locate(self):
        img = self.shot()
        img.save('screen_raw.png')
        scale = img.width / self.mon['width']  #retina = 2 px per point
        f = Vision.find_field(img, stride=4)  #coarse search of whole screen...
        if not f:
            raise SystemExit('could not find the green board on screen (saved screen_raw.png). is the game visible, '
                             'not covered by the terminal or another window?')
        pad = 12  #...then exact pass around it
        ox, oy = max(0, f[0] - pad), max(0, f[1] - pad)
        g = Vision.find_field(img.crop((ox, oy, min(img.width, f[2] + pad), min(img.height, f[3] + pad))), stride=1)
        if g:
            f = (g[0] + ox, g[1] + oy, g[2] + ox, g[3] + oy)
        l, t, r, b = f
        self.region = {'left': self.mon['left'] + l / scale, 'top': self.mon['top'] + t / scale,
                       'width': (r - l) / scale, 'height': (b - t) / scale}
        #wider region for video: board + header (timer) above it
        bw, bh = self.region['width'], self.region['height']
        mon = self.mon
        wl = max(mon['left'], self.region['left'] - 0.08 * bw)
        wt = max(mon['top'], self.region['top'] - 0.22 * bh)
        wr = min(mon['left'] + mon['width'], self.region['left'] + bw * 1.08)
        wb = min(mon['top'] + mon['height'], self.region['top'] + bh * 1.07)
        self.wide = {'left': wl, 'top': wt, 'width': wr - wl, 'height': wb - wt}
        wimg = self.shot(self.wide)
        g = Vision.find_field(wimg, stride=3)
        if not g:
            raise SystemExit('found the board but could not capture it cleanly (saved screen_raw.png)')
        pad = 6
        ox, oy = max(0, g[0] - pad), max(0, g[1] - pad)
        g2 = Vision.find_field(wimg.crop((ox, oy, min(wimg.width, g[2] + pad), min(wimg.height, g[3] + pad))), stride=1)
        if g2:
            g = (g2[0] + ox, g2[1] + oy, g2[2] + ox, g2[3] + oy)
        self.crop_box = g  #board pos inside wide capture
        self.last_wide = wimg
        chk = self.grab()
        g = Vision.find_field(chk)
        if not g or (g[2] - g[0]) * (g[3] - g[1]) < 0.9 * chk.width * chk.height:
            raise SystemExit('found the board but could not capture it cleanly (saved screen_raw.png)')
        print(f'screen {img.size}, scale {scale:g}; board found: {self.region["width"]:.0f}x{self.region["height"]:.0f} pts')

    def grab(self):
        wide = self.shot(self.wide)
        self.last_wide = wide  #recorder uses this
        return wide.crop(self.crop_box)

    #click dark green border left of board (gives chrome the keys, doesnt press anything)
    def focus(self):
        r = self.region
        self.pg.click(r['left'] - 8, r['top'] + r['height'] / 2)
        self.park = self.pg.position()

    def click_center(self):
        r = self.region
        self.pg.click(r['left'] + r['width'] / 2, r['top'] + r['height'] / 2)
        self.park = self.pg.position()

    def press(self, direction):
        self.pg.press(direction)
