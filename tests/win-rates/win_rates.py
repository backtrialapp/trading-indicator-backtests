"""How often do well-known trading strategies win? On 27 years of exchange rates, two years of coin prices, and pure chance.

Needs numpy, and two free files in the same folder:
  eurofxref-hist.csv      from https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip
  eth-btc-5-minutes.csv   from https://backtrial.com/tests/prices/eth-btc-5-minutes.csv

    python3 win_rates.py

Every strategy is run the same way. Its buy signal opens a trade with the whole account, and its sell signal closes
that trade and opens one the other way, betting on a fall. A signal on one candle is traded at the next candle's
price. Before fees, spread and interest. Takes about 20 seconds and writes results.csv.
"""
import csv
from concurrent.futures import ProcessPoolExecutor

import numpy as np

CURRENCIES = ["EUR/USD", "GBP/USD", "USD/JPY", "USD/CHF", "AUD/USD", "USD/CAD", "NZD/USD"]
COINS = ["ETH", "BTC"]
MINUTES = [5, 60]
SETTLE = 200  # candles the averages get before the first trade


def currency(name):
    """One rate a day. The bank quotes one euro in every currency, so a pair is one rate over the other."""
    with open("eurofxref-hist.csv", newline="") as file:
        days = [{**day, "EUR": 1} for day in csv.DictReader(file) if "1999-01-01" <= day["Date"] <= "2026-10-31"][::-1]
    bought, paid_with = name.split("/")
    return np.array([float(day[paid_with]) / float(day[bought]) for day in days])


def coin(name, minutes):
    """A longer candle closes on the same price as the last 5-minute one inside it."""
    with open("eth-btc-5-minutes.csv", newline="") as file:
        return np.array([float(row[name.lower()]) for row in list(csv.DictReader(file))[:: minutes // 5]])


def follow(values, pull):
    """An average that moves towards each new value by the share `pull` of the gap."""
    now, line = values[0], np.empty(len(values))
    for i, value in enumerate(values.tolist()):
        now += pull * (value - now)
        line[i] = now
    return line


def mean(values, length):
    """The plain average of the last `length` values. Not a number until there are that many."""
    total = np.cumsum(np.insert(values, 0, 0.0))
    return np.append(np.full(length - 1, np.nan), (total[length:] - total[:-length]) / length)


def crossings(up, down):
    """1 where `up` becomes true, -1 where `down` does, and 0 on every other candle."""
    sign = np.zeros(len(up), np.int8)
    sign[1:][up[1:] & ~up[:-1]] = 1
    sign[1:][down[1:] & ~down[:-1]] = -1
    return sign


def lines_cross(fast, slow):
    return crossings(fast > slow, fast < slow)


def comes_back(values, lower, upper):
    """Buy when the value comes back up through the lower line, sell when it comes back down through the upper one."""
    return crossings(values > lower, values < upper)


def rsi(prices, length, lower):
    moves = np.insert(np.diff(prices), 0, 0.0)
    up, down = follow(np.maximum(moves, 0), 1 / length), follow(np.maximum(-moves, 0), 1 / length)
    return comes_back(100 * up / np.maximum(up + down, 1e-300), lower, 100 - lower)


def bollinger(prices, length=20, width=2):
    level = prices - prices.mean()  # smaller numbers keep the sums exact
    middle = mean(level, length)
    spread = width * np.sqrt(np.maximum(mean(level**2, length) - middle**2, 0))
    return comes_back(level, middle - spread, middle + spread)


def ema(prices, fast, slow):
    return lines_cross(follow(prices, 2 / (fast + 1)), follow(prices, 2 / (slow + 1)))


def macd(prices, fast=12, slow=26, signal=9):
    line = follow(prices, 2 / (fast + 1)) - follow(prices, 2 / (slow + 1))
    return lines_cross(line, follow(line, 2 / (signal + 1)))


def golden_cross(prices):
    return lines_cross(mean(prices, 50), mean(prices, 200))


def breakout(prices, length=20):
    """Buy at a new high of the last `length` candles, sell at a new low."""
    earlier = np.lib.stride_tricks.sliding_window_view(prices, length)[:-1]
    sign = np.zeros(len(prices), np.int8)
    sign[length:][prices[length:] > earlier.max(axis=1)] = 1
    sign[length:][prices[length:] < earlier.min(axis=1)] = -1
    return sign


STRATEGIES = {
    "RSI 14, 30 and 70": lambda prices: rsi(prices, 14, 30),
    "RSI 2, 10 and 90": lambda prices: rsi(prices, 2, 10),
    "Bollinger Bands 20, 2": bollinger,
    "MACD 12, 26, 9": macd,
    "EMA 9 and 21": lambda prices: ema(prices, 9, 21),
    "Golden cross 50 and 200": golden_cross,
    "Breakout of 20 candles": breakout,
}


def trade(prices, sign, start):
    """Results of the finished trades."""
    at = np.flatnonzero(sign[start:-1]) + start
    at = at[np.append(True, np.diff(sign[at]) != 0)]  # a second signal the same way changes nothing
    filled = prices[at + 1]
    return sign[at][:-1] * (filled[1:] / filled[:-1] - 1)


def run(prices, start=SETTLE):
    return {name: trade(prices, strategy(prices), start) for name, strategy in STRATEGIES.items()}


def chance(seed, candles=1_000_000):
    """Prices that move by chance and nothing else."""
    return run(np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.004, candles))), 1000)


if __name__ == "__main__":
    groups = {"Currencies, daily": [currency(name) for name in CURRENCIES]}
    groups |= {f"Coins, {'hourly' if minutes == 60 else f'{minutes}-minute'}": [coin(name, minutes) for name in COINS] for minutes in MINUTES}
    with ProcessPoolExecutor(4) as pool:
        lucky = pool.map(chance, range(4))
        found = {group: (list(pool.map(run, markets)), sum(len(prices) - SETTLE for prices in markets)) for group, markets in groups.items()}
        found["Pure chance"] = list(lucky), 4 * 999_000

    rows = []
    for group, (runs, candles) in found.items():
        print(f"\n{group}, {candles:,} candles")
        for name in STRATEGIES:
            done = np.concatenate([one[name] for one in runs])
            won, lost = done[done > 0], done[done <= 0]
            give = 1.96 * done.std() / len(done) ** 0.5
            rows.append([group, name, len(done), f"{len(won) / len(done):.4f}", f"{won.mean():.6f}", f"{-lost.mean():.6f}", f"{done.mean():.6f}"])
            print(
                f"  {name:<24} {len(done):>7,} trades, {1000 * len(done) / candles:>5.1f} per 1,000 candles  {len(won) / len(done):.1%} won"
                f"  average win {won.mean():.2%}, loss {-lost.mean():.2%}, so {won.mean() / -lost.mean():.2f} to 1; trade {done.mean():+.3%} (give or take {give:.3%})"
            )
    with open("results.csv", "w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["prices", "strategy", "trades", "share_won", "average_win", "average_loss", "average_trade"])
        writer.writerows(rows)
