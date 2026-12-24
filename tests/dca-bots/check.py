"""The same test worked out a second time, on its own, so that a mistake in one program would show up as a difference.

    python3 check.py all      every number, about three minutes
    python3 check.py          the same with every tenth of the 600 settings

Needs numpy, the two price files, and the results of dca-bots.mjs in the same folder. Here all bots walk through the
prices side by side, one candle after the other, and each bot's coins and cash are counted in money instead of in shares.
Everything on real prices is compared: the bots, the deals, borrowed money, all settings, and doubling after a loss. The
made-up prices are checked by what must come out of them: without fees, a bot can neither win nor lose on average.
"""
import csv
import sys

import numpy as np

COINS = {"Bitcoin": ("bitcoin", 0.00025), "Ether": ("ether", 0.0005)}


def rule(step, wider, larger, count, second):
    """Percent below the first price, and money, for each order of a deal."""
    below, money = [0.0], [1.0]
    for k in range(count):
        below.append(sum(step * wider**j for j in range(k + 1)))
        money.append(second * larger**k)
    return below, money


# A bot is its order prices in percent below the first, the money of each order, and the target in percent
PRESETS = {
    "3Commas preset": (*rule(1, 4, 1.7, 3, 1), 1.0),
    "Block Research": ([0, 1.8, 3.9, 6.4, 9.4, 13.0, 17.3, 22.4], [50, 75, 112, 168, 252, 378, 567, 850], 1.5),
    "Plain doubling": (*rule(2, 1, 2, 5, 2), 2.0),
}
DAY, DAYS, BUDGET = 288, 730, 1000.0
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
        print("DIFFERENT", what, mine, theirs)


LOWEST = {"Bitcoin": 104_782, "Ether": 3_436}  # in the crash of 10 October 2025, see dca-bots.mjs


def prices(coin, moved=True, lowest=None):
    name, trail = COINS[coin]
    trail *= moved
    with open(f"{name}-5-minute.csv", newline="") as file:
        rows = np.array([[float(row[key]) for key in ("open", "high", "low", "close")] for row in csv.DictReader(file)])
        file.seek(0)
        times = [row["time"] for row in csv.DictReader(file)]
    crash = [i for i, time in enumerate(times) if "2025-10-10 21:00" <= time < "2025-10-10 22:15"]
    rows[crash] = np.maximum(rows[crash], lowest or LOWEST[coin])
    o, h, l, c = rows.T
    return np.stack([o, np.where(h > o, h * (1 + trail), h), np.where(l < o, l * (1 - trail), l), c])


