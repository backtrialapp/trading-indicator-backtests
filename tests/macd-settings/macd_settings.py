"""Do the best MACD settings stay the best? 18,036 of them, on 27 years of exchange rates and two years of 5-minute coin prices.

Needs numpy, and two free files in the same folder:
  eurofxref-hist.csv      from https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip
  eth-btc-5-minutes.csv   from https://backtrial.com/tests/prices/eth-btc-5-minutes.csv

    python3 macd_settings.py

The rule: buy when the MACD line crosses above its signal line, turn round and sell short when it crosses below,
always with the whole account. A crossing on one candle is traded at the next candle's price. No spread or
interest, and no fees except where it says so. Takes about two minutes and writes results.csv.
"""
import csv
from concurrent.futures import ProcessPoolExecutor
from typing import NamedTuple

import numpy as np

FAST, SLOW, SIGNAL = range(3, 25), range(10, 61), range(3, 21)
PAIRS = [(fast, slow) for fast in FAST for slow in SLOW if fast < slow]
POPULAR = [(12, 26, 9), (8, 17, 9), (8, 17, 5), (5, 13, 3), (5, 35, 5), (3, 10, 16), (24, 52, 18)]
CURRENCIES = ["EUR/USD", "GBP/USD", "USD/JPY", "USD/CHF", "AUD/USD", "USD/CAD", "NZD/USD"]
COINS = ["ETH", "BTC"]
MINUTES = [5, 15, 60]
FEE = 0.001  # on every order, where fees are counted: a trade is one order in and one out
STRETCHES = [(2000, 2005), (2005, 2010), (2010, 2015), (2015, 2020), (2020, 2027)]  # each up to the second year
OTHER_YEARS = range(2004, 2023, 2)  # to divide the currencies at, in place of 2013


class Market(NamedTuple):
    name: str
    prices: np.ndarray
    start: int  # the first candle that may be traded, once the averages have settled
    divide: int  # settings are picked on the candles before this one and then traded from it


def bank_days():
    """The bank's file, oldest day first."""
    with open("eurofxref-hist.csv", newline="") as file:
        return [{**day, "EUR": 1} for day in csv.DictReader(file) if "1999-01-01" <= day["Date"] <= "2026-10-31"][::-1]


def first_day(days, date):
    return next((i for i, day in enumerate(days) if day["Date"] >= date), len(days))


def currency(name):
    """One rate a day. The bank quotes one euro in every currency, so a pair is one rate over the other."""
    days = bank_days()
    bought, paid_with = name.split("/")
    return Market(name, np.array([float(day[paid_with]) / float(day[bought]) for day in days]), 200, first_day(days, "2013-01-01"))


def coin(name, minutes):
    """A longer candle closes on the same price as the last 5-minute one inside it."""
    with open("eth-btc-5-minutes.csv", newline="") as file:
        rows = list(csv.DictReader(file))[:: minutes // 5]
    prices = np.array([float(row[name.lower()]) for row in rows])
    return Market(f"{name} {minutes}m", prices, 200, next(i for i, row in enumerate(rows) if row["time"] >= "2025-10-01"))


class Account(NamedTuple):
    balance: np.ndarray  # what 1 becomes with the last trade closed on the last candle
    trades: np.ndarray
    won: np.ndarray
    results: list  # of the finished trades, one array per candle, for all settings together


def walk(prices, pairs, signals, begin, end, keep=False):
    """Go through the prices once with every setting at the same time. Nothing is traded before `begin`."""
    lengths = sorted({length for pair in pairs for length in pair})
    place = {length: i for i, length in enumerate(lengths)}
    fast, slow = (np.array([place[pair[k]] for pair in pairs]) for k in (0, 1))
    average = np.full(len(lengths), prices[0])
    pull, signal_pull = 2 / (np.array(lengths) + 1), 2 / (np.array(signals) + 1)
    shape = len(pairs), len(signals)
    signal, above = np.zeros(shape), np.zeros(shape, bool)
    size = shape[0] * shape[1]
    balance, paid, side, trades, won = np.ones(size), np.ones(size), np.zeros(size), np.zeros(size, int), np.zeros(size, int)
    crossed, results = np.array([], int), []
    for i, price in enumerate(prices[:end].tolist()):
        if len(crossed):  # on the candle before this one
            result = side[crossed] * (price / paid[crossed] - 1)
            finished = side[crossed] != 0
            balance[crossed] *= 1 + result
            trades[crossed] += finished
            won[crossed] += result > 0
            if keep:
                results.append(result[finished])
            side[crossed] = np.where(above.flat[crossed], 1, -1)
            paid[crossed] = price
        average += pull * (price - average)
        line = (average[fast] - average[slow])[:, None]
        signal += signal_pull * (line - signal)
        before, above = above, line > signal
        crossed = np.flatnonzero(above != before) if begin <= i < end - 1 else crossed[:0]
    balance *= 1 + side * (prices[end - 1] / paid - 1)
    return Account(balance, trades + (side != 0), won, results)


def popular(prices, begin):
    """Results of the finished trades of each well-known setting."""
    return {(fast, slow, signal): np.concatenate(walk(prices, [(fast, slow)], [signal], begin, len(prices), keep=True).results) for fast, slow, signal in POPULAR}


def study(market):
    name, prices, start, divide = market
    return name, len(prices) - start, popular(prices, start), walk(prices, PAIRS, SIGNAL, start, divide), walk(prices, PAIRS, SIGNAL, divide, len(prices))


def by_stretch(name):
    """How large a share of the settings made money in each stretch of years, before and after fees."""
    days, prices, shares = bank_days(), currency(name).prices, []
    for first, last in STRETCHES:
        account = walk(prices, PAIRS, SIGNAL, first_day(days, f"{first}-01-01"), first_day(days, f"{last}-01-01"))
        shares.append([np.mean(account.balance > 1), np.mean(account.balance * (1 - FEE) ** (2 * account.trades) > 1)])
    return shares


def divided_at(year, name):
    """What the best setting of the years before this one made afterwards, and what a blind pick made."""
    _, prices, start, _ = currency(name)
    divide = first_day(bank_days(), f"{year}-01-01")
    before, after = (walk(prices, PAIRS, SIGNAL, *part).balance for part in ((start, divide), (divide, len(prices))))
    return after[before.argmax()], after.mean()


def chance(seed, candles=500_000):
    """The well-known settings on prices that move by chance and nothing else."""
    return popular(np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.004, candles))), 1000)


