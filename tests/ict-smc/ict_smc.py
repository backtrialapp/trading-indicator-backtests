"""How often do ICT and SMC trades win? Fair value gaps, order blocks and the silver bullet hours, on two years of coin prices.

Needs numpy, and two free files in the same folder:
  bitcoin-5-minute.csv   from https://backtrial.com/tests/prices/bitcoin-5-minute.csv
  ether-5-minute.csv     from https://backtrial.com/tests/prices/ether-5-minute.csv

    python3 ict_smc.py

Fair value gap   three candles in a row where the first and the third don't overlap. Gaps smaller than a quarter of the
                 average true range of 14 candles don't count.
Order block      the last candle against the move before a close beyond the latest swing high or low. A swing high is
                 higher than the 5 candles before it and the 5 after it.
Silver bullet    a fair value gap on the 5-minute chart that forms, and whose trade begins, inside one of three hours:
                 3 to 4, 10 to 11 and 14 to 15 o'clock in New York.

The trade: when the price comes back to the gap or block within 100 candles, go with the move that made it, at the next
5-minute candle's opening price. The stop is at the far end of the gap's first candle, or of the block. The target is
1, 2 or 3 times as far away as the stop. When one candle reaches both, it counts as a loss. Every signal is a trade of
its own, before fees, except where it says so.

The comparison: the very same trade, with the same direction and the same distances, opened again 1, 2, 3 and 4 weeks
later at the same time of day, whatever happened then. If a signal is worth something, its trades have to win more often
than those. The margin of the difference treats all trades of one week as one, because they hang together.
Takes about a minute and writes results.csv.
"""
import csv
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from typing import NamedTuple
from zoneinfo import ZoneInfo

import numpy as np

COINS = {"BTC": "bitcoin", "ETH": "ether"}
MINUTES = [5, 15, 60]
RATIOS = [1, 2, 3]
FEE = 0.001  # on every order, where fees are counted: a trade is one order in and one out
WAIT = 100  # candles that the price gets to come back
SWING = 5  # candles on either side of a swing high or low
SMALLEST = 0.25  # of the average true range
SETTLE = 200
BULLET_HOURS = (3, 10, 14)  # New York
WEEK = 7 * 24 * 12  # candles of 5 minutes
LATER = [WEEK, 2 * WEEK, 3 * WEEK, 4 * WEEK]
WEEKS = 105  # two years, and one day


class Zones(NamedTuple):
    """Gaps or blocks. The price that brings it back into play, and the stop."""

    known: np.ndarray  # the candle after which it can be seen
    way: np.ndarray  # 1 up, -1 down
    edge: np.ndarray
    stop: np.ndarray
    far: np.ndarray  # the other end of the gap: reached when it is filled completely


def read(name):
    with open(f"{COINS[name]}-5-minute.csv", newline="") as file:
        rows = list(csv.DictReader(file))
    hours = [datetime.fromisoformat(row["time"]).replace(tzinfo=timezone.utc).astimezone(ZoneInfo("America/New_York")).hour for row in rows]
    return np.array([[float(row[key]) for key in ("open", "high", "low", "close")] for row in rows]), np.array(hours)


def longer(candles, count):
    group = candles.reshape(-1, count, 4)
    return np.stack([group[:, 0, 0], group[:, :, 1].max(axis=1), group[:, :, 2].min(axis=1), group[:, -1, 3]], axis=1)


def average_range(candles, length=14):
    _, high, low, close = candles.T
    before = np.append(close[0], close[:-1])
    ranges, now, found = np.maximum(high, before) - np.minimum(low, before), 0.0, np.empty(len(candles))
    ranges[0] = high[0] - low[0]
    for i, value in enumerate(ranges.tolist()):
        now += (value - now) / min(i + 1, length)
        found[i] = now
    return found


def gaps(candles):
    _, high, low, _ = candles.T
    smallest = SMALLEST * average_range(candles)[2:]
    up, down = low[2:] - high[:-2] > smallest, low[:-2] - high[2:] > smallest
    up[: SETTLE - 2] = down[: SETTLE - 2] = False
    at = np.flatnonzero(up | down) + 2
    way = np.where(up[at - 2], 1, -1)
    # an upward gap lies between the high of the first candle and the low of the third
    return Zones(at, way, np.where(way == 1, low[at], high[at]), np.where(way == 1, low[at - 2], high[at - 2]), np.where(way == 1, high[at - 2], low[at - 2]))


