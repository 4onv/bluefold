"""Two tools folders do not see each other's lock. So look for any other training on this computer first."""

import re
import subprocess
import time

TRAINING = re.compile(r"service\.worker( |$)|trl/scripts/|mlx_lm\.lora|axolotl\.cli\.train|train\.py train")


def training():
    text = subprocess.run(["ps", "-axo", "command="], capture_output=True, text=True).stdout
    return [x for x in text.splitlines() if TRAINING.search(x)]


def wait(seconds=5, most=3600):
    """Return when nothing has been training for some seconds in a row."""
    quiet, end = 0, time.monotonic() + most
    while quiet < seconds:
        if time.monotonic() > end:
            raise SystemExit("Another training run is still going on: " + training()[0][:200])
        quiet = 0 if training() else quiet + 1
        time.sleep(1)