def walk(candles, bots, starts, days, fee=0.001, times=None):
    """bots: one row like those above for each lane; starts: its first day. Returns, for each lane and each day of
    its life, the result as a share of the budget and the money in the coin; the hour of ruin; and the deals of each lane."""
    lanes, depth = len(bots), max(len(bot[0]) for bot in bots)
    levels, sizes = np.full((lanes, depth + 1), 1e9), np.zeros((lanes, depth + 1))  # an order at -1e9% is never reached
    for i, (below, money, _) in enumerate(bots):
        levels[i, : len(below)], sizes[i, : len(below)] = below, BUDGET * np.array(money) / sum(money)
    sizes *= (np.ones(lanes) if times is None else np.asarray(times))[:, None]
    target, starts, row = np.array([bot[2] for bot in bots]) / 100, np.asarray(starts), np.arange(lanes)
    cash, coins, spent = np.zeros(lanes), np.zeros(lanes), np.zeros(lanes)  # profits, coins of the open deal, its cost
    have, first, opened = np.zeros(lanes, int), np.zeros(lanes), np.zeros(lanes, int)
    ruin, alive = np.full(lanes, np.nan), np.ones(lanes, bool)
    value, inside = np.full((days, lanes), np.nan), np.full((days, lanes), np.nan)
    sofar, deals = np.zeros(lanes), []
    full = np.zeros(lanes, int)
    limit = 1 - fee
    for d in range(min(starts), min(DAYS, max(starts) + days)):
        on = (starts <= d) & (d < starts + days) & alive
        for t in range(d * DAY, d * DAY + DAY):
            o, h, l, _ = candles[:, t]
            new = on & (have == 0)
            if new.any():
                first[new], opened[new] = o, t
                coins[new] = sizes[new, 0] * limit / o
                spent[new], have[new] = sizes[new, 0], 1
            wait = first * (1 - levels[row, have] / 100)
            hit = on & (l <= wait)
            again = hit.copy()
            while again.any():
                coins[again] += sizes[row, have][again] * limit / wait[again]
                spent[again] += sizes[row, have][again]
                have[again] += 1
                wait = first * (1 - levels[row, have] / 100)
                again = again & (l <= wait)
            # Ruin: what the coins bring at this price no longer covers the money that was borrowed
            if times is not None:
                gone = on & (cash + coins * l * limit - spent + BUDGET <= 0)
                if gone.any():
                    ruin[gone], alive[gone], on = d - starts[gone] + (t % DAY) / DAY, False, on & ~gone
            done = on & ~hit & (coins * h * limit >= spent * (1 + target))
            if done.any():
                for i in np.flatnonzero(done):
                    deals.append((i, opened[i], t, have[i]))
                cash[done] += spent[done] * target[done]
                coins[done], have[done] = 0, 0
                spent[done] = 0
            sofar[on] += spent[on]
        now = np.flatnonzero(on)
        value[d - starts[now], now] = (cash + coins * candles[3, d * DAY + DAY - 1] * limit - spent)[now] / BUDGET
        inside[d - starts[now], now] = sofar[now] / DAY / BUDGET
        full[now] += have[now] == np.array([len(bot[0]) for bot in bots])[now]
        sofar[:] = 0
    return value, inside, ruin, deals, full, cash / BUDGET, have, (len(candles[0]) - opened) / DAY


def holding(candles, start, days, fee=0.001):
    return candles[3, (start + days) * DAY - 1] / candles[0, start * DAY] * (1 - fee) ** 2 - 1


