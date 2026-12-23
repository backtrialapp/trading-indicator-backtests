"""Do the best RSI settings stay the best? 2,009 of them, on 27 years of exchange rates and two years of 5-minute coin prices.

Needs numpy, and two free files in the same folder:
  eurofxref-hist.csv      from https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip
  eth-btc-5-minutes.csv   from https://backtrial.com/tests/prices/eth-btc-5-minutes.csv

    python3 rsi_settings.py

The rule: buy when RSI comes back up through the lower line, turn round and sell short when it comes back down
through the upper one, always with the whole account. A signal on one candle is traded at the next candle's price.
No spread or interest, and no fees except where it says so. Takes about a minute and writes results.csv.
"""
import csv
from concurrent.futures import ProcessPoolExecutor
from typing import NamedTuple

import numpy as np

LENGTHS = range(2, 51)
LINES = range(5, 46)  # the lower line; the upper one is as far from 100
POPULAR = [(2, 10), (7, 20), (9, 25), (9, 30), (14, 20), (14, 30), (21, 30), (21, 35)]
USUAL = (14, 30)
CURRENCIES = ["EUR/USD", "GBP/USD", "USD/JPY", "USD/CHF", "AUD/USD", "USD/CAD", "NZD/USD"]
COINS = ["ETH", "BTC"]
MINUTES = [5, 15, 60]
FEE = 0.001  # on every order, where fees are counted: a trade is one order in and one out


class Market(NamedTuple):
    name: str
    prices: np.ndarray
    start: int  # the first candle that may be traded, once RSI has settled
    divide: int  # settings are picked on the candles before this one and then traded from it


def currency(name):
    """One rate a day. The bank quotes one euro in every currency, so a pair is one rate over the other."""
    with open("eurofxref-hist.csv", newline="") as file:
        days = [{**day, "EUR": 1} for day in csv.DictReader(file) if "1999-01-01" <= day["Date"] <= "2026-10-31"][::-1]
    bought, paid_with = name.split("/")
    prices = np.array([float(day[paid_with]) / float(day[bought]) for day in days])
    return Market(name, prices, 200, next(i for i, day in enumerate(days) if day["Date"] >= "2013-01-01"))


