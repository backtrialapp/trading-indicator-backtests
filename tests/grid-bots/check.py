"""The grid bot test worked out a second time, on its own, so that a mistake in one program would show up as a difference.

    python3 check.py all      every number on real prices, about three minutes on four processor cores (CORES=1 before the command uses one)
    python3 check.py          the same with every eighth of the 72 settings

Needs numpy, the two price files, and the results of grid-bots.mjs in the same folder. The first program walks through the
prices with a whole bot. This one never does: it takes each grid alone, looks for the moments at which its two lines are
reached in turn, and only then adds up the coins and the money of all grids. Bots, settings, borrowed money, small changes and
the examples on real prices are compared. The made-up prices are checked by what must come out of them: without fees, buying
and selling can neither win nor lose on average.
"""
import csv
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

COINS = {"Bitcoin": ("bitcoin", 0.00025, 104_782), "Ether": ("ether", 0.0005, 3_436)}
CRASH = {"Bitcoin": {"deep crash": 102_000, "deeper crash": 103_000, "mild crash": 107_000}, "Ether": {"deep crash": 3_350, "deeper crash": 3_600, "mild crash": 3_600}}
DAY, DAYS, FEE = 288, 730, 0.001
TIMES = (2, 3, 5, 10)
PLAIN = dict(down=10, up=10, grids=20, week=False, moves=False, even=False, stops=False)
KINDS = {"Usual bot": PLAIN, "Wide bot": {**PLAIN, "down": 30, "up": 30}, "7-day bot": {**PLAIN, "week": True}, "Moving bot": {**PLAIN, "moves": True}}
wrong = compared = 0


def table(name):
    def value(text):
        try:
            return float(text)
        except ValueError:
            return text

    with open(name, newline="") as file:
        return [{key: value(text) for key, text in row.items()} for row in csv.DictReader(file)]


def same(what, mine, theirs, off=2e-6):
    global wrong, compared
    compared += 1
    if theirs == "" or abs(mine - theirs) > off:
        wrong += 1
        if wrong < 60:
            print("DIFFERENT", what, mine, theirs)


def prices(coin, trail=None, floor=None):
    name, usual, lowest = COINS[coin]
    trail, floor = usual if trail is None else trail, floor or lowest
    with open(f"{name}-5-minute.csv", newline="") as file:
        rows = list(csv.DictReader(file))
    four = np.array([[float(row[key]) for key in ("open", "high", "low", "close")] for row in rows])
    bad = np.array(["2025-10-10 21:00" <= row["time"] < "2025-10-10 22:15" for row in rows])
    four[bad] = np.maximum(four[bad], floor)
    o, h, l, c = four.T.copy()
    return o, np.where(h > o, h * (1 + trail), h), np.where(l < o, l * (1 - trail), l), c


def first(hit, t, end):
    """The first moment from t on, before end, at which hit(part of the prices) is true; end if there is none."""
    size = 48
    while t < end:
        part = hit(slice(t, min(end, t + size)))
        k = int(part.argmax())
        if part[k]:
            return t + k
        t, size = t + size, size * 4
    return end


def one_range(p, kind, begin, end, money, fee):
    """A grid from the opening price of `begin` until `end`. Returns its lines, the coins and cash it starts with, and its
    orders: buys and sells as (moment, change of coins, change of cash, grid profit)."""
    o, h, l, c = p
    now = o[begin]
    if kind["week"]:
        low, high = l[begin - 7 * DAY : begin].min(), h[begin - 7 * DAY : begin].max()
    else:
        low, high = now * (100 - kind["down"]) / 100, now * (100 + kind["up"]) / 100
    n = kind["grids"]
    line = np.linspace(low, high, n + 1) if kind["even"] else np.exp(np.linspace(np.log(low), np.log(high), n + 1))
    line[0], line[-1] = low, high
    above = line[:-1] > now * (1 - 1e-9)
    size = money / ((1 + fee) * np.where(above, now, line[:-1]).sum())
    coins = size * above.sum()
    cash = money - coins * now * (1 + fee)
    buys, sells = [], []
    for k in range(n):
        has, t, a, b = bool(above[k]), begin, line[k], line[k + 1]
        while True:
            t = first(lambda s: h[s] >= b, t, end) if has else first(lambda s: l[s] <= a, t, end)
            if t >= end:
                break
            if has:
                sells.append((t, -size, size * max(b, o[t]) * (1 - fee), size * (b - a) - fee * size * (a + b)))
            else:
                buys.append((t, size, -size * min(a, o[t]) * (1 + fee), 0.0))
            has, t = not has, t + 1
    return line[0], line[-1], coins, cash, buys, sells


