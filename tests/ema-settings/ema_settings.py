"""Does the best EMA crossover setting stay the best? 3,277 pairs, on 27 years of exchange rates and two years of 5-minute coin prices.

Needs numpy, and two free files in the same folder:
  eurofxref-hist.csv      from https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip
  eth-btc-5-minutes.csv   from https://backtrial.com/tests/prices/eth-btc-5-minutes.csv

    python3 ema_settings.py

The rule: buy when the fast average crosses above the slow one, turn round and sell short when it crosses
below, always with the whole account. A cross on one candle is traded at the next candle's price. No spread or
interest, and no fees except where it says so. Takes about a minute and writes results.csv and results-coins.csv.
"""
import csv
import math
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations, repeat

import numpy as np

FIRST, LAST = "1999-01-01", "2026-10-31"
DIVIDE = 2013  # pairs are picked on the years before it and then traded from it
SETTLE = 200  # days the averages get before the first trade
FAST = range(3, 61)
SLOW = [*range(4, 61), *range(65, 201, 5)]
PAIRS = [(fast, slow) for fast in FAST for slow in SLOW if slow > fast]
POPULAR = [(5, 13), (9, 15), (8, 21), (9, 21), (12, 26), (20, 50), (50, 200)]

COINS, MINUTES = ["ETH", "BTC"], [5, 15, 60]
YEAR_TWO = "2025-10-01"  # for the coins, pairs are picked on the year before it and then traded from it
FEE = 0.001  # on every order, where fees are counted: a trade is one order in and one out

MARKETS = ["EUR/USD", "GBP/USD", "USD/JPY", "USD/CHF", "AUD/USD", "USD/CAD", "NZD/USD"]
CURRENCIES = ["EUR", "USD", "JPY", "GBP", "CHF", "AUD", "NZD", "CAD"]


def load(market):
    """Dates and rates, oldest first. The bank quotes one euro in every currency, so a pair is one rate over the other."""
    with open("eurofxref-hist.csv", newline="") as file:
        days = [{**day, "EUR": 1} for day in csv.DictReader(file) if FIRST <= day["Date"] <= LAST][::-1]
    bought, paid_with = market.split("/")
    return [day["Date"] for day in days], np.array([float(day[paid_with]) / float(day[bought]) for day in days])