def coin(name, minutes):
    """A longer candle closes on the same price as the last 5-minute one inside it."""
    with open("eth-btc-5-minutes.csv", newline="") as file:
        rows = list(csv.DictReader(file))[:: minutes // 5]
    prices = np.array([float(row[name.lower()]) for row in rows])
    return Market(f"{name} {minutes}m", prices, 200, next(i for i, row in enumerate(rows) if row["time"] >= "2025-10-01"))


def rsi(prices, lengths):
    """Wilder's RSI, one row for each length."""
    weight = 1 / np.array(lengths, float)
    up, down = np.zeros(len(weight)), np.zeros(len(weight))
    lines = np.full((len(prices), len(weight)), 50.0)
    for i, move in enumerate(np.diff(prices).tolist(), 1):
        up += weight * (max(move, 0) - up)
        down += weight * (max(-move, 0) - down)
        lines[i] = 100 * up / np.maximum(up + down, 1e-300)
    return lines.T


def signals(line, lower, out=False):
    """1 where RSI comes back up through the lower line, -1 where it comes back down through the upper one.

    With `out`, the signal comes earlier: the moment RSI goes outside its lines.
    """
    before, now, sign = line[:-1], line[1:], np.zeros(len(line), np.int8)
    if out:
        sign[1:][(before >= lower) & (now < lower)] = 1
        sign[1:][(before <= 100 - lower) & (now > 100 - lower)] = -1
        return sign
    sign[1:][(before <= lower) & (now > lower)] = 1
    sign[1:][(before >= 100 - lower) & (now < 100 - lower)] = -1
    return sign


def trade(prices, sign, start, end, short=True):
    """Results of the finished trades, what 1 becomes with the last trade closed on the last candle, and how many trades that took."""
    at = np.flatnonzero(sign[start : end - 1]) + start
    if not len(at):
        return np.array([]), 1.0, 0
    at = at[np.append(True, np.diff(sign[at]) != 0)]  # a second signal the same way changes nothing
    side, filled = sign[at], np.append(prices[at + 1], prices[end - 1])
    results = side * (filled[1:] / filled[:-1] - 1)
    if not short:
        results[side < 0] = 0
    return results[:-1], float(np.prod(1 + results)), len(results)


def dips(line, lower):
    """How often RSI goes outside its lines, per 1,000 candles, each side counted on its own and then averaged."""
    before, now = line[:-1], line[1:]
    count = np.count_nonzero((before >= lower) & (now < lower)) + np.count_nonzero((before <= 100 - lower) & (now > 100 - lower))
    return 1000 * count / 2 / len(now)


def every_setting(prices, lines, begin, end, out=False, short=True):
    """What 1 becomes with each setting, and how many trades that takes."""
    return np.array([[trade(prices, signals(line, lower, out), begin, end, short)[1:] for lower in LINES] for line in lines]).transpose(2, 0, 1)


def study(market):
    name, prices, start, divide = market
    lines = rsi(prices, LENGTHS)
    popular = {}
    for length, lower in POPULAR:
        line = lines[length - 2]
        popular[length, lower] = trade(prices, signals(line, lower), start, len(prices))[0], dips(line[start:], lower)

    before, after = every_setting(prices, lines, start, divide), every_setting(prices, lines, divide, len(prices))
    # after a signal, was the price on the right side a number of candles later?
    sign = signals(lines[USUAL[0] - 2], USUAL[1])
    right = {}
    for later in (1, 5, 10, 20):
        at = np.flatnonzero(sign[start : len(prices) - 1 - later]) + start
        right[later] = sign[at] * (prices[at + 1 + later] / prices[at + 1] - 1)
    return name, len(prices), popular, before, after, right


def other_ways(name):
    """The currencies again: the pick and a blind pick with other dividing years, and with two other ways to trade."""
    _, prices, start, divide = currency(name)
    lines, answers = rsi(prices, LENGTHS), {}
    with open("eurofxref-hist.csv", newline="") as file:
        dates = [day["Date"] for day in csv.DictReader(file) if "1999-01-01" <= day["Date"] <= "2026-10-31"][::-1]
    cuts = {f"Divided at {year}": (next(i for i, date in enumerate(dates) if date >= f"{year}-01-01"), {}) for year in range(2004, 2023)}
    ways = {"Traded the moment RSI goes outside its lines": (divide, {"out": True}), "Buying only, never short": (divide, {"short": False})}
    for what, (cut, how) in (cuts | ways).items():
        before, after = every_setting(prices, lines, start, cut, **how)[0], every_setting(prices, lines, cut, len(prices), **how)[0]
        answers[what] = after.flat[before.argmax()], after.mean()
    return answers


def chance(seed, candles=1_000_000):
    """The popular settings on prices that move by chance and nothing else."""
    prices = np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.004, candles)))
    lengths = sorted({length for length, _ in POPULAR})
    lines = dict(zip(lengths, rsi(prices, lengths)))
    return {
        (length, lower): (trade(prices, signals(lines[length], lower), 1000, candles)[0], dips(lines[length][1000:], lower))
        for length, lower in POPULAR
    }


def describe(results):
    won, lost = results[results > 0], results[results <= 0]
    error = results.std() / len(results) ** 0.5
    return (
        f"{len(results):>7,} trades  {len(won) / len(results):.1%} won  average win {won.mean():.2%}, loss {-lost.mean():.2%},"
        f" trade {results.mean():+.3%} (give or take {1.96 * error:.3%})"
    )


