"""Do the best Supertrend settings stay the best? 2,346 of them, on two years of Bitcoin and Ether candles.

Needs numpy, and two free files in the same folder:
  bitcoin-5-minute.csv   from https://backtrial.com/tests/prices/bitcoin-5-minute.csv
  ether-5-minute.csv     from https://backtrial.com/tests/prices/ether-5-minute.csv

    python3 supertrend_settings.py

The rule: buy when the Supertrend line flips to below the price, turn round and sell short when it flips to above it,
always with the whole account. A flip counts when the candle closes and is traded at the next candle's opening price.
No spread or interest, and no fees except where it says so. Takes about a minute and writes results.csv.
"""
import csv
from concurrent.futures import ProcessPoolExecutor
from typing import NamedTuple

import numpy as np

LENGTHS = range(5, 51)  # candles in the average true range
FACTORS = [round(1 + step / 10, 1) for step in range(51)]  # 1.0 to 6.0 times that range
SETTINGS = [(length, factor) for length in LENGTHS for factor in FACTORS]
POPULAR = [(10, 3.0), (7, 3.0), (14, 3.0), (7, 2.0), (10, 2.0), (10, 1.0), (14, 4.0), (20, 4.0), (10, 5.0)]
COINS = {"BTC": "bitcoin", "ETH": "ether"}
MINUTES = [5, 15, 60, 240]
FEE = 0.001  # on every order, where fees are counted: a trade is one order in and one out
START = 200  # the first candle that may be traded
DIVIDE = "2025-10-01"  # settings are picked on the year before this and then traded in the year after it


class Market(NamedTuple):
    name: str
    candles: np.ndarray  # one row each: open, high, low, close
    divide: int


def coin(name, minutes):
    """Longer candles are put together from the 5-minute ones."""
    with open(f"{COINS[name]}-5-minute.csv", newline="") as file:
        rows = list(csv.DictReader(file))
    count = minutes // 5
    opened, high, low, close = (np.array([float(row[key]) for row in rows]).reshape(-1, count) for key in ("open", "high", "low", "close"))
    candles = np.stack([opened[:, 0], high.max(axis=1), low.min(axis=1), close[:, -1]], axis=1)
    return Market(f"{name} {minutes}m", candles, next(i for i, row in enumerate(rows[::count]) if row["time"] >= DIVIDE))


class Account(NamedTuple):
    balance: np.ndarray  # what 1 becomes with the last trade closed at the last price
    trades: np.ndarray
    results: list  # of the finished trades: one array of results per candle, and one of the settings they belong to


def walk(candles, settings, begin, end, keep=False):
    """Go through the candles once with every setting at the same time. Nothing is traded before `begin`."""
    lengths, factors = np.array(settings).T
    size = len(settings)
    reach, upper, lower, up = np.zeros(size), np.full(size, np.inf), np.full(size, -np.inf), np.zeros(size, bool)
    balance, paid, side, trades = np.ones(size), np.ones(size), np.zeros(size), np.zeros(size, int)
    flipped, results, before = np.array([], int), [], candles[0, 3]
    for i, (opened, high, low, close) in enumerate(candles[:end].tolist()):
        if len(flipped):  # when the candle before this one closed
            result = side[flipped] * (opened / paid[flipped] - 1)
            finished = side[flipped] != 0
            balance[flipped] *= 1 + result
            trades[flipped] += finished
            if keep:
                results.append((flipped[finished], result[finished]))
            side[flipped] = np.where(up[flipped], 1, -1)
            paid[flipped] = opened
        # the average true range: a plain average of the first ones, then Wilder's running one
        true_range = high - low if i == 0 else max(high, before) - min(low, before)
        reach += (true_range - reach) / np.minimum(i + 1, lengths)
        middle = (high + low) / 2
        top, bottom = middle + factors * reach, middle - factors * reach
        # each band only moves towards the price, until the price closes beyond it
        upper = np.where((top < upper) | (before > upper), top, upper)
        lower = np.where((bottom > lower) | (before < lower), bottom, lower)
        was, up = up, np.where(up, close >= lower, close > upper)
        if i < 50:  # no line until there are enough candles for the average
            early = i < lengths - 1
            upper[early], lower[early], up[early] = np.inf, -np.inf, False
        flipped = np.flatnonzero(up != was) if begin <= i < end - 1 else flipped[:0]
        before = close
    balance *= 1 + side * (candles[end - 1, 3] / paid - 1)
    return Account(balance, trades + (side != 0), results)


def kept(account, fee=FEE):
    """What 1 becomes when every order pays the fee."""
    return account.balance * (1 - fee) ** (2 * account.trades)


