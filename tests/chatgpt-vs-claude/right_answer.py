"""The right answer for tests 1 and 2. Plain Python, no libraries: python3 right_answer.py

Test 1 fixes every choice. Test 2 leaves four of them open, so the end of this file shows what each one is worth.
right_answer.mjs works out the same result in a different way.
"""
import csv


def average(closes, length):
    """Exponential moving average that starts at the first close."""
    weight, values = 2 / (length + 1), [closes[0]]
    for close in closes[1:]:
        values.append(values[-1] + weight * (close - values[-1]))
    return values


def backtest(rows, fee=0.001, wait=0, fill="next open", sell_last=True):
    """Buy when the 9 average crosses above the 21 average, sell when it crosses back. The whole balance every time.

    fee        share taken from every buy and every sell
    wait       candles to let pass before acting on a cross
    fill       "next open" (the price after the signal) or "same close" (the price that gave the signal)
    sell_last  sell a trade that is still open after the last candle, and count it
    """
    opens = [float(row["open"]) for row in rows]
    closes = [float(row["close"]) for row in rows]
    gap = [fast - slow for fast, slow in zip(average(closes, 9), average(closes, 21))]
    cash, coins, paid = 10_000.0, 0.0, 0.0
    results, peak, fall, order = [], cash, 0.0, None

    def trade(side, price):
        nonlocal cash, coins, paid
        if side == "buy":
            paid, coins, cash = cash, cash * (1 - fee) / price, 0.0
        else:
            cash, coins = coins * price * (1 - fee), 0.0
            results.append(cash - paid)

    for i, close in enumerate(closes):
        if order:
            trade(order, opens[i])
            order = None
        if i > 0 and i >= wait:
            if gap[i] > 0 >= gap[i - 1] and not coins:
                order = "buy"
            elif gap[i] < 0 <= gap[i - 1] and coins:
                order = "sell"
        if order and fill == "same close":
            trade(order, close)
            order = None
        value = cash + coins * close
        peak = max(peak, value)
        fall = max(fall, 1 - value / peak)
    if coins and sell_last:
        trade("sell", closes[-1])

    wins = sum(result > 0 for result in results)
    return {
        "trades": len(results),
        "win_rate_pct": round(100 * wins / len(results), 2),
        "final_balance": round(cash + coins * closes[-1], 2),
        "max_drawdown_pct": round(100 * fall, 2),
    }


if __name__ == "__main__":
    with open("prices.csv", newline="") as file:
        rows = list(csv.DictReader(file))
    print("Test 1, every rule fixed:   ", backtest(rows))
    print("No fee:                     ", backtest(rows, fee=0))
    print("Wait 21 candles:            ", backtest(rows, wait=21))
    print("Wait 21 candles, no fee:    ", backtest(rows, wait=21, fee=0))
    print("Fill at the signal's close: ", backtest(rows, fill="same close"))
    print("Leave the last trade open:  ", backtest(rows, sell_last=False))
