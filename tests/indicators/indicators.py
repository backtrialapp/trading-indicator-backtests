"""Which trading indicator is right most often? Ten of them on two years of Bitcoin and Ether candles, five on 27 years of
exchange rates.

Needs numpy, and three free files in the same folder:
  bitcoin-5-minute.csv   from https://backtrial.com/tests/prices/bitcoin-5-minute.csv
  ether-5-minute.csv     from https://backtrial.com/tests/prices/ether-5-minute.csv
  eurofxref-hist.csv     from https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip

    python3 indicators.py

Each indicator has its usual settings and gives its usual buy and sell signals when a candle closes:
  RSI             14: comes back up through 30, or back down through 70
  Stochastic      14, 3, 3: %K crosses above %D under 20, or below it over 80
  Bollinger       20, 2: the price closes back inside the lower band, or the upper one
  MACD            12, 26, 9: the MACD line crosses its signal line
  EMA             the 9 crosses the 21
  Golden cross    the plain averages of 50 and 200 candles cross
  Supertrend      10, 3: flips
  Parabolic SAR   0.02, 0.02, 0.2: flips. Worked out like TradingView's ta.sar, which looks for a flip before it keeps
                  the line outside the last two candles. TA-Lib does it the other way round (see SAR_LIMIT_FIRST).
  ADX             14: +DI crosses -DI while ADX is over 25
  Ichimoku        9 and 26: the conversion line crosses the base line

Right means: from the next candle's opening price to the opening price 10 candles after that one (and 1, 5, 20 and 50),
the price moved the way the signal said. No move at all counts as half. A coin toss is right half the time.
The margin treats all signals of one week, in both coins, as one, because they hang together. For the currencies, which
have one rate a day and no highs and lows, it is four weeks.
The comparison is the very same signal, given again 1, 2, 3 and 4 weeks later at the same time of day.
When traded: buy at a buy signal, turn round and sell short at the next sell signal, always at the next candle's
opening price and with the whole account. No fees except where it says so.
Two together: a signal of the first indicator only counts when the latest signal of the second one points the same way.
The pairs are ranked by the first year alone. A signal belongs to that year when its 10 candles are over by the end of it.
Takes about ten seconds and writes results.csv and pairs.csv.
"""
import csv
from concurrent.futures import ProcessPoolExecutor
from itertools import permutations

import numpy as np

COINS = {"BTC": "bitcoin", "ETH": "ether"}
CURRENCIES = ["EUR/USD", "GBP/USD", "USD/JPY", "USD/CHF", "AUD/USD", "USD/CAD", "NZD/USD"]
MINUTES = [5, 15, 60, 240]
AHEAD = [1, 5, 10, 20, 50]  # candles
USUAL = 10
FEE = 0.001  # on every order, where fees are counted: a trade is one order in and one out
SETTLE = 200  # no signals before this candle
WEEK = 7 * 24 * 12  # candles of 5 minutes
YEAR = 365 * 24 * 12
BLOCKS = 400  # room for all the weeks, or the four weeks of the currencies
FEWEST = 100  # signals that a pair of indicators needs in the first year to be compared
SAR_LIMIT_FIRST = False  # True for the other order; it changes the share that was right by 0.2 to 1 point on each chart


def read(name):
    with open(f"{COINS[name]}-5-minute.csv", newline="") as file:
        return np.array([[float(row[key]) for key in ("open", "high", "low", "close")] for row in csv.DictReader(file)])


def longer(candles, count):
    group = candles.reshape(-1, count, 4)
    return np.stack([group[:, 0, 0], group[:, :, 1].max(axis=1), group[:, :, 2].min(axis=1), group[:, -1, 3]], axis=1)


def smooth(values, length, wilder=False):
    """A running average. The usual one starts at the first value; Wilder's is a plain average until there are enough."""
    now, found = values[0], np.empty(len(values))
    for i, value in enumerate(values.tolist()):
        now += (value - now) * (1 / min(i + 1, length) if wilder else 2 / (length + 1))
        found[i] = now
    return found


def windows(values, length):
    """The last `length` values at every candle. The first candles repeat the first value."""
    return np.lib.stride_tricks.sliding_window_view(np.append(np.full(length - 1, values[0]), values), length)


