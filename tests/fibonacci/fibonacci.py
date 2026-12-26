"""Does Fibonacci retracement work? Every line from 10% to 95%, on two years of Bitcoin and Ether prices.

Needs numpy, and two free files in the same folder:
  bitcoin-5-minute.csv   from https://backtrial.com/tests/prices/bitcoin-5-minute.csv
  ether-5-minute.csv     from https://backtrial.com/tests/prices/ether-5-minute.csv

    python3 fibonacci.py

The lines are drawn the way TradingView's own indicator "Auto Fib Retracement" draws them with its usual settings,
deviation 3 and depth 10. A turning point is a high that none of the 5 candles before it and the 5 after it beats, or a
low likewise. Since the last turning point the price must have moved at least 3 times the average true range of 10
candles. A drawing goes from one turning point to the next: 0% is where the move ended, 100% where it began. It appears
once those 5 later candles have closed. A line that the price has already passed by then can't be traded any more.

The trade      an order waits at the line. The stop is at 100%, the target at 0%. The order is dropped when the price
               gets to 0% first. When one 5-minute candle touches both the stop and the target, it counts as a loss.
By distance    how often that trade wins when prices move by pure chance. At 61.8% the stop is 38.2 away and the target
               61.8, so 38.2% win.
Bounced        after touching the line, the price went 10 points of the move back before it went 10 points on. When one
               5-minute candle did both, the trade is left out.
Confirmed      the same trade, only when something else speaks for the line as well:
                 with the trend       the last close is above the exponential average of 200 candles (below it in a fall)
                 old turning point    one of the ten turning points before lies within 2.5 points of the line
                 RSI                  of 14 candles, is at 40 or less (60 or more in a fall)
                 fair value gap       the line lies in a gap of three candles that the move left open
               and "waits for a candle": the candle that touches the line closes back on the right side of it and in the
               right colour. That trade starts at the closing price.

Our prices come from two pools on the Ethereum blockchain. A pool's price trails the market, because nobody trades there
until the difference is bigger than the pool's fee of 0.05%. For an order that waits at an exact price this matters. So
every high above its candle's opening price is moved up, and every low below it down, by 0.05% for Ether and by 0.025%
for Bitcoin, whose price is made from two pools. trail.py shows why, and what happens without it.

The margins treat all trades of one week, in both coins, as one, because they hang together. Before fees, except where
it says so. Takes one to two minutes and writes levels.csv, ends.csv, confirmed.csv, stops.csv, settings.csv and
targets.csv.
"""
import csv
from concurrent.futures import ProcessPoolExecutor
from typing import NamedTuple

import numpy as np

COINS = {"BTC": "bitcoin", "ETH": "ether"}
TRAIL = {"BTC": 0.00025, "ETH": 0.0005}
CHARTS = {5: "5 minutes", 15: "15 minutes", 60: "1 hour", 240: "4 hours", 1440: "1 day"}
SHOWN = [23.6, 38.2, 50, 61.8, 78.6]  # the lines TradingView shows between 0% and 100%
NEARBY = [30, 44, 56, 65, 70, 85]  # 65% ends the golden pocket. The others are lines nobody draws
LEVELS = sorted({*range(10, 96), *SHOWN, 70.5, 88.6})
DEVIATION, DEPTH = 3, 10
DEVIATIONS, DEPTHS = [2, 3, 5, 8], [6, 10, 20, 40]
BOUNCE = 10  # points of the move
STOPS = [(line, stop, target) for line, following in ((38.2, 50), (50, 61.8), (61.8, 78.6), (78.6, 100)) for stop in sorted({following, 100}) for target in (0, -27.2, -61.8)]
TARGETS = [110, 120, 127.2, 135, 141.4, 150, 161.8, 175, 200, 230, 261.8, 300]
FEE = 0.001  # on every order: a trade is one order in and one out
WEEK = 7 * 24 * 12  # candles of 5 minutes
WEEKS = 105