def life(p, kind, begin, days, fee=FEE, ruin=False):
    """One bot for `days` days: arrays with one value for each candle."""
    o, h, l, c = p
    end = begin + days * DAY
    coins, cash, grid, low, high = (np.zeros(end - begin) for _ in range(5))
    coins_bought, cash_bought = np.zeros(end - begin), np.zeros(end - begin)
    sold, moved = np.zeros(end - begin), np.zeros(end - begin)
    t, money, moves, start = begin, 1.0, -1, None
    while t < end:
        moves += 1
        # A bot that moves or stops needs to know first when the closing price leaves its range
        stop = end
        if kind["moves"] or kind["stops"]:
            if kind["week"]:
                a, b = l[t - 7 * DAY : t].min(), h[t - 7 * DAY : t].max()
            else:
                a, b = o[t] * (100 - kind["down"]) / 100, o[t] * (100 + kind["up"]) / 100
            out = first(lambda s: (c[s] < a) | ((c[s] > b) if kind["moves"] else False), t, end)
            stop = min(end, out + 1)
        a, b, coins0, cash0, buys, sells = one_range(p, kind, t, stop, money, fee)
        start = start or (coins0, cash0)
        s, e = t - begin, stop - begin
        low[s:e], high[s:e], moved[s:] = a, b, moves
        change = np.zeros((2, 4, e - s))
        for which, orders in enumerate((buys, sells)):
            for when, d_coins, d_cash, profit in orders:
                change[which, :, when - t] += d_coins, d_cash, profit, which
        total = change.sum(axis=0).cumsum(axis=1)
        coins[s:e], cash[s:e] = coins0 + total[0], cash0 + total[1]
        grid[s:e], sold[s:e] = grid[s - 1] * (s > 0) + total[2], sold[s - 1] * (s > 0) + total[3]
        coins_bought[s:e], cash_bought[s:e] = coins[s:e] - change[1, 0], cash[s:e] - change[1, 1]  # before the sales of the candle
        if stop < end:
            money = cash[e - 1] + coins[e - 1] * o[stop] * (1 - fee)
            if kind["stops"]:
                cash[e:], grid[e:], sold[e:], low[e:], high[e:] = money, grid[e - 1], sold[e - 1], a, b
                cash_bought[e:] = money
                break
        t = stop
    price = c[begin:end]
    outside = (price < low) | (price > high)
    touched = (l[begin:end] < low) | (h[begin:end] > high)
    out = dict(value=cash + coins * price * (1 - fee) - 1, grid=grid, first=start[0] * price * (1 - fee) + start[1] - 1,
               hold=price / o[begin] * (1 - fee) ** 2 - 1, outside=outside, touched=touched, sales=sold, moves=moved)
    if ruin:
        worst = np.minimum.accumulate(np.minimum(cash_bought + coins_bought * l[begin:end] * (1 - fee), cash + coins * l[begin:end] * (1 - fee)) - 1)
        out["ruin"] = worst
    return out


