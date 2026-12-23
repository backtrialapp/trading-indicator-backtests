"""Hourly prices made by pure chance, for test 3. Plain Python, no libraries: python3 random_prices.py

The average next price is always the price now, so before fees no rule can win or lose on average.
"""
import csv
import math
import random
from datetime import datetime, timedelta

STEP = 0.004  # how far one candle usually moves


def make(number, candles=2000):
    """The same number always gives the same prices."""
    chance, price, start, rows = random.Random(number), 64_000.0, datetime(2026, 1, 1), []
    for i in range(candles):
        open_ = price * (1 + chance.gauss(0, 0.00035))
        close = open_ * math.exp(chance.gauss(-STEP * STEP / 2, STEP))
        high = max(open_, close) * (1 + abs(chance.gauss(0, STEP / 2)))
        low = min(open_, close) * (1 - abs(chance.gauss(0, STEP / 2)))
        volume = abs(chance.gauss(420, 160)) + 20
        time = (start + timedelta(hours=i)).strftime("%Y-%m-%d %H:%M")
        rows.append([time, *(f"{x:.2f}" for x in (open_, high, low, close)), f"{volume:.3f}"])
        price = close
    return rows


if __name__ == "__main__":
    # The file we used is the first one that ends within 5% of where it began.
    number = next(n for n in range(1, 1000) if abs(float(make(n)[-1][4]) / 64_000 - 1) < 0.05)
    with open("random-prices.csv", "w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["time", "open", "high", "low", "close", "volume"])
        writer.writerows(make(number))
    print("made random-prices.csv from number", number)