if __name__ == "__main__":
    markets = [currency(name) for name in CURRENCIES] + [coin(name, minutes) for minutes in MINUTES for name in COINS]
    with ProcessPoolExecutor(4) as pool:
        lucky = pool.map(chance, range(4))
        studies = list(pool.map(study, markets))
        others = list(pool.map(other_ways, CURRENCIES))
        lucky = list(lucky)
    groups = {"Currencies, daily": CURRENCIES} | {f"Coins, {m} minutes": [f"{name} {m}m" for name in COINS] for m in MINUTES}

    print(f"{len(LENGTHS) * len(LINES):,} settings\n")
    print("Pure chance, four million candles")
    for key in POPULAR:
        print(f"  {key[0]:>2} with {key[1]}/{100 - key[1]}  {describe(np.concatenate([run[key][0] for run in lucky]))}  outside {np.mean([run[key][1] for run in lucky]):.1f} times per 1,000")
    for group, names in groups.items():
        found = [one for one in studies if one[0] in names]
        print(f"\n{group}, {sum(one[1] for one in found):,} candles")
        for key in POPULAR:
            print(f"  {key[0]:>2} with {key[1]}/{100 - key[1]}  {describe(np.concatenate([one[2][key][0] for one in found]))}  outside {np.mean([one[2][key][1] for one in found]):.1f} times per 1,000")
        for later in (1, 5, 10, 20):
            moves = np.concatenate([one[5][later] for one in found])
            print(f"  {later:>2} candles after a signal of 14 with 30/70: right {np.mean(moves > 0):.1%} of {len(moves):,}, average {moves.mean():+.3%}")

    print("\nThe best setting of the first years, what it made then, and what it made afterwards")
    rows = {}
    for name, _, _, (before, _), (after, _), _ in studies:
        best = np.unravel_index(before.argmax(), before.shape)
        usual = before[USUAL[0] - 2, USUAL[1] - 5], after[USUAL[0] - 2, USUAL[1] - 5]
        rows[name] = before[best], after[best], after.mean(), *usual
        print(
            f"  {name:<8} {LENGTHS[best[0]]:>2} with {LINES[best[1]]}/{100 - LINES[best[1]]}  10,000 -> {10_000 * before[best]:>6,.0f}, then {10_000 * after[best]:>6,.0f}"
            f"   a setting picked blind {10_000 * after.mean():>6,.0f}   14 with 30/70: {10_000 * usual[0]:,.0f}, then {10_000 * usual[1]:,.0f}"
        )
    for group, names in groups.items():
        average = 10_000 * np.mean([rows[name] for name in names], axis=0)
        print(f"  {group}: {average[0]:,.0f}, then {average[1]:,.0f}; picked blind {average[2]:,.0f}; {sum(rows[name][1] > 1 for name in names)} of {len(names)} made money afterwards")

    print("\nThe currencies again, in other ways: what the best setting made afterwards, and what a blind pick made")
    for what in others[0]:
        pick, blind = np.mean([one[what] for one in others], axis=0) - 1
        print(f"  {what}: {pick:+.1%}, blind {blind:+.1%}; {sum(one[what][0] > 1 for one in others)} of {len(others)} made money")

    print(f"\nHow many of the {len(LENGTHS) * len(LINES):,} settings made money: in the first part, in the second, and in both")
    for name, _, _, before, after, _ in studies:
        for fee in (0, FEE):
            first, second = ((balance * (1 - fee) ** (2 * trades) > 1) for balance, trades in (before, after))
            print(f"  {name:<8} {f'after {fee:.1%} on every order' if fee else 'before fees':<24} {first.sum():>5,} {second.sum():>5,} {(first & second).sum():>5,}")

    with open("results.csv", "w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["market", "length", "lower_line", "upper_line", "10000_becomes_before", "10000_becomes_after", "trades_before", "trades_after"])
        for name, _, _, (before, trades_before), (after, trades_after), _ in studies:
            for i, length in enumerate(LENGTHS):
                for j, lower in enumerate(LINES):
                    writer.writerow([name, length, lower, 100 - lower, round(10_000 * before[i, j]), round(10_000 * after[i, j]), int(trades_before[i, j]), int(trades_after[i, j])])
