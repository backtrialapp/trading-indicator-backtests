"""Why fibonacci.py moves the highs and lows of our candles a little, and by how much.

Needs numpy, fibonacci.py and the two price files in the same folder:

    python3 trail.py

Our prices come from two pools on the Ethereum blockchain that take a fee of 0.05%. When the market moves, nobody trades
in a pool until its price is wrong by more than the fee. So a pool's price trails the market: after a fall it is up to
0.05% too high, after a rise up to 0.05% too low. For an order that waits at an exact price, on a small move, this counts.

This program makes prices for Bitcoin and Ether that move by pure chance, as fast as the real ones and as much in step,
and reads them through two such pools. In pure chance prices every trade must win as often as its distances say. It does
in the market's own prices. In the pools' prices it wins less often, and with the highs and lows moved it is right again.
Takes about a minute.
"""
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import fibonacci as test

POOL_FEE = 0.0005
STEPS = 30  # in five minutes
RUNS = 4
WAYS = ["the market", "the pools", "the pools, with highs and lows moved"]


def speed():
    """How far the two coins move in five minutes, worked out from their hourly moves, and how much they move together."""
    hourly = []
    for name in test.COINS:
        with open(f"{test.COINS[name]}-5-minute.csv") as file:
            close = np.array([float(row.split(",")[4]) for row in list(file)[1:]])
        hourly.append(np.diff(np.log(close[::12])))
    return *(moves.std() / 12**0.5 for moves in hourly), np.corrcoef(hourly)[0, 1]


def pool(market):
    """The logarithm of a pool's price: it stays where it is until the market is further away than the fee."""
    now, price = market[0], np.empty(len(market))
    for i, value in enumerate(market.tolist()):
        now = min(max(now, value - POOL_FEE), value + POOL_FEE)
        price[i] = now
    return price


def candles(line):
    path = np.exp(line).reshape(-1, STEPS)
    opened = np.append(1.0, path[:-1, -1])
    return np.stack([opened, np.maximum(opened, path.max(axis=1)), np.minimum(opened, path.min(axis=1)), path[:, -1]], axis=1)


def run(seed):
    random, (bitcoin, ether, together) = np.random.default_rng(seed), speed()
    test.CHARTS = {5: "5 minutes", 15: "15 minutes"}
    busy = np.repeat(np.exp(random.normal(-0.18, 0.6, 730)), 288 * STEPS) / STEPS**0.5  # some days are busier than others
    one, two = random.normal(size=(2, len(busy)))
    eth = np.cumsum(ether * busy * one)
    btc = np.cumsum(bitcoin * busy * (together * one + (1 - together**2) ** 0.5 * two))
    shown = {"ETH": pool(eth)}
    shown["BTC"] = shown["ETH"] + pool(btc - eth)  # our Bitcoin price: bitcoin in ether times ether in dollars
    found = {}
    for name, market in (("BTC", btc), ("ETH", eth)):
        for way, five in zip(WAYS, (candles(market), candles(shown[name]), test.widen(candles(shown[name]), test.TRAIL[name]))):
            found[name, way] = test.study(five, settings=False)
    return found


if __name__ == "__main__":
    with ProcessPoolExecutor(4) as workers:
        runs = list(workers.map(run, range(RUNS)))
    for name in test.COINS:
        for minutes, chart in ((5, "5 minutes"), (15, "15 minutes")):
            print(f"\n{name}, {chart}: how much more often the trade won than its distances say, in points")
            for way in WAYS:
                studies = [one[name, way] for one in runs]
                line = [f"{level}%: {100 * test.compare(test.add(studies, [minutes], 'line', level))[3]:+.1f}" for level in test.SHOWN[1:]]
                line += [f"after a candle {100 * test.compare(sum(test.add(studies, [minutes], 'confirmed', level, 'nothing else', 'candle') for level in test.SHOWN))[3]:+.1f}"]
                line += [f"bounced at 61.8% {test.share(test.add(studies, [minutes], 'bounce', 61.8))[1]:.0%}", f"{test.add(studies, [minutes], 'drawings')[:, 0].sum() / RUNS:,.0f} drawings"]
                print(f"  {way:<38}" + "   ".join(line))