def load_coin(name, minutes):
    """Times and prices. A longer candle closes on the same price as the last 5-minute one inside it."""
    with open("eth-btc-5-minutes.csv", newline="") as file:
        rows = list(csv.DictReader(file))[:: minutes // 5]
    return [row["time"] for row in rows], np.array([float(row[name.lower()]) for row in rows])


def average(rates, length):
    weight, value, line = 2 / (length + 1), rates[0], np.empty(len(rates))
    for i, rate in enumerate(rates.tolist()):
        value += weight * (rate - value)
        line[i] = value
    return line


def trade(rates, fast, slow, start, end, wait=1, short=True):
    """Results of the finished trades, what 1 becomes with the last trade closed on the last candle, and how many trades that took."""
    side = np.sign(fast - slow)
    cross = np.flatnonzero(side[1:] != side[:-1]) + 1
    cross = cross[(cross >= start) & (cross + 1 < end)]
    if not len(cross):
        return np.array([]), 1.0, 0
    filled = np.append(rates[cross + wait], rates[end - 1])
    results = side[cross] * (filled[1:] / filled[:-1] - 1)
    if not short:
        results[side[cross] < 0] = 0
    return results[:-1], float(np.prod(1 + results)), len(results)


def cross_rate(fast, slow):
    """How often the two lines cross, per candle, when every price move is independent of the one before.

    The gap between the lines is then a weighted sum of past moves, so it changes sign with a chance of
    acos(r) / pi, where r is how closely the gap on one candle follows the gap on the candle before.
    """
    a, b = 1 - 2 / (fast + 1), 1 - 2 / (slow + 1)
    spread = a * a / (1 - a * a) + b * b / (1 - b * b) - 2 * a * b / (1 - a * b)
    follow = a**3 / (1 - a * a) + b**3 / (1 - b * b) - (a + b) * a * b / (1 - a * b)
    return math.acos(follow / spread) / math.pi


def study(market):
    dates, rates = load(market)
    lines = {length: average(rates, length) for length in {*FAST, *SLOW}}

    def every_pair(start, end):
        return np.array([trade(rates, lines[fast], lines[slow], start, end)[1] for fast, slow in PAIRS])

    popular = [trade(rates, lines[fast], lines[slow], SETTLE, len(rates)) for fast, slow in POPULAR]
    years = {}
    for year in range(2004, 2023):
        divide = next(i for i, date in enumerate(dates) if date >= f"{year}-01-01")
        years[year] = every_pair(SETTLE, divide), every_pair(divide, len(rates))
    return market, len(rates), popular, years


def pick_then_trade(market, wait, short):
    """What the best pair before the dividing year made afterwards."""
    dates, rates = load(market)
    lines = {length: average(rates, length) for length in {*FAST, *SLOW}}
    divide = next(i for i, date in enumerate(dates) if date >= f"{DIVIDE}-01-01")
    result = {pair: trade(rates, lines[pair[0]], lines[pair[1]], SETTLE, divide, wait, short)[1] for pair in PAIRS}
    fast, slow = max(result, key=result.get)
    return trade(rates, lines[fast], lines[slow], divide, len(rates), wait, short)[1]


def study_coin(name, minutes):
    times, prices = load_coin(name, minutes)
    lines = {length: average(prices, length) for length in {*FAST, *SLOW}}
    divide = next(i for i, time in enumerate(times) if time >= YEAR_TWO)

    def every_pair(start, end):
        """What 1 becomes with each pair, and how many trades that takes."""
        return np.array([trade(prices, lines[fast], lines[slow], start, end)[1:] for fast, slow in PAIRS]).T

    popular = [trade(prices, lines[fast], lines[slow], SETTLE, len(prices))[0] for fast, slow in POPULAR]
    return name, minutes, len(prices) - SETTLE, popular, every_pair(SETTLE, divide), every_pair(divide, len(prices))


if __name__ == "__main__":
    every_market = [f"{a}/{b}" for a, b in combinations(CURRENCIES, 2)]
    with ProcessPoolExecutor() as pool:
        studies = list(pool.map(study, MARKETS))
        other_ways = {
            "Traded at the same day's rate": list(pool.map(pick_then_trade, MARKETS, repeat(0), repeat(True))),
            "Buying only, never short": list(pool.map(pick_then_trade, MARKETS, repeat(1), repeat(False))),
            "Every pair of the eight currencies": list(pool.map(pick_then_trade, every_market, repeat(1), repeat(True))),
        }
        coins = list(pool.map(study_coin, COINS * len(MINUTES), np.repeat(MINUTES, len(COINS)).tolist()))

    print(f"{studies[0][1]:,} days, {len(PAIRS):,} pairs of averages, {len(MARKETS)} markets\n")

    print("The popular pairs, all years and all markets together")
    days = sum(count - SETTLE for _, count, _, _ in studies)
    for i, (fast, slow) in enumerate(POPULAR):
        done = np.concatenate([popular[i][0] for _, _, popular, _ in studies])
        won, lost = done[done > 0], done[done <= 0]
        print(
            f"  {fast:>2} and {slow:<3}  {len(done):>5,} trades  {len(won) / len(done):.1%} won"
            f"  average win {won.mean():.2%}, loss {-lost.mean():.2%}, trade {done.mean():+.3%}"
            f"  {1000 * len(done) / days:.1f} crosses per 1,000 days, {1000 * cross_rate(fast, slow):.1f} by the formula"
        )

    print(f"\nThe best pair before {DIVIDE}, and what it did from {DIVIDE}")
    picks, usual = [], POPULAR.index((9, 21))
    for market, _, popular, years in studies:
        before, after = years[DIVIDE]
        best = int(before.argmax())
        place = int((after > after[best]).sum()) + 1
        picks.append((before[best], after[best], after.mean()))
        print(
            f"  {market}  {'/'.join(map(str, PAIRS[best])):<7}  10,000 -> {10_000 * before[best]:>6,.0f}, then"
            f" 10,000 -> {10_000 * after[best]:>6,.0f}  place {place:,}   (9/21 in all years: {10_000 * popular[usual][1]:,.0f})"
        )
    print("  average  {:,.0f}, then {:,.0f}; a pair picked blind, then {:,.0f}".format(*(10_000 * np.mean(picks, axis=0))))

    print("\nThe same with other dividing years: average result of the picks after it, and of a blind pick")
    for year in studies[0][3]:
        rows = [(after[before.argmax()], after.mean()) for _, _, _, years in studies for before, after in [years[year]]]
        pick, blind = np.mean(rows, axis=0) - 1
        print(f"  {year}  {pick:+.1%}  blind {blind:+.1%}  {sum(row[0] > 1 for row in rows)} of {len(rows)} made money")

    print(f"\nThe test run in other ways, divided at {DIVIDE}: how many of the picks made money afterwards")
    for way, balances in other_ways.items():
        print(f"  {way}: {sum(balance > 1 for balance in balances)} of {len(balances)}")

    with open("results.csv", "w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["market", "fast", "slow", f"10000_becomes_1999_to_{DIVIDE - 1}", f"10000_becomes_{DIVIDE}_to_2026"])
        for market, _, _, years in studies:
            for (fast, slow), before, after in zip(PAIRS, *years[DIVIDE]):
                writer.writerow([market, fast, slow, round(10_000 * before), round(10_000 * after)])

    for minutes in MINUTES:
        found = [coin for coin in coins if coin[1] == minutes]
        candles = sum(coin[2] for coin in found)
        print(f"\nEther and Bitcoin on a {minutes}-minute chart, {candles:,} candles together")
        for i, (fast, slow) in enumerate(POPULAR):
            done = np.concatenate([coin[3][i] for coin in found])
            won, lost = done[done > 0], done[done <= 0]
            print(
                f"  {fast:>2} and {slow:<3}  {len(done):>6,} trades  {len(won) / len(done):.1%} won"
                f"  average win {won.mean():.2%}, loss {-lost.mean():.2%}, trade {done.mean():+.4%} (give or take {1.96 * done.std() / len(done) ** 0.5:.4%})"
                f"  {1000 * len(done) / candles:.1f} crosses per 1,000 candles"
            )
        for name, _, _, _, (before, trades_before), (after, trades_after) in found:
            best = int(before.argmax())
            print(
                f"  {name}: the best pair of the first year was {'/'.join(map(str, PAIRS[best]))}: 10,000 -> {10_000 * before[best]:,.0f}, then {10_000 * after[best]:,.0f};"
                f" a pair picked blind, then {10_000 * after.mean():,.0f}"
            )
            for fee in (0, FEE):
                first, second = before * (1 - fee) ** (2 * trades_before) > 1, after * (1 - fee) ** (2 * trades_after) > 1
                print(f"    {f'after {fee:.1%} on every order' if fee else 'before fees'}: {first.sum():,} pairs made money in the first year, {second.sum():,} in the second, {(first & second).sum():,} in both")

    with open("results-coins.csv", "w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["market", "chart_minutes", "fast", "slow", "10000_becomes_first_year", "10000_becomes_second_year", "trades_first_year", "trades_second_year"])
        for name, minutes, _, _, before, after in coins:
            for i, (fast, slow) in enumerate(PAIRS):
                writer.writerow([name, minutes, fast, slow, round(10_000 * before[0][i]), round(10_000 * after[0][i]), int(before[1][i]), int(after[1][i])])
