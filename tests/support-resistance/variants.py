"""Does the main result of levels.py hang on our rules? The same count with other ones. Needs what levels.py needs, and
levels.py itself.

    python3 variants.py

Each row: how often the price turned at real lines (turning points, first test) and at lines nobody draws, once it touched the
line (0 steps before) or one step before it. How often a line bounces moves a
lot from rule to rule, because 5-minute candles hide what came first. The difference between real lines and lines nobody
draws is what counts. Takes less than a minute and writes variants.csv.
"""
import csv
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import levels
from fibonacci import COINS, TRAIL, WEEK, widen, write

VARIANTS = {  # how far highs and lows are moved, step, candles on each side of a turning point
    "as in levels.py": (1, 1, 10),
    "highs and lows as they are": (0, 1, 10),
    "highs and lows moved twice as far": (2, 1, 10),
    "opening and closing prices only": (None, 1, 10),
    "half a step on and back": (1, 0.5, 10),
    "2 steps on and back": (1, 2, 10),
    "3 steps on and back": (1, 3, 10),
    "3 candles on each side": (1, 1, 3),
    "5 candles on each side": (1, 1, 5),
    "20 candles on each side": (1, 1, 20),
}


def one(job):
    title, name = job
    moved, far, side = VARIANTS[title]
    with open(f"{COINS[name]}-5-minute.csv", newline="") as file:
        five = np.array([[float(row[key]) for key in ("open", "high", "low", "close")] for row in csv.DictReader(file)])
    if moved is None:
        opened, close = five[:, 0], five[:, 3]
        five = np.stack([opened, np.maximum(opened, close), np.minimum(opened, close), close], axis=1)
    else:
        five = widen(five, TRAIL[name] * moved)
    found, out = levels.study(five, side=side, far=far), []
    for cases in ("tests", "before"):  # test 1, or 1 step before
        kind, _, real, *_, which, touch, result, _ = found[cases]
        use = (kind == "turning points") & (which == 1) & (result >= 0)
        out.append((touch[use] // WEEK, (result[use] == 1).astype(float), real[use]))
    return out


if __name__ == "__main__":
    jobs = [(title, name) for title in VARIANTS for name in COINS]
    with ProcessPoolExecutor(4) as pool:
        found = dict(zip(jobs, pool.map(one, jobs)))
    rows = []
    for early in (0, 1):
        print(f"\n{early} steps before the line" if early == 0 else "\n1 step before the line")
        for title in VARIANTS:
            pair = [found[title, name][early] for name in COINS]
            for prices, parts in (("Bitcoin and Ether", pair), ("Bitcoin", pair[:1]), ("Ether", pair[1:])):
                numbers = levels.shares(*(np.concatenate(column) for column in zip(*parts)))
                rows.append([early, title, prices, *numbers])
                many, share, _, usual, gap, margin = numbers
                print(f"  {title:<36} {prices:<18} {many:>7,} lines: {share:.1%}, nobody's lines {usual:.1%}, {100 * gap:+.1f} (give or take {100 * margin:.1f})")
    write("variants.csv", ["steps_before", "rule", "prices", "real_lines", "turned", "other_lines", "turned_others", "difference", "margin"], rows)