def at(b, days):
    """The numbers of one bot after some days."""
    i = days * DAY - 1
    r, f, h, g = b["value"][i], b["first"][i], b["hold"][i], b["grid"][i]
    row = dict(in_profit=r > 0, grid_in_profit=g > 0, result=r, grid_profit=g, first_buy=f, trades_added=r - f, better_than_first_buy=r > f, holding=h,
               holding_in_profit=h > 0, better_than_holding=r > h, left_range=b["touched"][: i + 1].any(), outside_at_end=b["outside"][i] and True, time_outside=b["outside"][: i + 1].mean(), sales=b["sales"][i], moves=b["moves"][i])
    if "ruin" in b:
        for times in TIMES:
            row[f"gone_with_{times}x"] = b["ruin"][i] <= -1 / times
    return row


def compare(what, rows, theirs, keys=None, prefix=""):
    for key in keys or rows[0]:
        same((*what, key), float(np.mean([float(row[key]) for row in rows])), theirs[prefix + key])
    if "worst" in theirs:
        same((*what, "worst"), min(row["result"] for row in rows), theirs["worst"])


def check_bot(coin, name):
    """One kind of bot on one coin, against bots.csv. Returns its bots of 90 days."""
    p, kind, of_90 = prices(coin), KINDS[name], []
    bots = {(row["coin"], row["bot"], row["days"], row["when"]): row for row in table("bots.csv")}
    for fee in (FEE, 0.0):
        lives = {}
        for start in range(7, DAYS - 30 + 1):
            longest = min(365, DAYS - start)
            b = life(p, kind, start * DAY, longest, fee, ruin=fee > 0 and not kind["moves"])
            for days in (30, 90, 180, 365):
                if days <= longest:
                    lives[start, days] = at(b, days)
        for days in (30, 90, 180, 365):
            for when, a, z in (("all", 7, DAYS), ("first year", 7, 365), ("second year", 365, DAYS), ("same bots", 7, None)):
                some = [row for (start, d), row in lives.items() if d == days and (start + 365 <= DAYS if z is None else start >= a and start + days <= z)]
                row = bots.get((coin, name, days, when))
                if not some:
                    assert row is None
                elif fee:
                    same((coin, name, days, when, "bots"), len(some), row["bots"])
                    compare((coin, name, days, when), some, row)
                else:
                    same((coin, name, days, when, "free"), np.mean([one["result"] for one in some]), row["result_without_fees"])
                    same((coin, name, days, when, "free, in profit"), np.mean([one["in_profit"] for one in some]), row["in_profit_without_fees"])
        if fee:
            of_90 = [row for (_, days), row in lives.items() if days == 90]
    return compared, wrong, "weather", name, of_90