def blocks(candles):
    opened, high, low, close = (line.tolist() for line in candles.T)
    found = []
    top = bottom = None  # the latest swing high and low that no candle has closed beyond yet
    for i in range(2 * SWING, len(candles)):
        middle = i - SWING  # a swing is only known 5 candles later
        around = [*range(middle - SWING, middle), *range(middle + 1, i + 1)]
        if all(high[middle] > high[k] for k in around):
            top = high[middle]
        if all(low[middle] < low[k] for k in around):
            bottom = low[middle]
        for way, broken in ((1, top is not None and close[i] > top), (-1, bottom is not None and close[i] < bottom)):
            if not broken:
                continue
            if way == 1:
                top = None
            else:
                bottom = None
            against = next((k for k in range(i - 1, max(i - 1 - WAIT, 0), -1) if way * (close[k] - opened[k]) < 0), None)
            if against is not None and i >= SETTLE:
                found.append((i, way, high[against] if way == 1 else low[against], low[against] if way == 1 else high[against]))
    known, way, edge, stop = np.array(found).T
    return Zones(known.astype(int), way.astype(int), edge, stop, stop)


class Search:
    """Finds the first candle, from a given one on, whose value reaches a level."""

    def __init__(self, values):
        self.tables, step = [values], 1
        while step < len(values):
            now = self.tables[-1]
            self.tables.append(np.maximum(now, np.append(now[step:], np.full(step, -np.inf))))
            step *= 2

    def first(self, start, levels):
        at, many = start.copy(), len(self.tables[0])
        for power in range(len(self.tables) - 1, -1, -1):
            skip = (at < many) & (self.tables[power][np.minimum(at, many - 1)] < levels)
            at[skip] += 2**power
        return np.minimum(at, many)


def reach(highs, lows, start, levels, upwards):
    """The first candle that trades at the level, coming from below where `upwards` says so and from above elsewhere."""
    return np.where(upwards, highs.first(start, levels), lows.first(start, -levels))


class Trades(NamedTuple):
    entry: np.ndarray  # the 5-minute candle at whose opening price it starts
    waited: np.ndarray  # candles of its own chart between the signal and the price coming back
    came_back: np.ndarray
    filled: np.ndarray  # the whole gap, within the same time
    risk: np.ndarray  # distance to the stop, as a share of the price
    won: dict  # for each ratio: 1 won, 0 lost, -1 still open at the end, -2 no trade
    later: dict  # the same for the comparison, one row for each week


def trade(five, zones, count):
    """Follow every zone on the 5-minute candles."""
    opened, high, low, _ = five.T
    highs, lows, many = Search(high), Search(-low), len(five)
    start = (zones.known + 1) * count
    until = np.minimum(start + WAIT * count, many - 1)
    rising = zones.way == 1
    back = reach(highs, lows, start, zones.edge, ~rising)
    came_back, filled = back < until, reach(highs, lows, start, zones.far, ~rising) < until
    entry = np.minimum(back + 1, many - 1)
    paid = opened[entry]
    risk = zones.way * (paid - zones.stop) / paid
    taken = came_back & (risk > 0)

    def results(entry, paid, stop, ratio, taken):
        target, stopped = reach(highs, lows, entry, paid + zones.way * ratio * risk * paid, rising), reach(highs, lows, entry, stop, ~rising)
        return np.where(~taken, -2, np.where(target < stopped, 1, np.where(stopped < many, 0, -1)))

    won, later = {ratio: results(entry, paid, zones.stop, ratio, taken) for ratio in RATIOS}, {ratio: [] for ratio in RATIOS}
    for wait in LATER:
        there, again = taken & (entry + wait < many), np.minimum(entry + wait, many - 1)
        price = opened[again]
        for ratio in RATIOS:
            later[ratio].append(results(again, price, price - zones.way * risk * price, ratio, there))
    return Trades(entry, (back - start) // count, came_back, filled, risk, won, later)


def outcome(trades, chosen, ratio):
    """One row for each week: the number of finished trades, the winners, the sum of their results, the winners after
    fees, and then the number of finished trades and the winners in the comparison."""
    result = np.where(trades.won[ratio] == 1, ratio * trades.risk, -trades.risk)
    done, later = trades.won[ratio] >= 0, np.array(trades.later[ratio])
    each = np.stack([done, trades.won[ratio] == 1, done * result, done & ((1 + result) * (1 - FEE) ** 2 > 1), (later >= 0).sum(axis=0), (later == 1).sum(axis=0)], axis=1)
    weeks = np.zeros((WEEKS, 6))
    np.add.at(weeks, trades.entry[chosen] // WEEK, each[chosen])
    return weeks


def study(five, hours):
    """All counts for one coin: {(what, minutes): numbers}."""
    found = {}
    for minutes in MINUTES:
        count = minutes // 5
        candles = longer(five, count)
        for what, zones in (("gap", gaps(candles)), ("block", blocks(candles))):
            trades = trade(five, zones, count)
            whole = zones.known + WAIT < len(candles)  # had the full 100 candles to come back
            back = [int((whole & trades.came_back & (trades.waited < wait)).sum()) for wait in (1, 10, WAIT)]
            found[what, minutes] = {
                "zones": np.array([len(zones.known), whole.sum(), *back, (whole & trades.filled).sum()]),
                **{ratio: outcome(trades, np.ones(len(zones.known), bool), ratio) for ratio in RATIOS},
            }
            if what == "gap" and minutes == 5 and hours is not None:
                made, traded = hours[zones.known], hours[np.minimum(trades.entry, len(hours) - 1)]
                same = (made == traded) & (trades.waited < 12)
                for hour in range(24):
                    found["hour", hour] = {ratio: outcome(trades, same & (made == hour), ratio) for ratio in RATIOS}
    return found


def coin(name):
    return study(*read(name))


def chance(seed, candles=210_240, steps=60):
    """Candles that move by chance and nothing else, each made of 60 small steps."""
    path = np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.0002, candles * steps))).reshape(candles, steps)
    opened = np.append(1.0, path[:-1, -1])
    return study(np.stack([opened, np.maximum(opened, path.max(axis=1)), np.minimum(opened, path.min(axis=1)), path[:, -1]], axis=1), None)


