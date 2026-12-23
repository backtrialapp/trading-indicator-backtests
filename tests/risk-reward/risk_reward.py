"""Which risk to reward ratio is best? Every ratio from 1:0.5 to 1:5, tried on every 5-minute candle of nearly two years.

Needs numpy, and two free files in the same folder:
  bitcoin-5-minute.csv   from https://backtrial.com/tests/prices/bitcoin-5-minute.csv
  ether-5-minute.csv     from https://backtrial.com/tests/prices/ether-5-minute.csv

    python3 risk_reward.py

A trade opens at a candle's opening price, with a stop a fixed distance away and a target that is `ratio` times as far.
Whichever the price reaches first closes it. When one candle reaches both, it counts as a loss. The first test opens a
trade up and a trade down on every candle. The second opens them only where a well-known strategy gives a signal.
Before fees, except where it says so. Takes about 20 seconds and writes results.csv.
"""
import csv
from typing import NamedTuple

import numpy as np

COINS = {"BTC": "bitcoin", "ETH": "ether"}
RATIOS = [0.5, 1, 1.5, 2, 3, 4, 5]
STOPS = [0.0025, 0.005, 0.01, 0.02]
FEE = 0.001  # on every order: a trade is one order in and one out
LAST_ENTRY = "2026-07-01"  # later ones could still be open when the prices end
SIGNAL_MINUTES = [15, 60]
SETTLE = 200  # candles the strategies get before their first signal counts


class Market(NamedTuple):
    times: list
    opened: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray


def read(name):
    with open(f"{COINS[name]}-5-minute.csv", newline="") as file:
        rows = list(csv.DictReader(file))
    return Market([row["time"] for row in rows], *(np.array([float(row[key]) for row in rows]) for key in ("open", "high", "low", "close")))


class Search:
    """Finds the first candle, from a given one on, whose value reaches a level."""

    def __init__(self, values):
        self.tables = [values]  # the largest value of the next 1, 2, 4, 8 ... candles
        step = 1
        while step < len(values):
            now = self.tables[-1]
            self.tables.append(np.maximum(now, np.append(now[step:], np.full(step, -np.inf))))
            step *= 2

    def first(self, start, levels):
        at, many = start.copy(), len(self.tables[0])
        for power in range(len(self.tables) - 1, -1, -1):
            inside = at < many
            skip = inside & (self.tables[power][np.minimum(at, many - 1)] < levels)
            at[skip] += 2**power
        return np.minimum(at, many)


class Outcomes(NamedTuple):
    won: np.ndarray
    lost: np.ndarray
    both: np.ndarray  # the stop and the target in one candle: counted as lost
    candles: np.ndarray


def race(market, highs, lows, entries, way, stop, ratio):
    """Whether each trade reaches its target or its stop first. `way` is 1 for up and -1 for down."""
    paid, many = market.opened[entries], len(market.opened)
    if way == 1:
        target, stopped = highs.first(entries, paid * (1 + ratio * stop)), lows.first(entries, -paid * (1 - stop))
    else:
        target, stopped = lows.first(entries, -paid * (1 - ratio * stop)), highs.first(entries, paid * (1 + stop))
    return Outcomes(target < stopped, (stopped <= target) & (stopped < many), (stopped == target) & (stopped < many), np.minimum(target, stopped) - entries + 1)


def average(share, stop, ratio, fee=0.0):
    """The average result of a trade that wins this often."""
    return share * ((1 + ratio * stop) * (1 - fee) ** 2 - 1) + (1 - share) * ((1 - stop) * (1 - fee) ** 2 - 1)


def needed(stop, ratio, fee=0.0):
    """The win rate that only just breaks even."""
    keep = (1 - fee) ** 2
    win, loss = (1 + ratio * stop) * keep - 1, (1 - stop) * keep - 1
    return -loss / (win - loss)


def follow(values, pull):
    now, line = values[0], np.empty(len(values))
    for i, value in enumerate(values.tolist()):
        now += pull * (value - now)
        line[i] = now
    return line


