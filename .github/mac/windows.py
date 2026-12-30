"""Watches window_child.py from outside: is the last window drawn, and is it gone once closed? Exit 1 when not.

  python windows.py OUT KIND[+KIND] ...     one screenshot each goes to the folder OUT"""
import subprocess
import sys
import time
from pathlib import Path

import Quartz
from PIL import Image

INK = 200  # fewer pixels than this that differ from the background: nothing was drawn


def on_screen(pid):
    info = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, Quartz.kCGNullWindowID)
    return [dict(w["kCGWindowBounds"]) for w in info
            if w["kCGWindowOwnerPID"] == pid and w["kCGWindowBounds"]["Height"] > 60]


def ink(picture, bounds):
    image = Image.open(picture).convert("L")
    scale = image.width / Quartz.CGDisplayBounds(Quartz.CGMainDisplayID()).size.width
    left, top, width, height = (bounds[key] for key in ("X", "Y", "Width", "Height"))
    pixels = image.crop([int(v * scale) for v in (left + 8, top + 34, left + width - 8, top + height - 8)])
    counts = pixels.histogram()
    background = counts.index(max(counts))
    return sum(count for value, count in enumerate(counts) if abs(value - background) > 60)


failed = []
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
for kinds in sys.argv[2:]:
    child = subprocess.Popen([sys.executable, str(Path(__file__).with_name("window_child.py")), kinds],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    child.stdout.readline()
    time.sleep(3)
    shown, picture = on_screen(child.pid), out / f"{kinds.replace('+', '-then-')}.png"
    subprocess.run(["screencapture", "-x", str(picture)], check=True)
    drawn = [ink(picture, bounds) for bounds in shown]
    child.stdout.readline()
    time.sleep(2)
    left = len(on_screen(child.pid))
    errors = child.communicate(timeout=60)[1].strip()
    good = bool(drawn) and min(drawn) >= INK and not left and not errors and child.returncode == 0
    print(f"{'ok    ' if good else 'FAILED'} {kinds}: drawn {drawn}, left on the screen after closing {left}",
          errors[-400:], flush=True)
    if not good:
        failed.append(kinds)
sys.exit(1 if failed else 0)
