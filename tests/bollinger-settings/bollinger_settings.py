"""Do the best Bollinger Bands settings stay the best? 2,016 of them, on 27 years of exchange rates and two years of 5-minute coin prices.

Needs numpy, and two free files in the same folder:
  eurofxref-hist.csv      from https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip
  eth-btc-5-minutes.csv   from https://backtrial.com/tests/prices/eth-btc-5-minutes.csv

    python3 bollinger_settings.py

Two opposite rules, both always with the whole account:
  turn back   buy when the price comes back up through the lower band, sell short when it comes back down through the upper one
  go on       buy when the price closes above the upper band, sell short when it closes below the lower one
A signal on one candle is traded at the next candle's price. No spread or interest, and no fees except where it
says so. Takes about a minute and writes results.csv.
"""
import csv
from concurrent.futures import ProcessPoolExecutor
from typing import NamedTuple

import numpy as np

LENGTHS = range(5, 101)
WIDTHS = [round(1 + step / 10, 1) for step in range(21)]  # 1.0 to 3.0 standard deviations
POPULAR = [(10, 1.9), (20, 2.0), (50, 2.1), (10, 1.5), (20, 1.0), (20, 2.5), (20, 3.0)]
WAYS = ["turn back", "go on"]
CURRENCIES = ["EUR/USD", "GBP/USD", "USD/JPY", "USD/CHF", "AUD/USD", "USD/CAD", "NZD/USD"]
COINS = ["ETH", "BTC"]
MINUTES = [5, 15, 60]
FEE = 0.001  # on every order, where fees are counted: a trade is one order in and one out
OTHER_YEARS = range(2004, 2023)  # to divide the currencies at, in place of 2013


class Market(NamedTuple):
    name: str
    prices: np.ndarray
    start: int  # the first candle that may be traded
    divide: int  # settings are picked on the candles before this one and then traded from it


def bank_days():
    """The bank's file, oldest day first."""
    with open("eurofxref-hist.csv", newline="") as file:
        return [{**day, "EUR": 1} for day in csv.DictReader(file) if "1999-01-01" <= day["Date"] <= "2026-10-31"][::-1]


def first_day(days, date):
    return next(i for i, day in enumerate(days) if day["Date"] >= date)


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


def distance(prices, length):
    """How many standard deviations each price is above or below the average of the last `length` prices."""
    windows = np.lib.stride_tricks.sliding_window_view(prices, length)
    middle, spread = windows.mean(axis=1), windows.std(axis=1)
    away = np.zeros(len(prices))
    moved = spread > 1e-9 * middle  # prices that stood still have no bands to leave
    np.divide(prices[length - 1 :] - middle, spread, out=away[length - 1 :], where=moved)
    return away.round(6)  # so a price exactly on a band counts as inside, whatever its last digits say


def signals(away, width, way):
    """1 to buy, -1 to sell short, 0 for nothing, for each candle."""
    low, high, sign = away < -width, away > width, np.zeros(len(away), np.int8)
    if way == "go on":
        buy, sell = high[1:] & ~high[:-1], low[1:] & ~low[:-1]
    else:
        buy, sell = low[:-1] & ~low[1:], high[:-1] & ~high[1:]
    sign[1:][buy] = 1
    sign[1:][sell] = -1  # from below one band to above the other in one candle: the sell signal counts
    return sign


def trade(prices, sign, start, end):
    """Results of the finished trades, what 1 becomes with the last trade closed on the last candle, and how many trades that took."""
    at = np.flatnonzero(sign[start : end - 1]) + start
    if not len(at):
        return np.array([]), 1.0, 0
    at = at[np.append(True, np.diff(sign[at]) != 0)]  # a second signal the same way changes nothing
    filled = np.append(prices[at + 1], prices[end - 1])
    results = sign[at] * (filled[1:] / filled[:-1] - 1)
    return results[:-1], float(np.prod(1 + results)), len(results)


def every_setting(prices, lines, begin, end, way):
    """What 1 becomes with each setting, and how many trades that takes."""
    return np.array([[trade(prices, signals(away, width, way), begin, end)[1:] for width in WIDTHS] for away in lines]).transpose(2, 0, 1)


def popular(prices, start):
    """The well-known settings: the share of prices inside the bands, and the results of both rules."""
    found = {}
    for length, width in POPULAR:
        away = distance(prices, length)
        found[length, width] = np.mean(np.abs(away[start:]) <= width), {way: trade(prices, signals(away, width, way), start, len(prices))[0] for way in WAYS}
    return found


def study(market):
    name, prices, start, divide = market
    lines = [distance(prices, length) for length in LENGTHS]
    parts = {way: (every_setting(prices, lines, start, divide, way), every_setting(prices, lines, divide, len(prices), way)) for way in WAYS}
    # after the first close outside the bands (20, 2), was the price further out a number of candles later?
    sign, further = signals(distance(prices, 20), 2.0, "go on"), {}
    for later in (1, 5, 10, 20):
        at = np.flatnonzero(sign[start : len(prices) - 1 - later]) + start
        further[later] = sign[at] * (prices[at + 1 + later] / prices[at + 1] - 1)
    return name, len(prices) - start, popular(prices, start), parts, further