def check_change(coin, i):
    """One row of variants.csv on one coin: other settings and small changes, after a year."""
    row, p = table("variants.csv")[i], prices(coin)
    name, what = row["change"].split(": ")
    kind, q, ends, fee = dict(next((k for n, k in KINDS.items() if n.lower() == name), PLAIN)), p, 366, FEE
    if "several times" in what:
        return compared, wrong, "", None, None  # looks at the order of prices inside a candle; only the first program has it
    if what.startswith("range"):
        words = what.split()
        kind["down"] = kind["up"] = float(words[1].strip("%"))
        kind["grids"] = int(words[3]) if "grids" in what else 20
    elif "per order" in what:
        fee = float(what.split("%")[0]) / 100
    elif what.endswith("grids"):
        kind["grids"] = int(what.split()[0])
    elif "down and" in what:
        kind["down"], kind["up"] = float(what.split("%")[0]), float(what.split("and ")[1].split("%")[0])
    elif "evenly" in what:
        kind["even"] = True
    elif "noon" in what:
        q, ends = tuple(one[DAY // 2 :] for one in p), 365
    elif "pools" in what:
        q = prices(coin, trail=0)
    elif "stops" in what:
        kind["stops"] = True
    else:
        q = prices(coin, floor=CRASH[coin][what])
    some = [at(life(q, kind, start * DAY, 365, fee), 365) for start in range(7, ends)]
    same((coin, row["change"], "in profit"), np.mean([one["in_profit"] for one in some]), row[f"{coin.lower()}_in_profit"])
    same((coin, row["change"], "result"), np.mean([one["result"] for one in some]), row[f"{coin.lower()}_result"])
    return compared, wrong, "change", row["change"], {key: np.mean([float(one[key]) for one in some]) for key in ("result", "in_profit", "grid_profit", "trades_added", "better_than_holding", "holding")}


def check_setting(coin, i):
    row, p = table("settings.csv")[i], prices(coin)
    kind = {**PLAIN, "down": 100 * row["range"], "up": 100 * row["range"], "grids": int(row["grids"]), "even": row["lines"] == "same distance"}
    for year, begin in (("first", 0), ("second", 365)):
        some = [at(life(p, kind, start * DAY, 90), 90) for start in range(begin, begin + 276, 5)]
        compare((coin, i, year), some, row, ("result", "in_profit", "grid_profit", "trades_added"), f"{coin.lower()}_{year}_")
    return compared, wrong, "", None, None


def check_example(coin, day):
    start = {7: "2024-10-08", 365: "2025-10-01"}[day]
    b, rows = life(prices(coin), PLAIN, day * DAY, 365), [row for row in table("example.csv") if row["coin"] == coin and row["started"] == start]
    assert len(rows) == 365
    for d, row in enumerate(rows):
        i = d * DAY + DAY - 1
        for key, got in {"result": b["value"][i], "grid_profit": b["grid"][i], "first_buy": b["first"][i]}.items():
            same((coin, start, d, key), got, row[key])
    return compared, wrong, "", None, None


def work(job):
    global compared, wrong
    compared = wrong = 0
    return job[0](*job[1:])


if __name__ == "__main__":
    jobs = [(check_bot, coin, name) for name in reversed(KINDS) for coin in COINS]
    jobs += [(check_setting, coin, i) for i in range(len(table("settings.csv"))) if "all" in sys.argv or i % 8 == 0 for coin in COINS]
    jobs += [(check_change, coin, i) for i in range(len(table("variants.csv"))) for coin in COINS]
    jobs += [(check_example, coin, day) for coin in COINS for day in (7, 365)]
    by_weather, small, total, off = {name: [] for name in KINDS}, {}, 0, 0
    with ProcessPoolExecutor(int(os.environ.get("CORES", 4))) as pool:
        for many, bad, what, name, found in pool.map(work, jobs):
            total, off = total + many, off + bad
            if what == "weather":
                by_weather[name] += found
            elif what == "change":
                small.setdefault(name, []).append(found)
    for row in table("variants.csv"):
        for key in small.get(row["change"], [{}])[0]:
            same((row["change"], key), np.mean([one[key] for one in small[row["change"]]]), row[key])
    weather = {(row["bot"], row["coin_did"]): row for row in table("weather.csv")}
    for name, rows in by_weather.items():
        for coin_did, low, high in (("fell by more than 10%", -9, -0.1), ("between", -0.1, 0.1), ("rose by more than 10%", 0.1, 99)):
            some = [row for row in rows if low <= row["holding"] < high]
            same((name, coin_did, "bots"), len(some), weather[name, coin_did]["bots"])
            compare((name, coin_did), some, weather[name, coin_did], ("in_profit", "result", "holding", "first_buy", "grid_profit", "better_than_holding"))
    for row in table("chance.csv"):
        if row["when"] == "all" and row["days"] == 30 and max(abs(row["result_without_fees"]), abs(row["trades_added_without_fees"])) > 0.005:
            print("LOOK: without fees and with pure chance this should be about zero:", row["coin"], row["bot"], row["result_without_fees"], row["trades_added_without_fees"])
    print(f"{total + compared:,} numbers compared, {off + wrong} different")