class Drawings(NamedTuple):
    """One row for every time the lines are drawn."""

    known: np.ndarray  # the candle after which they are on the chart
    end: np.ndarray  # the candle in which the move ended
    begin: np.ndarray  # the candle in which it began
    zero: np.ndarray  # the price at 0%, where the move ended
    full: np.ndarray  # the price at 100%, where it began
    older: np.ndarray  # the prices of the ten turning points before that


def widen(five, trail):
    opened, high, low, close = five.T
    return np.stack([opened, np.where(high > opened, high * (1 + trail), high), np.where(low < opened, low * (1 - trail), low), close], axis=1)


def read(name):
    with open(f"{COINS[name]}-5-minute.csv", newline="") as file:
        return widen(np.array([[float(row[key]) for key in ("open", "high", "low", "close")] for row in csv.DictReader(file)]), TRAIL[name])


def longer(candles, count):
    group = candles.reshape(-1, count, 4)
    return np.stack([group[:, 0, 0], group[:, :, 1].max(axis=1), group[:, :, 2].min(axis=1), group[:, -1, 3]], axis=1)


def follow(values, length, pull):
    """A moving average that starts as the plain average of the first `length` values."""
    now, line = 0.0, np.empty(len(values))
    for i, value in enumerate(values.tolist()):
        now += (value - now) * (1 / (i + 1) if i < length else pull)
        line[i] = now
    return line


def average_range(candles, length):
    _, high, low, close = candles.T
    before = np.append(close[0], close[:-1])
    ranges = np.maximum(high, before) - np.minimum(low, before)
    ranges[0] = high[0] - low[0]
    return follow(ranges, length, 1 / length)


def rsi(close, length=14):
    moves = np.diff(close, prepend=close[0])
    up, down = follow(np.maximum(moves, 0), length, 1 / length), follow(np.maximum(-moves, 0), length, 1 / length)
    return 100 * up / np.maximum(up + down, 1e-300)


def turning_points(line, half):
    """Higher than the candles before it, and at least as high as the ones after it."""
    highest = np.lib.stride_tricks.sliding_window_view(line, half).max(axis=1)
    at = np.arange(half, len(line) - half)
    return set(at[(line[at] > highest[at - half]) & (line[at] >= highest[at + 1])].tolist())


