"""Every single touch behind the bounce rates in our Fibonacci test, with its time.

Needs numpy, fibonacci.py and the two price files in the same folder:

    python3 touches.py            61.8%, the golden ratio, and 56%, a line nobody draws
    python3 touches.py 50 70      or any lines from 10% to 95%

fibonacci.py explains how the lines are drawn. Here a row is one touch: the time (UTC) of the 5-minute candle that got to
the line, the coin, the chart on which the line was drawn, the line, and whether the price bounced. 1: it went 10 points of
the move back before it went 10 points on. 0: it went on first. When one candle did both, the touch is left out.

The rows stand in the order in which they happened. Takes a few seconds and writes touches.csv.
"""
import csv
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import fibonacci as test


def touches(job):
    name, levels = job
    with open(f"{test.COINS[name]}-5-minute.csv", newline="") as file:
        times = [row["time"] for row in csv.DictReader(file)]
    five, last, rows = test.read(name), len(times) - 1, []
    for place, (minutes, chart) in enumerate(test.CHARTS.items()):
        count = minutes // 5
        lines = test.draw(test.longer(five, count))
        way, size = np.sign(lines.zero - lines.full), np.abs(lines.zero - lines.full)
        market = test.Market(five, way > 0)
        start, turn = np.minimum((lines.known + 1) * count, last), np.minimum((lines.end + 1) * count, last)
        passed = 100 * way * (lines.zero - market.deepest(turn, np.maximum(start - 1, turn))) / size
        new, gone = market.forward(start, lines.zero), market.back(start, lines.full)
        over = (start < last) & (np.minimum(new, gone) <= last)
        for level in levels:
            price = lines.zero - way * level / 100 * size
            touch = market.back(start, price)
            at = np.minimum(touch, last)
            up, down = price + way * test.BOUNCE / 100 * size, price - way * test.BOUNCE / 100 * size
            through, returned = way * (five[at, np.where(way > 0, 2, 1)] - down) <= 0, way * (five[at, 3] - up) >= 0  # in the very candle that touched it
            good, bad = market.forward(np.minimum(at + 1, last), up), market.back(np.minimum(at + 1, last), down)
            clear = over & (passed < level) & (touch < new) & np.where(through | returned, through != returned, good != bad)
            bounced = np.where(through | returned, returned, good < bad)
            rows += [(times[i], test.COINS[name].title(), place, chart, level, int(b)) for i, b in zip(at[clear].tolist(), bounced[clear])]
    return rows


if __name__ == "__main__":
    wanted = [float(level) for level in sys.argv[1:]] or [61.8, 56.0]
    with ProcessPoolExecutor(2) as pool:
        rows = sorted((row for part in pool.map(touches, [(name, wanted) for name in test.COINS]) for row in part), key=lambda row: row[:5])
    with open("touches.csv", "w", newline="") as file:
        out = csv.writer(file, lineterminator="\n")
        out.writerow(["time", "coin", "chart", "line", "bounced"])
        out.writerows((time, coin, chart, f"{level:g}", bounced) for time, coin, _, chart, level, bounced in rows)
    for level in wanted:
        found = [row[5] for row in rows if row[4] == level]
        print(f"{level:g}%: {len(found):,} touches, {sum(found):,} bounced, {100 * sum(found) / len(found):.1f}%")