def mean(values, length):
    return np.append(np.full(length - 1, np.nan), np.lib.stride_tricks.sliding_window_view(values, length).mean(axis=1))


def crossings(up, down):
    sign = np.zeros(len(up), np.int8)
    sign[1:][up[1:] & ~up[:-1]] = 1
    sign[1:][down[1:] & ~down[:-1]] = -1
    return sign


def rsi(high, low, close, length, lower):
    moves = np.insert(np.diff(close), 0, 0.0)
    up, down = follow(np.maximum(moves, 0), 1 / length), follow(np.maximum(-moves, 0), 1 / length)
    value = (100 * up / np.maximum(up + down, 1e-300)).round(6)
    return crossings(value > lower, value < 100 - lower)


def bollinger(high, low, close, length=20, width=2):
    windows = np.lib.stride_tricks.sliding_window_view(close, length)
    middle, spread, away = windows.mean(axis=1), windows.std(axis=1), np.zeros(len(close))
    np.divide(close[length - 1 :] - middle, spread, out=away[length - 1 :], where=spread > 1e-9 * middle)
    away = away.round(6)
    return crossings(away >= -width, away <= width)


def macd(high, low, close):
    line = follow(close, 2 / 13) - follow(close, 2 / 27)
    signal = follow(line, 2 / 10)
    return crossings(line > signal, line < signal)


def ema(high, low, close):
    fast, slow = follow(close, 2 / 10), follow(close, 2 / 22)
    return crossings(fast > slow, fast < slow)


def golden_cross(high, low, close):
    fast, slow = mean(close, 50).round(6), mean(close, 200).round(6)
    return crossings(fast > slow, fast < slow)


def breakout(high, low, close, length=20):
    """A close above the highest high of the last `length` candles, or below the lowest low."""
    top, bottom = (np.lib.stride_tricks.sliding_window_view(line, length)[:-1] for line in (high, low))
    above, below = np.zeros(len(close), bool), np.zeros(len(close), bool)
    above[length:], below[length:] = close[length:] > top.max(axis=1), close[length:] < bottom.min(axis=1)
    return crossings(above, below)


def supertrend(high, low, close, length=10, factor=3):
    reach, upper, lower, up, before, trend = 0.0, np.inf, -np.inf, False, close[0], np.zeros(len(close), bool)
    for i, (h, l, c) in enumerate(zip(high.tolist(), low.tolist(), close.tolist())):
        reach += ((h - l if i == 0 else max(h, before) - min(l, before)) - reach) / min(i + 1, length)
        if i >= length - 1:
            top, bottom = (h + l) / 2 + factor * reach, (h + l) / 2 - factor * reach
            upper = top if top < upper or before > upper else upper
            lower = bottom if bottom > lower or before < lower else lower
            up = c >= lower if up else c > upper
        trend[i], before = up, c
    return crossings(trend, ~trend)


STRATEGIES = {
    "RSI 14, 30 and 70": lambda *candles: rsi(*candles, 14, 30),
    "Bollinger Bands 20, 2": bollinger,
    "MACD 12, 26, 9": macd,
    "EMA 9 and 21": ema,
    "Supertrend 10, 3": supertrend,
    "Golden cross 50 and 200": golden_cross,
    "Breakout of 20 candles": breakout,
}


def signals(market, strategy, minutes, last):
    """The 5-minute candles that open right after a signal on a longer chart, and its direction."""
    count = minutes // 5
    high, low, close = market.high.reshape(-1, count).max(axis=1), market.low.reshape(-1, count).min(axis=1), market.close[count - 1 :: count]
    sign = strategy(high, low, close)
    at = np.flatnonzero(sign[SETTLE:]) + SETTLE
    entries = (at + 1) * count
    return entries[entries < last], sign[at][entries < last]


def streak(share, trades=100):
    """The longest losing streak to expect in this many trades: half of all traders get a longer or an equal one."""
    lose = 1 - share
    for longest in range(1, trades + 1):
        # the chance of never losing `longest` times in a row, by how many losses in a row there are right now
        now = np.zeros(longest)
        now[0] = 1
        for _ in range(trades):
            now = np.append(now.sum() * share, now[:-1] * lose)
        if now.sum() > 0.5:
            return longest - 1