def draw(candles, deviation=DEVIATION, depth=DEPTH):
    """TradingView's zigzag, one turning point after the other."""
    _, high, low, close = candles.T
    half = max(2, depth // 2)
    needed = deviation * average_range(candles, 10) / close
    tops, bottoms = turning_points(high, half), turning_points(-low, half)
    points, found = [], []  # a turning point: its price, whether it is a high, its candle
    for i in sorted(tops | bottoms):
        now, changed = i + half, False
        for price, is_high, there in ((high[i], True, i in tops), (low[i], False, i in bottoms)):
            if not there:
                continue
            if not points:
                points.append((price, is_high, i))
            elif points[-1][1] == is_high:  # the move went on: only the end of it changes
                if price > points[-1][0] if is_high else price < points[-1][0]:
                    points[-1], changed = (price, is_high, i), True
            elif (price / points[-1][0] - 1) * (1 if is_high else -1) >= needed[now]:
                points.append((price, is_high, i))
                changed = True
        if changed and len(points) > 1 and points[-1][2] != points[-2][2]:
            (full, _, begin), (zero, _, end) = points[-2:]
            older = [price for price, _, _ in points[-12:-2]]
            found.append((now, end, begin, zero, full, [np.nan] * (10 - len(older)) + older))
    return Drawings(*map(np.array, zip(*found)))


class Search:
    """Finds the first candle, from a given one on, whose value reaches a level, and the largest value of a stretch."""

    def __init__(self, values):
        tables, step = [values], 1  # the largest value of the next 1, 2, 4, 8 ... candles
        while step < len(values):
            tables.append(np.maximum(tables[-1], np.append(tables[-1][step:], np.full(step, -np.inf))))
            step *= 2
        self.tables = np.stack(tables)

    def first(self, start, levels):
        at, many = start.copy(), self.tables.shape[1]
        for power in range(len(self.tables) - 1, -1, -1):
            skip = (at < many) & (self.tables[power][np.minimum(at, many - 1)] < levels)
            at[skip] += 2**power
        return np.minimum(at, many)

    def largest(self, start, end):
        power = np.log2(end - start + 1).astype(int)
        return np.maximum(self.tables[power, start], self.tables[power, end - 2**power + 1])


class Market:
    """The 5-minute candles, seen from drawings that go up and drawings that go down alike."""

    def __init__(self, five, rising):
        self.many, self.rising = len(five), rising
        self.highs, self.lows = Search(five[:, 1]), Search(-five[:, 2])

    def forward(self, start, price):
        """The first candle that reaches a price in the direction of the move."""
        return np.where(self.rising, self.highs.first(start, price), self.lows.first(start, -price))

    def back(self, start, price):
        """The same, against the direction of the move."""
        return np.where(self.rising, self.lows.first(start, -price), self.highs.first(start, price))

    def furthest(self, start, end):
        return np.where(self.rising, self.highs.largest(start, end), -self.lows.largest(start, end))

    def deepest(self, start, end):
        return np.where(self.rising, -self.lows.largest(start, end), self.highs.largest(start, end))


def fair_value_gaps(candles, lines, way, size):
    """Which lines of each drawing lie in a gap that the move left open: three candles whose first and third don't
    overlap, by at least a quarter of the average true range, and where the price hasn't been again since."""
    ranges, levels, found = average_range(candles, 14), np.array(SHOWN + NEARBY), np.zeros((len(size), len(SHOWN + NEARBY)), bool)
    for i, (begin, end) in enumerate(zip(lines.begin.tolist(), lines.end.tolist())):
        if end < begin + 2:
            continue
        third, first = candles[begin + 2 : end + 1, 2 if way[i] > 0 else 1], candles[begin : end - 1, 1 if way[i] > 0 else 2]
        near, far = way[i] * third, way[i] * first
        still = np.minimum.accumulate(near[::-1])[::-1]  # how far the price came back into the gap later in the move
        wide = near - far >= ranges[begin + 2 : end + 1] / 4
        price = way[i] * lines.zero[i] - levels / 100 * size[i]
        found[i] = ((far[wide, None] <= price) & (price <= still[wide, None])).any(axis=0)
    return dict(zip(SHOWN + NEARBY, found.T))


def by_week(week, chosen, *values):
    """How many were chosen in each week, and the sums of the values."""
    return np.stack([np.bincount(week[chosen], weights=None if value is None else np.asarray(value, float)[chosen], minlength=WEEKS) for value in (None, *values)], axis=1).astype(float)


def trades(week, taken, won, chance, gain, loss):
    """In each week: trades, winners, winners by distance, the sum of the results, and the same after fees."""
    result = np.where(won, gain, -loss)
    return by_week(week, taken, won, chance, result, (1 + result) * (1 - FEE) ** 2 - 1)


def study(five, settings=True):
    """All counts for one coin, as sums for each week, so that several coins can be added up."""
    found = {}
    for minutes in CHARTS:
        count = minutes // 5
        candles = longer(five, count)
        lines = draw(candles)
        way, size = np.sign(lines.zero - lines.full), np.abs(lines.zero - lines.full)
        market, last = Market(five, way > 0), len(five) - 1
        start, turn = np.minimum((lines.known + 1) * count, last), np.minimum((lines.end + 1) * count, last)
        week = start // WEEK
        opened, close, average, strength = candles[:, 0], candles[:, 3], follow(candles[:, 3], 200, 2 / 201), rsi(candles[:, 3])

        # Where the pullback ended, counted from the turning point: back at 0% first, or past 100%?
        new, gone = market.forward(turn, lines.zero), market.back(turn, lines.full)
        over = np.minimum(new, gone) <= last
        held = over & (new < gone)
        bottom = market.deepest(turn, np.minimum(np.minimum(new, gone), last))
        depth = 100 * way * (lines.zero - bottom) / size
        found["drawings", minutes] = by_week(week, over, held)
        found["ends", minutes] = np.histogram(depth[held], np.arange(0, 100.1, 0.2))[0].astype(float)

        # How much further it then went, before it fell back to where the pullback had ended
        again = np.minimum(new + 1, last)
        back = market.back(again, bottom)
        ahead = held & (new < last) & (back <= last)
        far = 100 * way * (market.furthest(np.minimum(new, last), np.minimum(back, last)) - lines.full) / size
        for target in TARGETS:
            found["target", minutes, target] = by_week(week, ahead, far >= target, depth / (depth + target - 100))
        found["further", minutes] = np.histogram(far[ahead], np.arange(100, 401, 1))[0].astype(float)

        # The trade at every line
        passed = 100 * way * (lines.zero - market.deepest(turn, np.maximum(start - 1, turn))) / size
        new, gone = market.forward(start, lines.zero), market.back(start, lines.full)
        won, over = new < gone, (start < last) & (np.minimum(new, gone) <= last)
        gaps = fair_value_gaps(candles, lines, way, size)
        for level in LEVELS:
            price = lines.zero - way * level / 100 * size
            touch = market.back(start, price)
            taken = over & (passed < level) & (touch < new)
            at = np.minimum(touch, last)
            waiting = np.full(len(price), 1 - level / 100), level / 100 * size / price, (1 - level / 100) * size / price
            found["line", minutes, level] = trades(week, taken, won, *waiting)
            found["seen", minutes, level] = by_week(week, over, passed >= level)

            up, down = price + way * BOUNCE / 100 * size, price - way * BOUNCE / 100 * size
            through, returned = way * (five[at, np.where(way > 0, 2, 1)] - down) <= 0, way * (five[at, 3] - up) >= 0  # in the very candle that touched it
            good, bad = market.forward(np.minimum(at + 1, last), up), market.back(np.minimum(at + 1, last), down)
            clear = taken & np.where(through | returned, through != returned, good != bad)
            found["bounce", minutes, level] = by_week(week, clear, np.where(through | returned, returned, good < bad))

            if level not in gaps:
                continue
            candle = at // count
            before = np.maximum(candle - 1, 0)
            signs = {
                "with the trend": way * (close[before] - average[before]) > 0,
                "old turning point": (np.abs(lines.older - price[:, None]) <= 0.025 * size[:, None]).any(axis=1),
                "RSI": way * (50 - strength[before]) >= 10,
                "fair value gap": gaps[level],
            }
            agree = sum(sign.astype(int) for sign in signs.values())
            signs = {"nothing else": agree >= 0, **signs, "two or more of them": agree >= 2, "none of them": agree == 0}
            closed = close[candle]
            turned = taken & (way * (closed - price) > 0) & (way * (closed - opened[candle]) > 0) & (np.minimum(new, gone) >= (candle + 1) * count)
            share = way * (closed - lines.full) / size
            for sign, there in signs.items():
                found["confirmed", minutes, level, sign, "order"] = trades(week, taken & there, won, *waiting)
                found["confirmed", minutes, level, sign, "candle"] = trades(week, turned & there, won, share, (1 - share) * size / closed, share * size / closed)

        # Other stops and targets
        for level, stop, target in STOPS:
            price, out, aim = (lines.zero - way * points / 100 * size for points in (level, stop, target))
            touch = market.back(start, price)
            at = np.minimum(touch, last)
            lost, reached = market.back(at, out), market.forward(np.minimum(at + 1, last), aim)
            taken = (start < last) & (passed < level) & (touch < new) & (np.minimum(lost, reached) <= last)
            chance = np.full(len(price), (stop - level) / (stop - target))
            found["stop", minutes, level, stop, target] = trades(week, taken, reached < lost, chance, (level - target) / 100 * size / price, (stop - level) / 100 * size / price)

        for deviation in DEVIATIONS if settings else []:
            for length in DEPTHS:
                found["setting", minutes, deviation, length] = golden(five, candles, count, deviation, length)
    return found


def golden(five, candles, count, deviation, depth, level=61.8):
    """The trade at 61.8% with another setting of the drawing."""
    lines, last = draw(candles, deviation, depth), len(five) - 1
    way, size = np.sign(lines.zero - lines.full), np.abs(lines.zero - lines.full)
    market, start, turn = Market(five, way > 0), np.minimum((lines.known + 1) * count, last), np.minimum((lines.end + 1) * count, last)
    price = lines.zero - way * level / 100 * size
    new, gone, touch = market.forward(start, lines.zero), market.back(start, lines.full), market.back(start, price)
    passed = way * (price - market.deepest(turn, np.maximum(start - 1, turn))) >= 0
    taken = (start < last) & (np.minimum(new, gone) <= last) & ~passed & (touch < new)
    return trades(start // WEEK, taken, new < gone, np.full(len(price), 1 - level / 100), level / 100 * size / price, (1 - level / 100) * size / price)


def coin(name):
    return study(read(name))


def chance(seed, candles=210_240, steps=60):
    """Candles that move by chance and nothing else, each made of 60 small steps."""
    path = np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.0002, candles * steps))).reshape(candles, steps)
    opened = np.append(1.0, path[:-1, -1])
    return study(np.stack([opened, np.maximum(opened, path.max(axis=1)), np.minimum(opened, path.min(axis=1)), path[:, -1]], axis=1))


