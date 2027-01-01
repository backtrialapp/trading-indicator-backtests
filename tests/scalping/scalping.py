"""Is crypto scalping profitable after fees? Run python3 scalping.py with NumPy.
Download bitcoin-5-minute.csv and ether-5-minute.csv from https://backtrial.com/tests/prices/
using those filenames, here or in ../prices. Run node check.mjs to verify results.csv.

All dollar figures are means per $1,000 position. Win columns are fractions with
positive net profit. Larger compares the absolute percentage move during the
trade to that of the five-minute signal, regardless of direction. A basis point (bp) is 0.01%. The prior move is always over
five minutes. Lag 1 means the last completed candle, 2 the one before it.
Weeks start at midnight UTC on 1 October 2024. The last one is short. Group
suffixes 1 and 2 split the period at 1 October 2025. Omit-N drops the week
with the largest average absolute return for that rule (weeks start at 0).
For matched starts, compare hourly-* groups at 5, 15 and 30 minutes with
the ordinary 60-minute groups. These all start on the hour, UTC.
"""
from pathlib import Path
import csv
import numpy as np

DAY = 288
ORDER = 1000
COINS = ['bitcoin', 'ether']
dates = np.arange('2024-10-01', '2026-10-01', np.timedelta64(5, 'm'), dtype='datetime64[m]')
assert len(dates) == 730 * DAY


def prices(coin):
    name = Path(coin + '-5-minute.csv')
    if not name.exists():
        name = Path('../prices') / name
    rows = np.loadtxt(name, delimiter=',', skiprows=1, usecols=(0, 1, 4),
                      dtype=[('time', 'datetime64[m]'), ('entry', float), ('exit', float)])
    assert np.array_equal(rows['time'], dates)
    amounts = np.array([rows['entry'], rows['exit']]) * 100
    assert np.all(amounts > 0) and np.all(np.abs(amounts - amounts.round()) < 1e-6)
    return amounts.round().astype(np.int64)


opens, closes = np.stack([prices(c) for c in COINS], axis=1)
header = ('minutes,prior_bp,lag_bars,fee_bp,group,n,weeks,perfect_gross,perfect_net,perfect_wins,'
          'follow_gross,follow_net,follow_wins,reverse_net,reverse_wins,random_net,random_wins,larger,'
          'perfect_net_margin,follow_net_margin,follow_vs_random_margin,perfect_wins_margin')


def summarize(key, group, weeks, measures):
    n = len(weeks)
    _, index, counts = np.unique(weeks, return_inverse=True, return_counts=True)
    w = len(counts)
    means = [x.mean() for x in measures]

    def margin(x):
        # Approximate 95% margin on a mean, with one error per week for both coins together.
        errors = np.bincount(index, weights=x - x.mean())
        return 1.96 * np.linalg.norm(errors) * np.sqrt(w / (w - 1)) / n

    _, perfect, won, _, follow, _, _, _, random, _, _ = measures
    bounds = [margin(x) for x in (perfect, follow, follow - random, won)]
    return [*key, group, n, w, *(f'{x:.10f}' for x in means + bounds)]


def experiment(minutes, prior=0, lag=1, fee=10):
    step = minutes // 5
    # Skip 200 five-minute bars. Remove the entire suspect UTC day and the
    # next two possible signal bars for both lags, even for unfiltered trades.
    eligible = np.arange(len(dates)) % step == 0
    eligible[:200 + lag] = False
    crash = np.searchsorted(dates, np.datetime64('2025-10-10'))
    eligible[crash:crash + DAY + 2] = False
    # Compare the 0.5% immediate and delayed cases on identical signal bars.
    if prior == 50:
        if lag == 1:  # Leave room for a second entry one candle later.
            eligible[crash - 1] = eligible[-1] = False
        else:  # The immediate entry must also come after the excluded stretch.
            eligible[crash + DAY + 2] = False
    prev = closes - opens
    big = np.abs(prev) * 10000 >= prior * opens
    coin, t = np.where(eligible & np.roll(big, lag, axis=1))
    up = prev[coin, t - lag] >= 0  # By convention follow buys when the previous close equals its open.
    a, b = opens[coin, t], closes[coin, t + step - 1]
    move = b - a
    gross = ORDER * np.abs(move) / a
    cost = ORDER * fee / 10000 * (1 + b / a)
    follows = np.where(up, move, -move)
    signed = ORDER * follows / a
    # Compare in integer cents times 10,000 so breakeven is never counted as a win.
    wins = 10000 * follows > fee * (a + b)
    opposite = -10000 * follows > fee * (a + b)
    either = wins | opposite
    # With a fair coin the signed move cancels exactly. The fee is the same either way.
    larger = np.abs(move) * opens[coin, t - lag] > np.abs(prev[coin, t - lag]) * a
    measures = [gross, gross - cost, either, signed, signed - cost, wins,
                -signed - cost, opposite, -cost, either * 0.5, larger]
    key = (minutes, prior, lag, fee)
    weeks = t // (7 * DAY)
    yield summarize(key, 'both', weeks, measures)
    year = 1 + (t >= DAY * 365)
    for k, name in enumerate(COINS):
        for y in [1, 2]:
            mask = (coin == k) & (year == y)
            yield summarize(key, f'{name}-{y}', weeks[mask], [x[mask] for x in measures])
    if minutes < 60 and prior == 0 and fee == 10:
        # Use only the starts shared by all four holding times.
        hour = t % 12 == 0
        yield summarize(key, 'hourly-both', weeks[hour], [x[hour] for x in measures])
        for k, name in enumerate(COINS):
            for y in [1, 2]:
                mask = hour & (coin == k) & (year == y)
                yield summarize(key, f'hourly-{name}-{y}', weeks[mask], [x[mask] for x in measures])
    if minutes == 5 and lag == 1 and prior in (0, 50) and fee == 10:
        totals, counts = np.bincount(weeks, weights=gross), np.bincount(weeks)
        peak = np.argmax(totals / counts.clip(min=1))
        keep = weeks != peak
        yield summarize(key, f'omit-{peak}', weeks[keep], [x[keep] for x in measures])


def cases():
    for minutes in [5, 15, 30, 60, 240, 1440]:
        yield from experiment(minutes)
    for cutoff in [40, 50, 60]:
        yield from experiment(5, cutoff)
    yield from experiment(5, 50, lag=2)
    for cutoff in [0, 50]:
        for fee in [5, 2]:
            yield from experiment(5, cutoff, fee=fee)


with open('results.csv', 'w', newline='') as f:
    writer = csv.writer(f, lineterminator='\n')
    writer.writerow(header.split(','))
    for row in cases():
        writer.writerow(row)
        if row[4] in ('both', 'hourly-both'):
            print(*row[:7], 'perfect, follow, reverse, random after fees:', *(row[i] for i in (8, 11, 13, 15)))
