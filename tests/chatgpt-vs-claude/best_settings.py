"""What "the best settings" are worth when prices are pure chance. Needs numpy: python3 best_settings.py

1,000 times: find the best pair of average lengths on one random file, then trade that pair on the next.
Then the pair the assistants liked most, 40 and 114, on 1,000 other random files. Takes about a minute.
"""
from concurrent.futures import ProcessPoolExecutor
from statistics import mean

import numpy as np

from random_prices import make

FEE = 0.001
TRIES = 1000
FAST = range(3, 61)
SLOW = [*range(4, 61), *range(65, 201, 5)]
PAIRS = [(fast, slow) for fast in FAST for slow in SLOW if slow > fast]


def prices(number):
    rows = make(number)
    return np.array([float(row[1]) for row in rows]), np.array([float(row[4]) for row in rows])


def average(closes, length):
    weight, values = 2 / (length + 1), np.empty_like(closes)
    values[0] = closes[0]
    for i in range(1, len(closes)):
        values[i] = values[i - 1] + weight * (closes[i] - values[i - 1])
    return values


def result(opens, closes, fast, slow):
    """What 10,000 becomes. A cross at one close is traded at the next open."""
    side = np.sign(fast - slow)
    up, down = (side[1:] > 0) & (side[:-1] <= 0), (side[1:] < 0) & (side[:-1] >= 0)
    money, bought = 10_000.0, None
    for i in np.flatnonzero(up | down):
        if i + 2 >= len(opens):
            break
        if up[i] and bought is None:
            bought = opens[i + 2]
        elif down[i] and bought is not None:
            money, bought = money * opens[i + 2] / bought * (1 - FEE) ** 2, None
    if bought is not None:
        money *= closes[-1] / bought * (1 - FEE) ** 2
    return money


def pick_then_trade(number):
    opens, closes = prices(200_000 + 2 * number)
    lines = {length: average(closes, length) for length in {*FAST, *SLOW}}
    best, fast, slow = max((result(opens, closes, lines[f], lines[s]), f, s) for f, s in PAIRS)
    opens, closes = prices(200_001 + 2 * number)
    return best, result(opens, closes, average(closes, fast), average(closes, slow))


def favourite(number):
    opens, closes = prices(100_001 + number)
    return result(opens, closes, average(closes, 40), average(closes, 114))


def show(name, balances):
    won = 100 * sum(balance > 10_000 for balance in balances) / len(balances)
    print(f"{name:<42} average {mean(balances):>7,.0f}   made money in {won:.1f}% of {len(balances):,}")


if __name__ == "__main__":
    opens, closes = prices(5)  # the file the assistants had
    lines = {length: average(closes, length) for length in {*FAST, *SLOW}}
    ours = [result(opens, closes, lines[f], lines[s]) for f, s in PAIRS]
    print(f"On random-prices.csv {sum(x > 10_000 for x in ours):,} of {len(PAIRS):,} pairs made money. The best: {max(ours):,.0f}")
    with ProcessPoolExecutor() as pool:
        picked, later = zip(*pool.map(pick_then_trade, range(TRIES), chunksize=10))
        show("Best pair, on the prices it was picked on", picked)
        show("The same pair, on new prices", later)
        show("40 and 114, on new prices", list(pool.map(favourite, range(TRIES), chunksize=10)))