def add(studies, key):
    return {part: sum(one[key][part] for one in studies) for part in studies[0][key]}


def shares(weeks):
    """The number of trades, the shares that won before and after fees, the average trade, the same without a signal,
    and the difference with its margin."""
    done, won, total, after, again, lucky = weeks.sum(axis=0)
    ours, theirs = won / done, lucky / again
    pulls = (weeks[:, 1] - ours * weeks[:, 0]) / done - (weeks[:, 5] - theirs * weeks[:, 4]) / again  # how far each week moves the difference
    return int(done), ours, after / done, total / done, int(again), theirs, ours - theirs, 1.96 * (pulls**2).sum() ** 0.5


def describe(weeks):
    done, won, after, mean, again, lucky, better, margin = shares(weeks)
    return f"{done:>7,} trades {won:.1%} won ({after:.1%} after fees), average {mean:+.3%}; without a signal {again:,} trades {lucky:.1%} won; difference {100 * better:+.1f} points (give or take {100 * margin:.1f})"


def row(weeks):
    return [value if isinstance(value, int) else f"{value:.6f}" for value in shares(weeks)]


if __name__ == "__main__":
    with ProcessPoolExecutor(4) as pool:
        lucky, coins = pool.map(chance, range(6)), pool.map(coin, COINS)
        lucky, coins = list(lucky), list(coins)
    groups, rows = {"Bitcoin and Ether": coins, "BTC": coins[:1], "ETH": coins[1:], "Pure chance": lucky}, []
    for group, studies in groups.items():
        print(f"\n{group}")
        for what in ("gap", "block"):
            for minutes in MINUTES:
                one = add(studies, (what, minutes))
                every, whole, first, ten, hundred, filled = one["zones"]
                print(f"  {what}s, {minutes} minutes: {every:,}; price came back in the next candle {first / whole:.1%}, within 10 {ten / whole:.1%}, within 100 {hundred / whole:.1%}" + (f", and filled it {filled / whole:.1%}" if what == "gap" else ""))
                for ratio in RATIOS:
                    print(f"    1:{ratio}  {describe(one[ratio])}")
                    rows.append([group, what, minutes, f"1:{ratio}", int(every), f"{hundred / whole:.4f}", f"{filled / whole:.4f}" if what == "gap" else "", *row(one[ratio])])
        if group == "Pure chance":
            continue
        inside = [add(studies, ("hour", hour)) for hour in BULLET_HOURS]
        outside = [add(studies, ("hour", hour)) for hour in range(24) if hour not in BULLET_HOURS]
        for name, hours in (("the three silver bullet hours", inside), ("the other 21 hours", outside)):
            for ratio in RATIOS:
                numbers = sum(one[ratio] for one in hours)
                print(f"  gaps made and traded in {name}, 1:{ratio}  {describe(numbers)}")
                rows.append([group, f"gap, {name}", 5, f"1:{ratio}", "", "", "", *row(numbers)])
        print("  1:2 by hour in New York: " + ", ".join(f"{hour}: {found[1]:.0%} of {found[0]:,}" for hour in range(24) for found in [shares(add(studies, ("hour", hour))[2])]))

    with open("results.csv", "w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["prices", "signal", "chart_minutes", "risk_to_reward", "signals", "price_came_back", "gap_filled", "trades", "share_won", "share_won_after_fees", "average_trade", "trades_without_signal", "share_won_without_signal", "difference", "margin"])
        writer.writerows(rows)