def add(studies, charts, what, *key):
    return sum(one[(what, minutes, *key)] for one in studies for minutes in charts)


def compare(weeks):
    """Trades, the share that won, the share by distance, the difference and its margin, the average trade before and after fees."""
    done, won, lucky, result, after = weeks.sum(axis=0)
    if not done:
        return 0, *[None] * 6
    pulls = (weeks[:, 1] - weeks[:, 2] - (won - lucky) / done * weeks[:, 0]) / done
    return int(done), won / done, lucky / done, (won - lucky) / done, 1.96 * (pulls**2).sum() ** 0.5, result / done, after / done


def share(weeks):
    """How many, the share, and its margin."""
    done, good = weeks.sum(axis=0)[:2]
    if not done:
        return 0, None, None
    return int(done), good / done, 1.96 * (((weeks[:, 1] - good / done * weeks[:, 0]) / done) ** 2).sum() ** 0.5


def against(studies, charts, level, nearest=3, furthest=8):
    """How much more often a line wins than the lines 3 to 8 points above and below it, each measured against its distance."""
    others = [other for other in LEVELS if nearest <= abs(other - level) <= furthest]
    one, rest = add(studies, charts, "line", level), sum(add(studies, charts, "line", other) for other in others)
    ahead, pulls = 0.0, np.zeros(WEEKS)
    for weeks, sign in ((one, 1), (rest, -1)):
        done, won, lucky = weeks.sum(axis=0)[:3]
        ahead += sign * (won - lucky) / done
        pulls += sign * (weeks[:, 1] - weeks[:, 2] - (won - lucky) / done * weeks[:, 0]) / done
    return ahead, 1.96 * (pulls**2).sum() ** 0.5