def other_years(name):
    """The currencies with other dividing years: what the best setting before each year made after it, and what a blind pick made."""
    days, prices = bank_days(), currency(name).prices
    lines, answers = [distance(prices, length) for length in LENGTHS], {}
    for way in WAYS:
        for year in OTHER_YEARS:
            divide = first_day(days, f"{year}-01-01")
            before, after = (every_setting(prices, lines, *part, way)[0] for part in ((200, divide), (divide, len(prices))))
            answers[way, year] = after.flat[before.argmax()], after.mean()
    return answers


def chance(seed, candles=1_000_000):
    """The well-known settings on prices that move by chance and nothing else."""
    return popular(np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.004, candles))), 200)


def describe(results, candles):
    won, lost = results[results > 0], results[results <= 0]
    error = results.std() / len(results) ** 0.5
    return (
        f"{len(results):>7,} trades, {1000 * len(results) / candles:>5.1f} per 1,000 candles  {len(won) / len(results):.1%} won"
        f"  average win {won.mean():.2%}, loss {-lost.mean():.2%}, trade {results.mean():+.3%} (give or take {1.96 * error:.3%})"
    )


def show(found, candles):
    for key in POPULAR:
        print(f"  {key[0]:>2}, {key[1]}  {np.mean([one[key][0] for one in found]):.1%} of prices inside the bands")
        for way in WAYS:
            print(f"    {way:<10}{describe(np.concatenate([one[key][1][way] for one in found]), candles)}")


if __name__ == "__main__":
    markets = [currency(name) for name in CURRENCIES] + [coin(name, minutes) for minutes in MINUTES for name in COINS]
    with ProcessPoolExecutor(4) as pool:
        lucky, studies, others = pool.map(chance, range(4)), pool.map(study, markets), pool.map(other_years, CURRENCIES)
        lucky, studies, others = list(lucky), list(studies), list(others)
    groups = {"Currencies, daily": CURRENCIES} | {f"Coins, {m} minutes": [f"{name} {m}m" for name in COINS] for m in MINUTES}
    many = len(LENGTHS) * len(WIDTHS)

    print(f"{many:,} settings\n\nPure chance, four million candles")
    show(lucky, 4 * 999_800)
    for group, names in groups.items():
        found = [one for one in studies if one[0] in names]
        candles = sum(one[1] for one in found)
        print(f"\n{group}, {candles:,} candles")
        show([one[2] for one in found], candles)
        for later in (1, 5, 10, 20):
            moves = np.concatenate([one[4][later] for one in found])
            print(f"  {later:>2} candles after a first close outside 20, 2: further out {np.mean(moves > 0):.1%} of {len(moves):,}, average {moves.mean():+.3%}")

    for way in WAYS:
        print(f"\nThe best setting of the first part with the rule '{way}', what it made then, and what it made afterwards")
        rows = {}
        for name, _, _, parts, _ in studies:
            (before, _), (after, _) = parts[way]
            best = np.unravel_index(before.argmax(), before.shape)
            rows[name] = before[best], after[best], after.mean()
            print(f"  {name:<8} {LENGTHS[best[0]]:>3}, {WIDTHS[best[1]]}  10,000 -> {10_000 * before[best]:>6,.0f}, then {10_000 * after[best]:>6,.0f}   a setting picked blind {10_000 * after.mean():>6,.0f}")
        for group, names in groups.items():
            average = 10_000 * np.mean([rows[name] for name in names], axis=0)
            print(f"  {group}: {average[0]:,.0f}, then {average[1]:,.0f}; picked blind {average[2]:,.0f}; {sum(rows[name][1] > 1 for name in names)} of {len(names)} made money afterwards")
        print("  The currencies with other dividing years: the best setting afterwards, and a blind pick")
        for year in OTHER_YEARS:
            pick, blind = np.mean([one[way, year] for one in others], axis=0) - 1
            print(f"    {year}: {pick:+.1%}, blind {blind:+.1%}")

    print(f"\nHow many of the {many:,} settings made money: in the first part, in the second, and in both")
    for name, _, _, parts, _ in studies:
        for way in WAYS:
            for fee in (0, FEE):
                first, second = ((balance * (1 - fee) ** (2 * trades) > 1) for balance, trades in parts[way])
                print(f"  {name:<8} {way:<10}{f'after {fee:.1%} on every order' if fee else 'before fees':<24} {first.sum():>5,} {second.sum():>5,} {(first & second).sum():>5,}")

    with open("results.csv", "w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["market", "rule", "length", "width", "10000_becomes_before", "10000_becomes_after", "trades_before", "trades_after"])
        for name, _, _, parts, _ in studies:
            for way in WAYS:
                (before, trades_before), (after, trades_after) = parts[way]
                for i, length in enumerate(LENGTHS):
                    for j, width in enumerate(WIDTHS):
                        writer.writerow([name, way, length, width, round(10_000 * before[i, j]), round(10_000 * after[i, j]), int(trades_before[i, j]), int(trades_after[i, j])])