if __name__ == "__main__":
    markets = {name: read(name) for name in COINS}
    searches = {name: (Search(market.high), Search(-market.low)) for name, market in markets.items()}
    last = {name: next(i for i, time in enumerate(market.times) if time >= LAST_ENTRY) for name, market in markets.items()}
    rows, total = [], 0

    print("A trade up and a trade down on every candle")
    for stop in STOPS:
        for ratio in RATIOS:
            shares, both, open_, length = {}, 0, 0, []
            for name, market in markets.items():
                entries = np.arange(last[name])
                for way in (1, -1):
                    one = race(market, *searches[name], entries, way, stop, ratio)
                    done = one.won | one.lost
                    shares[name, way] = one.won.sum(), done.sum()
                    both, open_, total = both + one.both.sum(), open_ + (~done).sum(), total + done.sum()
                    length.append(np.median(one.candles[done]))
            wins, done = np.sum(list(shares.values()), axis=0)
            share = wins / done
            each = {key: w / d for key, (w, d) in shares.items()}
            row = [f"{stop:.2%}", f"1:{ratio:g}", done, share, 1 / (1 + ratio), needed(stop, ratio, FEE), average(share, stop, ratio), average(share, stop, ratio, FEE)]
            rows.append(["every candle", ""] + row)
            print(
                f"  stop {stop:.2%}, 1:{ratio:<3g} {done:,} trades, {share:.1%} won (by the formula {1 / (1 + ratio):.1%}; to pay the fees {row[5]:.1%}), average {row[6]:+.3%}, after fees {row[7]:+.3%};"
                f" up {(shares['BTC', 1][0] + shares['ETH', 1][0]) / (shares['BTC', 1][1] + shares['ETH', 1][1]):.1%}, down {(shares['BTC', -1][0] + shares['ETH', -1][0]) / (shares['BTC', -1][1] + shares['ETH', -1][1]):.1%};"
                f" BTC up {each['BTC', 1]:.1%} down {each['BTC', -1]:.1%}, ETH up {each['ETH', 1]:.1%} down {each['ETH', -1]:.1%}; both in one candle {both / done:.2%}, still open {open_ / (open_ + done):.2%}, half take {np.mean(length):.0f} candles or fewer"
            )
    print(f"  {total:,} trades in all")

    for minutes in SIGNAL_MINUTES:
        for stop in (0.01, 0.02):
            print(f"\nOnly at the signals of a strategy on the {minutes}-minute chart, stop {stop:.0%}")
            for strategy, find in STRATEGIES.items():
                line, count = [], 0
                for ratio in RATIOS:
                    won = lost = 0
                    for name, market in markets.items():
                        entries, ways = signals(market, find, minutes, last[name])
                        for way in (1, -1):
                            one = race(market, *searches[name], entries[ways == way], way, stop, ratio)
                            won, lost = won + int(one.won.sum()), lost + int(one.lost.sum())
                    share, count = won / (won + lost), won + lost
                    line.append(f"1:{ratio:g} {share:.1%}")
                    rows.append([strategy, minutes, f"{stop:.2%}", f"1:{ratio:g}", won + lost, share, 1 / (1 + ratio), needed(stop, ratio, FEE), average(share, stop, ratio), average(share, stop, ratio, FEE)])
                print(f"  {strategy:<24}{count:>6,} trades  {'   '.join(line)}")

    print("\nThe longest losing streak to expect in 100 trades")
    for ratio in RATIOS:
        print(f"  1:{ratio:g} at break-even, {1 / (1 + ratio):.1%} won: {streak(1 / (1 + ratio))} in a row")

    with open("results.csv", "w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["entries", "chart_minutes", "stop", "risk_to_reward", "trades", "share_won", "by_the_formula", "needed_after_fees", "average_trade", "average_trade_after_fees"])
        writer.writerows([*row[:5], *(f"{value:.6f}" for value in row[5:])] for row in rows)