def near(counts, low, step, line, width, nearest, furthest):
    """How many ended within `width` of a line, as a multiple of what the stretches next to it suggest, and the margin."""
    middle = low + step * (np.arange(len(counts)) + 0.5)
    away = abs(middle - line)
    here, beside = counts[away < width], counts[(away > nearest) & (away < furthest)]
    times = here.mean() / beside.mean()
    return int(here.sum()), times, 1.96 * times * (1 / here.sum() + 1 / beside.sum()) ** 0.5


def percent(value):
    return f"{100 * value:.1f}%"


def points(better, margin):
    return f"{100 * better:+.1f} (give or take {100 * margin:.1f})"


def write(name, head, rows):
    with open(name, "w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(head)
        writer.writerows([f"{value:.6f}" if isinstance(value, float) else value for value in row] for row in rows)


if __name__ == "__main__":
    with ProcessPoolExecutor(4) as pool:
        coins, lucky = pool.map(coin, COINS), pool.map(chance, range(6))
        coins, lucky = list(coins), list(lucky)
    both, every = {"Bitcoin and Ether": coins, "Pure chance": lucky}, list(CHARTS)
    charts = {"all": every, **{name: [minutes] for minutes, name in CHARTS.items()}}
    nobody = [line for line in NEARBY if line != 65]
    result = ["trades", "won", "by_distance", "difference", "margin", "average_trade", "average_trade_after_fees"]

    print("Every line, all charts together")
    for prices, studies in both.items():
        drawings, held, _ = share(add(studies, every, "drawings"))
        print(f"  {prices}: {drawings:,} drawings. In {percent(held)} of them the price got back to 0% before it fell through 100%")
        for line in sorted(SHOWN + NEARBY):
            done, won, lucky_share, better, margin, mean, after = compare(add(studies, every, "line", line))
            clear, bounced, spread = share(add(studies, every, "bounce", line))
            seen = share(add(studies, every, "seen", line))[1]
            print(f"    {line:>5}%{'  ' if line in SHOWN else ' *'} {done:>7,} trades, {percent(won)} won, by distance {percent(lucky_share)}, {points(better, margin)}; bounced {percent(bounced)} (give or take {100 * spread:.1f});"
                  f" average trade {mean:+.3%}, after fees {after:+.3%}; already passed when the lines appear {seen:.0%}")
        print("    against the lines 3 to 8 points above and below: " + ", ".join(f"{line}%: {points(*against(studies, every, line))}" for line in SHOWN))
    print("  * nobody draws these, except that 65% ends the golden pocket")

    print("\nThe trade at 61.8%, chart by chart")
    for prices, studies in both.items():
        for chart, minutes in charts.items():
            done, won, lucky_share, better, margin, mean, after = compare(add(studies, minutes, "line", 61.8))
            print(f"  {prices}, {chart:<10}: {done:>7,} trades, {percent(won)} won, {points(better, margin)}, average trade {mean:+.3%}, after fees {after:+.3%}; against the lines around it {points(*against(studies, minutes, 61.8))}")

    print("\nWhere the pullbacks ended that turned before 100%")
    for prices, studies in both.items():
        counts = add(studies, every, "ends")
        middle = np.arange(len(counts)) / 5 + 0.1
        fifth = [sum(counts[abs(middle - line - moved) < 3].sum() for line in SHOWN) / counts.sum() for moved in (0, 6)]
        print(f"  {prices}: {counts.sum():,.0f}, half of them within the first {np.searchsorted(np.cumsum(counts), counts.sum() / 2) / 5 + 0.2:.0f}%")
        print("    within 1.5 points of a line, as a multiple of the stretches next to it: " + ", ".join(f"{line}%: {times:.2f} (give or take {margin:.2f})" for line in SHOWN + nobody for _, times, margin in [near(counts, 0, 0.2, line, 1.5, 3, 8)]))
        print(f"    within 3 points of one of the five lines: {percent(fifth[0])}; the same with every line moved down by 6 points: {percent(fifth[1])}")
        gone = add(studies, every, "drawings")
        gone = gone[:, 0].sum() - gone[:, 1].sum()
        zones = {f"{top:g} to {top + 3.2:g}%": counts[(middle > top) & (middle < top + 3.2)].sum() / (counts[middle > top].sum() + gone) for top in (55.2, 58.6, 61.8, 65, 68.2)}
        print("    of those that came this deep, turned in a zone as wide as the golden pocket: " + ", ".join(f"{zone}: {percent(part)}" for zone, part in zones.items()))

    print("\nWith something that confirms the line, all charts together, against the odds by distance")
    signs = list(dict.fromkeys(key[3] for key in coins[0] if key[0] == "confirmed"))
    for prices, studies in both.items():
        for entry, name in (("order", "an order at the line"), ("candle", "after a candle that turns")):
            print(f"  {prices}, {name}")
            for sign in signs:
                parts = []
                for title, lines in (("61.8%", [61.8]), ("the five lines", SHOWN), ("five lines nobody draws", nobody)):
                    done, won, _, better, margin, *_ = compare(sum(add(studies, every, "confirmed", line, sign, entry) for line in lines))
                    parts.append(f"{title}: {done:,} trades, {percent(won)} won, {points(better, margin)}")
                print(f"    {sign:<20} " + "; ".join(parts))

    print("\nOther stops and targets, all charts together")
    for prices, studies in both.items():
        for line, stop, target in STOPS:
            done, won, lucky_share, better, margin, mean, after = compare(add(studies, every, "stop", line, stop, target))
            print(f"  {prices}: in at {line}%, stop at {stop}%, target at {target}%: {done:,} trades, {percent(won)} won, by distance {percent(lucky_share)}, {points(better, margin)}, average {mean:+.3%}, after fees {after:+.3%}")

    print("\nTargets beyond the old high or low: how often the price got there before it fell back to where the pullback had ended")
    for prices, studies in both.items():
        further = add(studies, every, "further")
        for target in TARGETS:
            weeks = add(studies, every, "target", target)
            done, reached, lucky_share = int(weeks[:, 0].sum()), *(weeks[:, 1:3].sum(axis=0) / weeks[:, 0].sum())
            print(f"  {prices}: {target}%: {percent(reached)} of {done:,}, by distance {percent(lucky_share)}; moves that ended within 2 points of it: {near(further, 100, 1, target, 2, 3, 9)[1]:.2f} times as many as next to it")

    print("\nOther settings of the drawing, the trade at 61.8%")
    for prices, studies in both.items():
        found = {(chart, deviation, depth): compare(add(studies, [minutes], "setting", deviation, depth)) for minutes, chart in CHARTS.items() for deviation in DEVIATIONS for depth in DEPTHS}
        found = {key: one for key, one in found.items() if one[0] >= 30}
        above, below = (sum(sign * one[3] > one[4] for one in found.values()) for sign in (1, -1))
        print(f"  {prices}: {len(found)} settings with 30 trades or more; {above} won more often than luck explains, {below} less often; {sum(one[6] > 0 for one in found.values())} made money after fees")

    groups = {**both, "Bitcoin": coins[:1], "Ether": coins[1:]}
    write("levels.csv", ["prices", "chart", "line", "drawings", "already_passed", *result, "touched_and_clear", "bounced", "bounced_margin"], [
        [prices, chart, line, *share(add(studies, minutes, "seen", line))[:2], *compare(add(studies, minutes, "line", line)), *share(add(studies, minutes, "bounce", line))]
        for prices, studies in groups.items() for chart, minutes in charts.items() if prices in both or chart == "all" for line in LEVELS])
    write("confirmed.csv", ["prices", "chart", "line", "confirmed_by", "entry", *result], [
        [prices, chart, line, sign, entry, *compare(weeks)]
        for prices, studies in both.items() for chart, minutes in charts.items() for line in sorted(SHOWN + NEARBY) for sign in signs for entry in ("order", "candle")
        for weeks in [add(studies, minutes, "confirmed", line, sign, entry)] if weeks[:, 0].sum()])
    write("stops.csv", ["prices", "chart", "line", "stop", "target", *result], [
        [prices, chart, *key, *compare(add(studies, minutes, "stop", *key))] for prices, studies in both.items() for chart, minutes in charts.items() for key in STOPS])
    write("settings.csv", ["prices", "chart", "deviation", "depth", *result], [
        [prices, chart, deviation, depth, *compare(weeks)] for prices, studies in both.items() for minutes, chart in CHARTS.items() for deviation in DEVIATIONS for depth in DEPTHS
        for weeks in [add(studies, [minutes], "setting", deviation, depth)] if weeks[:, 0].sum()])
    write("targets.csv", ["prices", "chart", "target", "moves", "reached", "by_distance", "difference", "margin"], [
        [prices, chart, target, *compare(np.pad(add(studies, minutes, "target", target), ((0, 0), (0, 2))))[:5]] for prices, studies in both.items() for chart, minutes in charts.items() for target in TARGETS])
    ends = [add(studies, minutes, "ends").reshape(-1, 5).sum(axis=1) for prices, studies in both.items() for minutes in charts.values()]
    write("ends.csv", ["from", "to", *(f"{prices.lower().replace(' ', '_')}_{chart.replace(' ', '_')}" for prices in both for chart in charts)], [[depth, depth + 1, *(int(one[depth]) for one in ends)] for depth in range(100)])