def popular(candles, begin):
    """Results of the finished trades of each well-known setting."""
    found = walk(candles, POPULAR, begin, len(candles), keep=True).results
    which, results = (np.concatenate([one[k] for one in found]) for k in (0, 1))
    return {setting: results[which == i] for i, setting in enumerate(POPULAR)}


def study(name, minutes):
    market = coin(name, minutes)
    candles, divide = market.candles, market.divide
    return market.name, len(candles) - START, popular(candles, START), walk(candles, SETTINGS, START, divide), walk(candles, SETTINGS, divide, len(candles))


def chance(seed, candles=250_000, steps=60):
    """The well-known settings on candles that move by chance and nothing else, each made of 60 small steps."""
    walk_ = np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.0005, candles * steps))).reshape(candles, steps)
    opened = np.append(1.0, walk_[:-1, -1])
    made = np.stack([opened, np.maximum(opened, walk_.max(axis=1)), np.minimum(opened, walk_.min(axis=1)), walk_[:, -1]], axis=1)
    return popular(made, START)


def describe(results, candles):
    won, lost = results[results > 0], results[results <= 0]
    error = results.std() / len(results) ** 0.5
    return (
        f"{len(results):>6,} trades, {1000 * len(results) / candles:>5.1f} per 1,000 candles  {len(won) / len(results):.1%} won, {np.mean((1 + results) * (1 - FEE) ** 2 > 1):.1%} after fees"
        f"  average win {won.mean():.2%}, loss {-lost.mean():.2%}, trade {results.mean():+.3%} (give or take {1.96 * error:.3%})"
    )


if __name__ == "__main__":
    markets = [(name, minutes) for minutes in MINUTES for name in COINS]
    with ProcessPoolExecutor(4) as pool:
        lucky, studies = pool.map(chance, range(4)), pool.map(study, *zip(*markets))
        lucky, studies = list(lucky), list(studies)

    print(f"{len(SETTINGS):,} settings\n\nPure chance, a million candles")
    for setting in POPULAR:
        print(f"  {setting[0]:>2}, {setting[1]:g} ", describe(np.concatenate([run[setting] for run in lucky]), 1_000_000 - 4 * START))
    for minutes in MINUTES:
        found = [one for one in studies if one[0].endswith(f" {minutes}m")]
        candles = sum(one[1] for one in found)
        print(f"\n{minutes} minutes, {candles:,} candles")
        for setting in POPULAR:
            print(f"  {setting[0]:>2}, {setting[1]:g} ", describe(np.concatenate([one[2][setting] for one in found]), candles))

    print("\nAfter fees: the best setting of the first year, what it made then, and what it made in the second")
    usual = SETTINGS.index((10, 3.0))
    for name, _, _, before, after in studies:
        first, second = kept(before), kept(after)
        best = first.argmax()
        one = [f"{10_000 * value:,.0f}" for value in (first[best], second[best], second.mean(), first[usual], second[usual])]
        print(f"  {name:<9}{SETTINGS[best][0]:>3}, {SETTINGS[best][1]:<4g} 10,000 -> {one[0]:>7}, then {one[1]:>7}   a setting picked blind {one[2]:>7}   10, 3: {one[3]}, then {one[4]}")

    print("\nAfter fees: what 10,000 became in the two years together, and the number of trades")
    for name, _, _, before, after in studies:
        both, trades = kept(before) * kept(after), before.trades + after.trades
        for what, chosen in (("multiplier", [(10, float(factor)) for factor in range(1, 7)]), ("length", [(length, 3.0) for length in (5, 7, 10, 14, 20, 50)])):
            row = [f"{length} and {factor:g}: {10_000 * both[i]:,.0f} ({trades[i]:,})" for length, factor in chosen for i in [SETTINGS.index((length, factor))]]
            print(f"  {name:<9}by {what}: {', '.join(row)}")

    print(f"\nHow many of the {len(SETTINGS):,} settings made money: in the first year, in the second, and in both")
    for name, _, _, before, after in studies:
        for fee in (0, FEE):
            first, second = kept(before, fee) > 1, kept(after, fee) > 1
            print(f"  {name:<9}{f'after {fee:.1%} on every order' if fee else 'before fees':<24} {first.sum():>5,} {second.sum():>5,} {(first & second).sum():>5,}")

    with open("results.csv", "w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["market", "length", "multiplier", "10000_becomes_first_year", "10000_becomes_second_year", "first_year_after_fees", "second_year_after_fees", "trades_first_year", "trades_second_year"])
        for name, _, _, before, after in studies:
            made = [(10_000 * line).round().astype(int) for line in (before.balance, after.balance, kept(before), kept(after))]
            for i, setting in enumerate(SETTINGS):
                writer.writerow([name, *setting, *(line[i] for line in made), before.trades[i], after.trades[i]])