def crossings(above):
    """1 where a line starts to be above the other one, -1 where it stops."""
    now = np.where(above, 1, -1)
    return np.append(0, np.where(now[1:] != now[:-1], now[1:], 0))


def rsi(candles):
    move = np.diff(candles[:, 3], prepend=candles[0, 3])
    up, down = smooth(np.maximum(move, 0)[1:], 14, True), smooth(np.maximum(-move, 0)[1:], 14, True)
    line = np.append(50, 100 * up / np.maximum(up + down, 1e-300))
    before = np.append(50, line[:-1])
    return np.where((line > 30) & (before <= 30), 1, np.where((line < 70) & (before >= 70), -1, 0))


def stochastic(candles):
    _, high, low, close = candles.T
    top, bottom = windows(high, 14).max(axis=1), windows(low, 14).min(axis=1)
    raw = np.where(top > bottom, 100 * (close - bottom) / np.where(top > bottom, top - bottom, 1), 50)
    k = windows(raw, 3).sum(axis=1) / 3
    d = windows(k, 3).sum(axis=1) / 3
    ahead, behind = k > d, k < d
    was_ahead, was_behind = np.append(False, ahead[:-1]), np.append(False, behind[:-1])
    return np.where(ahead & ~was_ahead & (k < 20), 1, np.where(behind & ~was_behind & (k > 80), -1, 0))


def bollinger(candles):
    close = candles[:, 3]
    last = windows(close, 20)
    middle, reach = last.mean(axis=1), 2 * last.std(axis=1)
    under, over = close <= middle - reach, close >= middle + reach
    return np.where(~under & np.append(False, under[:-1]), 1, np.where(~over & np.append(False, over[:-1]), -1, 0))


def macd(candles):
    line = smooth(candles[:, 3], 12) - smooth(candles[:, 3], 26)
    return crossings(line > smooth(line, 9))


def ema(candles):
    return crossings(smooth(candles[:, 3], 9) > smooth(candles[:, 3], 21))


def golden_cross(candles):
    return crossings(windows(candles[:, 3], 50).mean(axis=1) > windows(candles[:, 3], 200).mean(axis=1))


def true_range(candles):
    _, high, low, close = candles.T
    before = np.append(close[0], close[:-1])
    ranges = np.maximum(high, before) - np.minimum(low, before)
    ranges[0] = high[0] - low[0]
    return ranges


def supertrend(candles, length=10, factor=3):
    _, high, low, close = candles.T
    middle, reach = (high + low) / 2, factor * smooth(true_range(candles), length, True)
    upper, lower, up, before, found = np.inf, -np.inf, False, close[0], []
    for top, bottom, last in zip((middle + reach).tolist(), (middle - reach).tolist(), close.tolist()):
        # each band only moves towards the price, until the price closes beyond it
        upper = top if top < upper or before > upper else upper
        lower = bottom if bottom > lower or before < lower else lower
        up = last >= lower if up else last > upper
        if len(found) < length - 1:
            upper, lower, up = np.inf, -np.inf, False
        found.append(up)
        before = last
    return crossings(np.array(found))


def parabolic_sar(candles, step=0.02, most=0.2):
    _, high, low, close = (line.tolist() for line in candles.T)
    rising, found = close[1] > close[0], [False]
    furthest, stop, pace = (high[1], low[0], step) if rising else (low[1], high[0], step)
    for i in range(1, len(close)):
        stop += pace * (furthest - stop)
        if SAR_LIMIT_FIRST:
            stop = min(stop, *low[max(i - 2, 0) : i]) if rising else max(stop, *high[max(i - 2, 0) : i])
        turned = i == 1
        if rising and stop > low[i]:
            rising, turned, stop, furthest, pace = False, True, max(high[i], furthest), low[i], step
        elif not rising and stop < high[i]:
            rising, turned, stop, furthest, pace = True, True, min(low[i], furthest), high[i], step
        if not turned and (high[i] > furthest if rising else low[i] < furthest):
            furthest, pace = high[i] if rising else low[i], min(pace + step, most)
        # never beyond the two candles before this one
        stop = min(stop, *low[max(i - 2, 0) : i]) if rising else max(stop, *high[max(i - 2, 0) : i])
        found.append(rising)
    return crossings(np.array(found))