if __name__ == "__main__":
    names, starts = list(PRESETS), np.arange(DAYS)
    lanes = [(name, start) for name in names for start in starts]
    published = {(row["coin"], row["bot"], row["days"], row["when"]): row for row in table("bots.csv")}
    weather = {(row["days"], row["bot"], row["coin_did"]): row for row in table("weather.csv")}
    every, pooled = {}, {}
    for coin in COINS:
        candles = prices(coin)
        for fee in (0.001, 0.0):
            value, inside, _, deals, full, aside, have, age = walk(candles, [PRESETS[name] for name, _ in lanes], [start for _, start in lanes], 730 if fee else 365, fee)
            used = np.nancumsum(inside, axis=0)
            for n, name in enumerate(names):
                mine = value[:, n * DAYS : n * DAYS + DAYS]
                part = used[:, n * DAYS : n * DAYS + DAYS]
                for days in (30, 90, 180, 365):
                    held = np.array([holding(candles, s, days, fee) for s in range(DAYS - days + 1)])
                    result, share = mine[days - 1, : len(held)], part[days - 1, : len(held)] / days
                    if fee and days in (90, 365):
                        pooled.setdefault((days, name), []).append((result, held))
                    for when, a, b in (("all", 0, 730 - days + 1), ("first year", 0, 365 - days + 1), ("second year", 365, 730 - days + 1), ("same bots", 0, 366)):
                        r, h, s = result[a:b], held[a:b], share[a:b]
                        row, what = published[coin, name, days, when], (coin, name, days, when)
                        if not fee:
                            same((*what, "free"), r.mean(), row["result_without_fees"])
                            same((*what, "free, in profit"), (r > 0).mean(), row["in_profit_without_fees"])
                            continue
                        for key, got in {"bots": len(r), "in_profit": (r > 0).mean(), "result": r.mean(), "holding": h.mean(), "holding_in_profit": (h > 0).mean(), "share_used": s.mean(), "worst": r.min()}.items():
                            same((*what, key), got, row[key])
            if fee:
                for row in table("deals.csv"):
                    if row["coin"] != coin:
                        continue
                    i = names.index(row["bot"]) * DAYS
                    own = [(b - a + 1, k) for lane, a, b, k in deals if lane == i]
                    count = len(PRESETS[row["bot"]][0])
                    line = value[:, i]
                    hours = sorted(length / 12 for length, _ in own)
                    for key, got in {"deals_closed": len(own), "one_order": sum(k == 1 for _, k in own), "all_orders": sum(k == count for _, k in own), "middle_hours": hours[len(hours) // 2], "longest_days": hours[-1] / 24, "days_all_orders_used": full[i], "put_aside": aside[i], "result": line[-1], "open_orders": have[i], "open_for_days": age[i]}.items():
                        same((coin, row["bot"], key), got, row[key])
        print(coin, "bots and deals compared", flush=True)

        # Small changes to the bots, and buying every week
        rows, year = table("variants.csv"), range(366)
        plain, noon, raw = [], {}, {}
        for row in rows:
            below, money, target = PRESETS[row["bot"]]
            what = row["change"]
            if "at noon" in what:
                noon[row["bot"]] = row
            elif "as the pools" in what:
                raw[row["bot"]] = row
            else:
                if "% of its" in what:
                    below = [one * int(what.split("%")[0].split()[-1]) / 100 for one in below]
                elif "1.04" in what:
                    below = rule(1, 1.04, 1.7, 3, 1)[0]
                else:
                    below, money = rule(1.8, 1.2, 1.5, 8 if "more" in what else 7, 1.5)
                plain.append((row, (below, money, target)))
        for lot, ends, stretch in (
            (plain, 366, candles),
            ([(row, PRESETS[name]) for name, row in noon.items()], 365, np.concatenate([candles[:, DAY // 2 :], candles[:, : DAY // 2]], axis=1)),
            ([(row, PRESETS[name]) for name, row in raw.items()], 366, prices(coin, False)),
        ):
            value = walk(stretch, [bot for _, bot in lot for _ in range(ends)], [start for _ in lot for start in range(ends)], 365)[0][-1].reshape(len(lot), ends)
            for (row, _), one in zip(lot, value):
                same((coin, row["bot"], row["change"], "in profit"), (one > 0).mean(), row[f"{coin.lower()}_in_profit"])
                same((coin, row["bot"], row["change"], "result"), one.mean(), row[f"{coin.lower()}_result"])
        rows = [row for row in table("crash-moved.csv") if row["coin"] == coin]
        for low in sorted({row["lowest"] for row in rows}):
            some = [row for row in rows if row["lowest"] == low]
            below, money, target = PRESETS["Block Research"]
            bots = [([one * int(row["change"].split("%")[0].split()[-1]) / 100 for one in below] if "%" in row["change"] else rule(1.8, 1.2, 1.5, 7, 1.5)[0], money if "%" in row["change"] else rule(1.8, 1.2, 1.5, 7, 1.5)[1], target) for row in some]
            value = walk(prices(coin, True, low), [bot for bot in bots for _ in year], [start for _ in bots for start in year], 365)[0][-1].reshape(len(some), 366)
            for row, one in zip(some, value):
                same((coin, low, row["change"], "in profit"), (one > 0).mean(), row["in_profit"])
                same((coin, low, row["change"], "result"), one.mean(), row["result"])
        bought = np.array([sum(1000 / 52 * 0.999 / candles[0, (start + 7 * week) * DAY] for week in range(52)) * candles[3, (start + 365) * DAY - 1] * 0.999 / 1000 - 1 for start in year])
        row = next(row for row in table("weekly.csv") if row["coin"] == coin)
        for key, got in {"in_profit": (bought > 0).mean(), "result": bought.mean(), "worst": bought.min()}.items():
            same((coin, "weekly", key), got, row[key])
        print(coin, "small changes and weekly buying compared", flush=True)

        rows = [row for row in table("borrowed.csv") if row["coin"] == coin]
        many = [(row, start) for row in rows for start in range(366)]
        ruin = walk(candles, [PRESETS[row["bot"]] for row, _ in many], [start for _, start in many], 365, times=[row["times"] for row, _ in many])[2].reshape(len(rows), 366)
        for row, one in zip(rows, ruin):
            same((coin, row["bot"], row["times"], "a year"), (~np.isnan(one)).mean(), row["gone_in_a_year"])
            same((coin, row["bot"], row["times"], "90 days"), (one < 90).mean(), row["gone_in_90_days"])
        print(coin, "borrowed money compared", flush=True)

        rows = table("settings.csv")
        bots = [(*rule(100 * row["step"], row["wider"], row["larger"], int(row["orders"]), 1), 100 * row["target"]) for row in rows]
        for year, begin in (("first", 0), ("second", 365)):
            days = list(range(begin, begin + 276, 5))
            some = range(len(bots)) if "all" in sys.argv else range(0, len(bots), 10)
            value = walk(candles, [bots[i] for i in some for _ in days], [start for _ in some for start in days], 90)[0][-1].reshape(len(some), len(days))
            for i, one in zip(some, value):
                same((coin, i, year), one.mean(), rows[i][f"{coin.lower()}_{year}_year"])
                same((coin, i, year, "in profit"), (one > 0).mean(), rows[i][f"{coin.lower()}_{year}_in_profit"])
        print(coin, "settings compared", flush=True)

        o, h, l, _ = candles.tolist()
        for row in table("doubling.csv"):
            if row["coin"] != coin:
                continue
            up, gap, fee = row["way"] == "up", row["gap"], row["fee"]
            ends = {"doubled": 0, "broke": 0}
            outcome = {}  # a trade begun on a candle always ends the same way
            for start in range(DAYS):
                money, bet, t = 100.0, 1.0, start * DAY
                while t < len(o):
                    if t not in outcome:
                        price, k = o[t], t
                        low, high = price * (1 - gap), price * (1 + gap)
                        while k < len(o) and l[k] > low and h[k] < high:
                            k += 1
                        outcome[t] = (k, None if k == len(o) else (l[k] > low) if up else (h[k] < high))
                    k, won = outcome[t]
                    if won is None:
                        break
                    sold = 1 + gap if won == up else 1 - gap  # the price at the end, as a share of the price at the start
                    money += (bet if won else -bet) - bet / gap * fee * (1 + sold)
                    bet = 1.0 if won else 2 * bet
                    t = k + 1
                    if money > 200 - 1e-7 or money < bet - 1e-7:
                        ends["doubled" if money > 200 - 1e-7 else "broke"] += 1
                        break
            same((coin, row["way"], gap, fee, "doubled"), ends["doubled"], row["doubled"])
            same((coin, row["way"], gap, fee, "broke"), ends["broke"], row["broke"])
        print(coin, "doubling compared", flush=True)

    for (days, name), parts in pooled.items():
        r, h = (np.concatenate(one) for one in zip(*parts))
        for coin_did, some in (("fell by more than 10%", h < -0.1), ("between", (h >= -0.1) & (h < 0.1)), ("rose by more than 10%", h >= 0.1)):
            row = weather[days, name, coin_did]
            for key, got in {"bots": some.sum(), "in_profit": (r[some] > 0).mean(), "result": r[some].mean(), "holding": h[some].mean()}.items():
                same((days, name, coin_did, key), got, row[key])
    for row in table("chance.csv"):
        if row["days"] == 30 and row["when"] == "all" and abs(row["result_without_fees"]) > 0.004:
            print("LOOK: without fees and with pure chance the result should be about zero:", row["coin"], row["bot"], row["result_without_fees"])
    print(f"{compared:,} numbers compared, {wrong} different")