def describe(results, candles):
    won, lost = results[results > 0], results[results <= 0]
    error = results.std() / len(results) ** 0.5
    return (
        f"{len(results):>7,} trades, {1000 * len(results) / candles:>5.1f} per 1,000 candles  {len(won) / len(results):.1%} won  average win {won.mean():.2%},"
        f" loss {-lost.mean():.2%}, trade {results.mean():+.3%} (give or take {1.96 * error:.3%})"
    )


if __name__ == "__main__":
    markets = [coin(name, minutes) for minutes in MINUTES for name in COINS] + [currency(name) for name in CURRENCIES]
    with ProcessPoolExecutor(4) as pool:
        studies = pool.map(study, markets)
        stretches = pool.map(by_stretch, CURRENCIES)
        others = {year: pool.map(divided_at, [year] * len(CURRENCIES), CURRENCIES) for year in OTHER_YEARS}
        lucky = list(pool.map(chance, range(4)))
        studies = list(studies)
    groups = {"Currencies, daily": CURRENCIES} | {f"Coins, {m} minutes": [f"{name} {m}m" for name in COINS] for m in MINUTES}
    many = len(PAIRS) * len(SIGNAL)
    settings = [(fast, slow, signal) for fast, slow in PAIRS for signal in SIGNAL]

    print(f"{many:,} settings\n\nPure chance, two million candles")
    for key in POPULAR:
        print(f"  {'/'.join(map(str, key)):<8}", describe(np.concatenate([run[key] for run in lucky]), 4 * 499_000))
    for group, names in groups.items():
        found = [one for one in studies if one[0] in names]
        candles = sum(one[1] for one in found)
        print(f"\n{group}, {candles:,} candles")
        for key in POPULAR:
            print(f"  {'/'.join(map(str, key)):<8}", describe(np.concatenate([one[2][key] for one in found]), candles))

    print("\nThe best setting of the first part, what it made then, and what it made afterwards")
    rows = {}
    for name, _, _, before, after in studies:
        best, usual = before.balance.argmax(), settings.index((12, 26, 9))
        rows[name] = [before.balance[best], after.balance[best], after.balance.mean(), before.balance[usual], after.balance[usual]]
        one = [f"{10_000 * value:,.0f}" for value in rows[name]]
        print(f"  {name:<8} {'/'.join(map(str, settings[best])):<8}  10,000 -> {one[0]:>7}, then {one[1]:>6}   a setting picked blind {one[2]:>6}   12/26/9: {one[3]}, then {one[4]}")
    for group, names in groups.items():
        average = 10_000 * np.mean([rows[name] for name in names], axis=0)
        print(f"  {group}: {average[0]:,.0f}, then {average[1]:,.0f}; picked blind {average[2]:,.0f}; {sum(rows[name][1] > 1 for name in names)} of {len(names)} made money afterwards")

    print("\nThe currencies with other dividing years: what the best setting made afterwards, and what a blind pick made")
    for year, found in others.items():
        pick, blind = np.mean(list(found), axis=0) - 1
        print(f"  {year}: {pick:+.1%}, blind {blind:+.1%}")

    print("\nHow large a share of the settings made money on the currencies in each stretch of years, before and after fees")
    for (first, last), (before, after) in zip(STRETCHES, np.mean(list(stretches), axis=0)):
        print(f"  {first} to {last - 1}: {before:.1%}, {after:.1%}")

    print(f"\nHow many of the {many:,} settings made money: in the first part, in the second, and in both")
    for name, _, _, before, after in studies:
        for fee in (0, FEE):
            first, second = (part.balance * (1 - fee) ** (2 * part.trades) > 1 for part in (before, after))
            print(f"  {name:<8} {f'after {fee:.1%} on every order' if fee else 'before fees':<24} {first.sum():>6,} {second.sum():>6,} {(first & second).sum():>6,}")

    with open("results.csv", "w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["market", "fast", "slow", "signal", "10000_becomes_before", "10000_becomes_after", "trades_before", "trades_after"])
        for name, _, _, before, after in studies:
            for i, setting in enumerate(settings):
                writer.writerow([name, *setting, round(10_000 * before.balance[i]), round(10_000 * after.balance[i]), before.trades[i], after.trades[i]])