def adx(candles, length=14, strong=25):
    _, high, low, _ = candles.T
    up, down = np.diff(high), -np.diff(low)
    plus, minus = np.where((up > down) & (up > 0), up, 0.0), np.where((down > up) & (down > 0), down, 0.0)
    ranges, plus, minus = (smooth(line, length, True) for line in (true_range(candles)[1:], plus, minus))
    plus, minus = plus / np.maximum(ranges, 1e-300), minus / np.maximum(ranges, 1e-300)
    strength = smooth(100 * abs(plus - minus) / np.maximum(plus + minus, 1e-300), length, True)
    return np.append(0, np.where(strength > strong, crossings(plus > minus), 0))


def ichimoku(candles):
    _, high, low, _ = candles.T
    conversion, base = ((windows(high, length).max(axis=1) + windows(low, length).min(axis=1)) / 2 for length in (9, 26))
    side, found = 0, []
    for one in np.sign(conversion - base).tolist():
        found.append(one if one and one != side else 0)
        side = one or side
    return np.array(found, int)


INDICATORS = {
    "RSI": rsi, "Stochastic": stochastic, "Bollinger Bands": bollinger, "MACD": macd, "EMA 9 and 21": ema,
    "Golden cross": golden_cross, "Supertrend": supertrend, "Parabolic SAR": parabolic_sar, "ADX": adx, "Ichimoku": ichimoku,
}
ONE_PRICE = ["RSI", "Bollinger Bands", "MACD", "EMA 9 and 21", "Golden cross"]  # these need nothing but closing prices
PAIRS = list(permutations(INDICATORS, 2))


def blocks(which, *numbers):
    """The number of signals in each week, and the sum of each of the other numbers."""
    rows = np.zeros((BLOCKS, len(numbers) + 1))
    np.add.at(rows, which, np.stack([np.ones(len(which)), *numbers], axis=1))
    return rows


def moves(opened, at, way, ahead, wait=1):
    """Which signals have enough candles left, how far the price then went their way, and whether it did."""
    fits = at + wait + ahead < len(opened)
    entry = at[fits] + wait
    move = way[fits] * (opened[entry + ahead] / opened[entry] - 1)
    return fits, move, (1 + np.sign(move)) / 2


def judge(opened, at, way, week, block):
    """For each distance: signals, right ones and the sum of the moves by week, then the same for the comparison."""
    found = {}
    for ahead in AHEAD:
        parts = []
        for wait in (1, *(1 + later * week for later in (1, 2, 3, 4))):
            fits, move, right = moves(opened, at, way, ahead, wait)
            parts.append(blocks(at[fits] // block, right, move))
        found[ahead] = np.hstack([parts[0], sum(parts[1:])])
    return found


def trade(candles, at, way):
    """From every signal to the first one the other way. Results of the finished trades, and what 1 becomes in all."""
    opened, last = candles[:, 0], candles[-1, 3]
    turns = np.append(True, way[1:] != way[:-1])
    entry, side = opened[at[turns] + 1], way[turns]
    results = side * (np.append(entry[1:], last) / entry - 1)
    return results[:-1], np.prod(1 + results) * (1 - FEE) ** (2 * len(results))


def study(candles, week, block, year=None, names=tuple(INDICATORS)):
    """Everything about one market on one chart."""
    opened, signals = candles[:, 0], {}
    for name in names:
        ways = INDICATORS[name](candles)
        ways[:SETTLE] = ways[-1] = 0
        at = np.flatnonzero(ways)
        signals[name] = at, ways[at]
    alone = {name: judge(opened, *one, week, block) for name, one in signals.items()}
    traded = {name: trade(candles, *one) for name, one in signals.items()}
    late = {name: moves(opened, *one, USUAL, 2)[2] for name, one in signals.items()}
    if not year:
        return alone, traded, late, None, None, None
    halves, pairs = {}, {}
    for name, (at, way) in signals.items():
        fits, _, right = moves(opened, at, way, USUAL)
        halves[name] = [right[at[fits] < year], right[at[fits] >= year]]
    # the side of each indicator: its latest signal
    sides = {name: np.append(0, way)[np.searchsorted(at, np.arange(len(candles)), "right")] for name, (at, way) in signals.items()}
    for first, second in PAIRS:
        at, way = signals[first]
        agree = sides[second][at] == way
        pairs[first, second] = [judge(opened, at[chosen], way[chosen], week, block)[USUAL] for chosen in (agree & (at + 1 + USUAL <= year), agree & (at >= year))]
    same = {(a, b): np.array([(sides[a][SETTLE:] * sides[b][SETTLE:] > 0).sum(), len(candles) - SETTLE]) for a, b in PAIRS}
    return alone, traded, late, halves, pairs, same


def coin(job):
    name, minutes = job
    count = minutes // 5
    return study(longer(read(name), count), WEEK // count, WEEK // count, YEAR // count)


def currency(name):
    """One rate a day. The bank quotes one euro in every currency, so a pair is one rate over the other."""
    with open("eurofxref-hist.csv", newline="") as file:
        days = [{**day, "EUR": 1} for day in csv.DictReader(file) if "1999-01-01" <= day["Date"] <= "2026-10-31"][::-1]
    bought, paid_with = name.split("/")
    rates = np.array([float(day[paid_with]) / float(day[bought]) for day in days])
    return study(np.stack([rates] * 4, axis=1), 5, 20, names=ONE_PRICE)


def chance(seed, candles=210_240, steps=60):
    """Candles that move by chance and nothing else, each made of 60 small steps."""
    path = np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.0005, candles * steps))).reshape(candles, steps)
    opened = np.append(1.0, path[:-1, -1])
    return study(np.stack([opened, np.maximum(opened, path.max(axis=1)), np.minimum(opened, path.min(axis=1)), path[:, -1]], axis=1), WEEK, WEEK)


def share(weeks):
    """Signals, the share that was right with its margin, the average move with its margin, and the share in the comparison."""
    signals, right, moves, again, lucky, _ = weeks.sum(axis=0)
    margins = [1.96 * (((weeks[:, k] - total / signals * weeks[:, 0]) / signals) ** 2).sum() ** 0.5 for k, total in ((1, right), (2, moves))]
    return int(signals), right / signals, margins[0], moves / signals, margins[1], lucky / again


if __name__ == "__main__":
    jobs = [(name, minutes) for minutes in MINUTES for name in COINS]
    with ProcessPoolExecutor(4) as pool:
        lucky, coins, currencies = pool.map(chance, range(6)), pool.map(coin, jobs), pool.map(currency, CURRENCIES)
        lucky, coins, currencies = list(lucky), list(coins), list(currencies)
    charts = {f"{minutes} minutes": [one for one, job in zip(coins, jobs) if job[1] == minutes] for minutes in MINUTES}
    charts |= {"Seven currency pairs": currencies, "Pure chance": lucky}
    rows, pair_rows = [], []
    for chart, found in charts.items():
        print(f"\n{chart}: how often the price went the way the signal said, {USUAL} candles later")
        names, first_row = list(found[0][0]), len(rows)
        for name in names:
            alone = {ahead: share(sum(one[0][name][ahead] for one in found)) for ahead in AHEAD}
            signals, right, margin, move, spread, again = alone[USUAL]
            late = np.concatenate([one[2][name] for one in found]).mean()
            parts = [half.mean() for one in found for half in one[3][name]] if found[0][3] else []
            print(
                f"  {name:<16}{signals:>7,} signals  {right:.1%} right (give or take {100 * margin:.1f})  average move {move:+.3%} (give or take {spread:.3%})  weeks later {again:.1%}  acting a candle late {late:.1%}"
                f"   candles later {', '.join(f'{ahead}: {alone[ahead][1]:.1%}' for ahead in AHEAD if ahead != USUAL)}" + (f"   BTC {parts[0]:.1%} then {parts[1]:.1%}, ETH {parts[2]:.1%} then {parts[3]:.1%}" if parts else "")
            )
            results = np.concatenate([one[1][name][0] for one in found])
            won, lost = results[results > 0], results[results <= 0]
            kept = [round(10_000 * one[1][name][1]) for one in found] if parts else ["", ""]
            rows.append([
                chart, name, signals, *(f"{alone[ahead][k]:.4f}" for ahead in AHEAD for k in (1, 2)), f"{move:.6f}", f"{spread:.6f}", f"{again:.4f}", f"{late:.4f}", *([f"{part:.4f}" for part in parts] or [""] * 4),
                len(results), f"{len(won) / len(results):.4f}", f"{((1 + results) * (1 - FEE) ** 2 > 1).mean():.4f}", f"{won.mean():.6f}", f"{-lost.mean():.6f}", f"{results.mean():.6f}", *kept,
            ])
        print(f"{chart}: traded from every signal to the next one the other way")
        for row in rows[first_row:]:
            trades, won, after, win, loss, mean, *kept = [row[21], *map(float, row[22:27]), *row[27:]]
            print(f"  {row[1]:<16}{trades:>7,} trades  {won:.1%} won ({after:.1%} after fees)  average win {win:.2%}, loss {loss:.2%}, trade {mean:+.3%}" + (f"  10,000 after fees: BTC {kept[0]:,}, ETH {kept[1]:,}" if kept[0] != "" else ""))
        if not found[0][3]:
            continue
        pairs = {pair: [sum(one[4][pair][year] for one in found) for year in (0, 1)] for pair in PAIRS}
        pairs = {pair: [*map(share, years), share(sum(years))] for pair, years in pairs.items() if years[0][:, 0].sum() >= FEWEST}
        ranked = sorted(pairs, key=lambda pair: -pairs[pair][0][1])
        pair_rows += [[chart, *pair, before[0], f"{before[1]:.4f}", after[0], f"{after[1]:.4f}", f"{after[2]:.4f}", f"{both[1]:.4f}", f"{both[2]:.4f}", f"{both[3]:.6f}", f"{both[4]:.6f}"] for pair in ranked for before, after, both in [pairs[pair]]]
        print(f"{chart}: signals that a second indicator agreed with, {len(pairs)} pairs with {FEWEST} signals or more in the first year")
        for pair in [*ranked[:3], *(pair for pair in (("RSI", "MACD"), ("MACD", "RSI")) if pair in pairs)]:
            before, after, both = pairs[pair]
            print(f"  {pair[0]} when {pair[1]} agrees: first year {before[1]:.1%} of {before[0]:,} right, second year {after[1]:.1%} of {after[0]:,} (give or take {100 * after[2]:.1f}); both {both[1]:.1%} (give or take {100 * both[2]:.1f}), average move {both[3]:+.3%} (give or take {both[4]:.3%})")
        ten, every = ([np.mean([pairs[pair][year][1] for pair in some]) for year in (0, 1)] for some in (ranked[:10], ranked))
        print(f"  the ten best of the first year: {ten[0]:.1%}, then {ten[1]:.1%}; all pairs {every[0]:.1%}, then {every[1]:.1%}")
        together = {pair: sum(one[5][pair] for one in found) for pair in (("Supertrend", "EMA 9 and 21"), ("Ichimoku", "EMA 9 and 21"), ("Supertrend", "Ichimoku"), ("Supertrend", "Parabolic SAR"), ("MACD", "Supertrend"), ("RSI", "MACD"), ("RSI", "Bollinger Bands"), ("RSI", "Stochastic"))}
        print("  on the same side: " + ", ".join(f"{a} and {b} {same / every:.0%}" for (a, b), (same, every) in together.items()))

    for name, head, body in (
        ("results.csv", ["chart", "indicator", "signals", *(f"{what}_{ahead}_candles_later" for ahead in AHEAD for what in ("right", "margin")), "average_move_10_candles_later", "margin_of_the_move", "right_weeks_later_without_signal", "right_when_acting_a_candle_late",
                         "bitcoin_right_first_year", "bitcoin_right_second_year", "ether_right_first_year", "ether_right_second_year", "trades", "share_won", "share_won_after_fees", "average_win", "average_loss", "average_trade", "bitcoin_10000_becomes_after_fees", "ether_10000_becomes_after_fees"], rows),
        ("pairs.csv", ["chart", "signal_of", "when_this_agrees", "signals_first_year", "right_first_year", "signals_second_year", "right_second_year", "margin_second_year", "right_both_years", "margin_both_years", "average_move_both_years", "margin_of_the_move"], pair_rows),
    ):
        with open(name, "w", newline="") as file:
            writer = csv.writer(file, lineterminator="\n")
            writer.writerow(head)
            writer.writerows(body)
