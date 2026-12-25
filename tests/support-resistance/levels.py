"""Do support and resistance work? Real lines against lines nobody would draw, on two years of Bitcoin and Ether prices.

Needs numpy, and three free files in the same folder:
  bitcoin-5-minute.csv   from https://backtrial.com/tests/prices/bitcoin-5-minute.csv
  ether-5-minute.csv     from https://backtrial.com/tests/prices/ether-5-minute.csv
  fibonacci.py           from https://backtrial.com/tests/fibonacci/fibonacci.py

    python3 levels.py

The lines
  turning points   resistance is the high of a candle that the 10 candles before it and the 10 after it don't beat, support
                   a low likewise. The line is on the chart once those 10 later candles have closed.
  yesterday        the high and the low of the day before (UTC). The lines count for one day.
  last week        the same with the week before, for one week.
  round numbers    every day at midnight UTC, the next 1,000 dollars above and below the price of Bitcoin, or the next 100
                   dollars of Ether. The lines count for that day. Compared with prices that end in 100, 200 ... 900 (10,
                   20 ... 90 for Ether).
Lines nobody draws every real line gets ten others, drawn at the same moment and on the same side of the price. They are as
                   far away as other real lines of that chart were, measured in average true ranges.

Short or beyond    a random line lies short of the real one when the price gets to it first, and beyond it otherwise. We also
                   compare the real lines with each kind alone.

A step             the average true range of 14 candles, before the price came to the line: how far the price moves in a
                   usual candle of that chart. For the last three kinds of line it is taken from the 1-hour chart.
Bounced            after touching the line, the price went one step back before it went one step on. If one 5-minute candle
                   did both, the case is left out. On prices that move by pure chance, 48% bounce here.
Before the line    the same, but from a price that lies some steps before the line. That price is fixed when the line appears, with
                   the step of that moment, and lines that are closer than that are left out.
Test 1, 2, 3 ...   after a bounce the price comes back to the line: that is the next test, until the line breaks.
Broken line        the price went one step on, then came back to the line from the other side. Did it hold there?
Zone               how many other turning points of the last 200 candles lie within half a step of the line.
Breakout           the first candle that closes beyond the line. False: one of the next 5 (or 20) candles closes back.
                   Went on: from the next opening price, the price went one step on before it came one step back.
Trades             at the line, or one step before it: stop one step on, target two steps back. After a breakout: from the next opening
                   price, stop one step back, target two steps on. A candle with both counts as a loss. Chance wins 1 in 3.
Fees               0.1% on each of the two orders.

Highs and lows are moved by 0.025% (Bitcoin) and 0.05% (Ether), because our prices trail the market a little; the reason is
in https://backtrial.com/tests/fibonacci/trail.py. The margins treat all cases of one week, in both coins, as one, because
they hang together. Takes less than a minute and writes results.csv and trades.csv. variants.py repeats the main results with
other rules.
"""
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from fibonacci import CHARTS, COINS, FEE, WEEK, WEEKS, Market, average_range, longer, read, turning_points, write

SIDE = 10  # candles on each side of a turning point
OTHERS, STRIDE = 10, 97  # lines nobody draws for each real one; whose distance they borrow
HALF = 365 * 288  # 1 October 2025
TESTS = 5
BEFORE = [0.25, 0.5, 0.75, 1, 1.5, 2]  # steps before the line
ROUND = {"BTC": 1000, "ETH": 100}
SETTLE = 14  # candles the average true range needs


def lines(candles, side=SIDE):
    """Price, direction (1 = resistance) and the candle after which it is on the chart."""
    _, high, low, _ = candles.T
    found = [(i + side, 1, high[i], i) for i in turning_points(high, side)] + [(i + side, -1, low[i], i) for i in turning_points(-low, side)]
    known, way, price, at = map(np.array, zip(*sorted(found)))
    keep = known >= SETTLE
    return known[keep], way[keep], price[keep], at[keep]


def neighbours(known, price, way, step, all_lines):
    """How many turning points of the last 200 candles, already on the chart, lie within half a step of a price."""
    there, _, prices, at = all_lines
    count = np.zeros(len(price), int)
    for i in range(len(price)):
        a, b = np.searchsorted(there, known[i] - 200, "right"), np.searchsorted(there, known[i], "right")
        count[i] = (np.abs(prices[a:b] - price[i]) <= step[i] / 2).sum()
    return count


def nobody(known, way, price, close, step):
    """Ten other lines for each: the same moment and side, the distance of another line."""
    others = []
    far = way * (price - close[known]) / step[known]
    for one in (1, -1):
        mine = np.flatnonzero(way == one)
        for k in range(1, OTHERS + 1):
            borrowed = far[mine[(np.arange(len(mine)) + k * STRIDE) % len(mine)]]
            others.append((mine, close[known[mine]] + one * borrowed * step[known[mine]]))
    return np.concatenate([a for a, _ in others]), np.concatenate([b for _, b in others])


class Coin:
    def __init__(self, five, far=1):
        self.five, self.last, self.far = five, len(five) - 1, far
        self.markets = {way: Market(five, way > 0) for way in (1, -1)}

    def look(self, way, which, start, price):
        out = np.empty(len(start), int)
        for one in (1, -1):
            mine = way == one
            out[mine] = getattr(self.markets[one], which)(start[mine], price[mine])
        return out

    def race(self, way, price, step, at):
        """After the candle that touched: -1 left out, 0 broke, 1 bounced, and the candle where that was."""
        five, on, back = self.five, price + way * self.far * step, price - way * self.far * step
        through = way * (five[at, np.where(way > 0, 1, 2)] - on) >= 0
        returned = way * (back - five[at, 3]) >= 0
        bad, good = self.look(way, "forward", np.minimum(at + 1, self.last), on), self.look(way, "back", np.minimum(at + 1, self.last), back)
        late = at >= self.last
        bad, good = np.where(late, self.last + 1, bad), np.where(late, self.last + 1, good)
        result = np.where(through & returned, -1, np.where(through, 0, np.where(returned, 1, np.where(good == bad, -1, good < bad))))
        return result, np.where(through | returned, at, np.minimum(good, bad))

    def trade(self, way, price, step, at, stop=1, target=2):
        """An order at the line, against the move: result in shares of the price, nan if it never ended."""
        five, out, aim = self.five, price + way * stop * step, price - way * target * step
        lost_now = way * (five[at, np.where(way > 0, 1, 2)] - out) >= 0
        won_now = way * (aim - five[at, 3]) >= 0
        later = np.minimum(at + 1, self.last)
        lost, won = self.look(way, "forward", later, out), self.look(way, "back", later, aim)
        gain = np.where(lost_now | (~won_now & (lost <= won)), -stop * step / price, target * step / price)
        return np.where(lost_now | won_now | (np.minimum(lost, won) <= self.last), gain, np.nan)

    def follow(self, line, way, price, start, end, steps, count, tests=TESTS):
        """All tests of each line, and the first return after it broke. One row for each."""
        rows, alive, begin = [], np.arange(len(price)), start.copy()
        for number in range(1, tests + 1):
            w, p = way[alive], price[alive]
            touch = self.look(w, "forward", begin[alive], p)
            there = touch <= np.minimum(end[alive], self.last)
            alive, w, p, touch = alive[there], w[there], p[there], touch[there]
            step = steps[touch // count - 1]
            result, when = self.race(w, p, step, touch)
            rows.append((line[alive], np.full(len(alive), number), touch, result, self.trade(w, p, step, touch)))
            broke = (result == 0) & (when < self.last)
            if broke.any():
                a, ww, pp, again = alive[broke], -w[broke], p[broke], when[broke] + 1
                back = self.look(ww, "forward", again, pp)
                there = back <= np.minimum(end[a], self.last)
                a, ww, pp, back = a[there], ww[there], pp[there], back[there]
                step = steps[back // count - 1]
                rows.append((line[a], np.full(len(a), 0), back, self.race(ww, pp, step, back)[0], self.trade(ww, pp, step, back)))
            on = (result == 1) & (when < self.last)
            begin[alive[on]] = when[on] + 1
            alive = alive[on]
        return [np.concatenate(column) for column in zip(*rows)]

    def before(self, line, way, price, close, step, start, end, steps, count):
        """Did the price turn some steps before it got to the line? One row for each line and distance."""
        rows, away = [], way * (price - close) / step
        for early in BEFORE:
            i = np.flatnonzero(away > early)
            w, p = way[i], price[i] - way[i] * early * step[i]
            touch = self.look(w, "forward", start[i], p)
            there = touch <= np.minimum(end[i], self.last)
            i, w, p, touch = i[there], w[there], p[there], touch[there]
            now = steps[touch // count - 1]
            rows.append((line[i], np.full(len(i), early), touch, self.race(w, p, now, touch)[0], self.trade(w, p, now, touch)))
        return [np.concatenate(column) for column in zip(*rows)]

    def breakouts(self, line, way, price, known, candles, steps, count):
        """The first close beyond each line: its candle, how far beyond, closed back within 5 and 20, went on, trade."""
        close, many = candles[:, 3], len(candles)
        closes = {1: Market(np.stack([close] * 4, axis=1), True), -1: Market(np.stack([close] * 4, axis=1), False)}
        at = np.empty(len(price), int)
        for one in (1, -1):
            mine = way == one
            # strictly beyond: the smallest number above the line
            at[mine] = closes[one].forward(np.minimum(known[mine] + 1, many - 1), np.nextafter(price[mine], one * np.inf))
        there = (at < many - 21) & (known + 1 < many)
        line, way, price, at = line[there], way[there], price[there], at[there]
        beyond, step = way * (close[at] - price), steps[at]
        after = np.stack([way * (close[at + k] - price) <= 0 for k in range(1, 21)])
        start = (at + 1) * count
        entry = self.five[start, 0]
        on, back = self.look(way, "forward", start, entry + way * step), self.look(way, "back", start, entry - way * step)
        went = np.where(on == back, -1, on < back)
        aim = self.look(way, "forward", start, entry + 2 * way * step)
        gain = np.where(aim < back, 2 * step / entry, np.where(np.minimum(aim, back) <= self.last, -step / entry, np.nan))
        touched = self.look(way, "back", start, price) < start + 20 * count
        return line, start, beyond / step, after[:5].any(axis=0), after.any(axis=0), touched, went, gain

    def candle(self, line, touch, way, price, candles, steps, count):
        """Waiting for the candle: it touched the line, closed back on the right side and in the right colour."""
        at = touch // count
        good = (way * (price - candles[at, 3]) > 0) & (way * (candles[at, 0] - candles[at, 3]) > 0) & ((at + 1) * count <= self.last)
        line, way, at = line[good], way[good], at[good]
        entry, step, start = candles[at, 3], steps[at], (at + 1) * count
        back, on = self.look(way, "back", start, entry - way * step), self.look(way, "forward", start, entry + way * step)
        aim = self.look(way, "back", start, entry - 2 * way * step)
        gain = np.where(aim < on, 2 * step / entry, np.where(np.minimum(aim, on) <= self.last, -step / entry, np.nan))
        return line, start, np.where(back == on, -1, back < on), gain


def study(five, name="", side=SIDE, far=1):
    """Every case as columns. The first seven: kind of line, chart, real or not, way, zone, how
    far the price had gone from it, and how far a random line lies beyond its real one."""
    coin, out = Coin(five, far), {"tests": [], "before": [], "breakouts": [], "candle": []}
    for minutes in CHARTS:
        count = minutes // 5
        candles = longer(five, count)
        steps = average_range(candles, 14)
        known, way, price, at = found = lines(candles, side)
        which, other = nobody(known, way, price, candles[:, 3], steps)
        every = np.concatenate([np.arange(len(price)), which])
        k, w, p = known[every], way[every], np.concatenate([price, other])
        real = np.arange(len(every)) < len(price)
        past = w * (p - price[every]) / steps[k]  # how far beyond its real line a random one lies; 0 for the real one
        zone = neighbours(k, p, w, steps[k], found) - real  # not the line itself
        reaction = w * (p - candles[k, 3]) / steps[k]
        ids, start = np.arange(len(every)), np.minimum((k + 1) * count, coin.last)
        tested = coin.follow(ids, w, p, start, np.full(len(every), coin.last), steps, count)
        about = lambda i: (np.full(len(i), "turning points"), np.full(len(i), minutes), real[i], w[i], zone[i], reaction[i], past[i])
        out["tests"].append((*about(tested[0]), *tested[1:]))
        early = coin.before(ids, w, p, candles[k, 3], steps[k], start, np.full(len(every), coin.last), steps, count)
        out["before"].append((*about(early[0]), *early[1:]))
        broken = coin.breakouts(ids, w, p, k, candles, steps, count)
        out["breakouts"].append((*about(broken[0]), *broken[1:]))
        first = tested[1] == 1
        i, touch = tested[0][first], tested[2][first]
        waited = coin.candle(i, touch, w[i], p[i], candles, steps, count)
        out["candle"].append((*about(waited[0]), *waited[1:]))
    hours = longer(five, 12)
    steps = average_range(hours, 14)
    for kind, length in (("yesterday", 288), ("last week", 2016)):
        stretch = longer(five[: len(five) // length * length], length)
        i = np.arange(1, len(stretch))
        known = np.tile(i * length // 12 - 1, 2)  # the last hour before the new day
        way, price = np.repeat([1, -1], len(i)), np.concatenate([stretch[i - 1, 1], stretch[i - 1, 2]])
        which, other = nobody(known, way, price, hours[:, 3], steps)
        every, p = np.concatenate([np.arange(len(price)), which]), np.concatenate([price, other])
        k, w, real = known[every], way[every], np.arange(len(every)) < len(price)
        start = (k + 1) * 12
        tested = coin.follow(np.arange(len(p)), w, p, start, start + length - 1, steps, 12, 1)
        j = tested[0]
        out["tests"].append((np.full(len(j), kind), np.full(len(j), 60), real[j], w[j], j * 0, j * 0.0, j * 0.0, *tested[1:]))
        early = coin.before(np.arange(len(p)), w, p, hours[k, 3], steps[k], start, start + length - 1, steps, 12)
        j = early[0]
        out["before"].append((np.full(len(j), kind), np.full(len(j), 60), real[j], w[j], j * 0, j * 0.0, j * 0.0, *early[1:]))
    if name in ROUND:
        for kind, size in (("round numbers", ROUND[name]), ("very round numbers", 5 * ROUND[name])):
            for tenth in range(10):
                known = np.arange(1, len(five) // 288) * 24 - 1
                close = hours[known, 3]
                under = np.floor((close - tenth * size / 10) / size) * size + tenth * size / 10
                w, p, start = np.repeat([1, -1], len(known)), np.concatenate([under + size, under]), (np.tile(known, 2) + 1) * 12
                tested = coin.follow(np.arange(len(p)), w, p, start, start + 287, steps, 12, 1)
                j = tested[0]
                out["tests"].append((np.full(len(j), kind), np.full(len(j), 60), np.full(len(j), tenth == 0), w[j], np.full(len(j), tenth), j * 0.0, j * 0.0, *tested[1:]))
                early = coin.before(np.arange(len(p)), w, p, np.tile(close, 2), np.tile(steps[known], 2), start, start + 287, steps, 12)
                j = early[0]
                out["before"].append((np.full(len(j), kind), np.full(len(j), 60), np.full(len(j), tenth == 0), w[j], np.full(len(j), tenth), j * 0.0, j * 0.0, *early[1:]))
    return {what: [np.concatenate(column) for column in zip(*parts)] for what, parts in out.items() if parts}


def run(job):
    return study(read(job), job) if job in COINS else study(chance(job))


def chance(seed, candles=210_240, steps=60):
    """Candles that move by chance and nothing else, each made of 60 small steps."""
    path = np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.0002, candles * steps))).reshape(candles, steps)
    opened = np.append(1.0, path[:-1, -1])
    return np.stack([opened, np.maximum(opened, path.max(axis=1)), np.minimum(opened, path.min(axis=1)), path[:, -1]], axis=1)


def shares(week, good, real):
    """Real lines and lines nobody draws: how many, the share of each, the difference and how far luck can move it."""
    found, pulls = [], 0
    for which, sign in ((real, 1), (~real, -1)):
        many = int(which.sum())
        if not many:
            return None
        mean = good[which].mean()
        found += [many, float(mean)]
        pulls = pulls + sign * np.bincount(week[which], good[which] - mean, minlength=WEEKS) / many
    return *found, found[1] - found[3], float(1.96 * (pulls**2).sum() ** 0.5)


def questions(cases, chosen):
    """Everything we ask of the cases that `chosen` lets through, as rows: question, which lines, chart, numbers."""
    kind, chart, real, way, zone, reaction, past, test, touch, result, gain = cases["tests"]
    here, turning = chosen(touch) & (result >= 0), kind == "turning points"
    first = here & turning & (test == 1)
    charts = {"all": np.ones(len(chart), bool), **{name: chart == minutes for minutes, name in CHARTS.items()}}
    asked = [("bounced", "first test", name, first & on) for name, on in charts.items()]
    asked += [("bounced", "first test, support", "all", first & (way < 0)), ("bounced", "first test, resistance", "all", first & (way > 0))]
    asked += [("bounced", f"first test, random lines {name} the real one", "all", first & (real | on)) for name, on in (("short of", past < 0), ("beyond", past > 0))]
    asked += [("bounced", f"test {number}", "all", here & turning & (test == number)) for number in range(2, TESTS + 1)]
    asked += [("bounced", f"zone with {name} other turning points", "all", first & on) for name, on in (("no", zone == 0), ("1", zone == 1), ("2", zone == 2), ("3 or more", zone >= 3))]
    asked += [("bounced", f"the price had gone {name} steps away", "all", first & on) for name, on in (("less than 2", reaction < 2), ("2 to 4", (reaction >= 2) & (reaction < 4)), ("4 or more", reaction >= 4))]
    asked += [("bounced", name, "1 hour", here & (kind == name) & (test == 1)) for name in ("yesterday", "last week", "round numbers", "very round numbers")]
    asked += [("held after a breakout", "broken line, first return", name, here & turning & (test == 0) & on) for name, on in charts.items()]
    for question, which, name, use in asked:
        yield question, which, name, shares(touch[use] // WEEK, (result[use] == 1).astype(float), real[use])

    kind, chart, real, way, zone, reaction, past, early, touch, result, gain = cases["before"]
    here, turning = chosen(touch) & (result >= 0), kind == "turning points"
    one = here & (early == 1)
    asked = [(f"{steps:g} step{'s' if steps > 1 else ''} before the line", "all", here & turning & (early == steps)) for steps in BEFORE]
    asked += [("1 step before the line", name, one & turning & (chart == minutes)) for minutes, name in CHARTS.items()]
    asked += [("1 step before support", "all", one & turning & (way < 0)), ("1 step before resistance", "all", one & turning & (way > 0))]
    asked += [(f"1 step before the line, random lines {name} the real one", "all", one & turning & (real | on)) for name, on in (("short of", past < 0), ("beyond", past > 0))]
    asked += [(f"1 step before a zone with {name} other turning points", "all", one & turning & on) for name, on in (("no", zone == 0), ("1", zone == 1), ("2", zone == 2), ("3 or more", zone >= 3))]
    asked += [(f"1 step before: {name}", "1 hour", one & (kind == name)) for name in ("yesterday", "last week", "round numbers", "very round numbers")]
    for which, name, use in asked:
        yield "turned back", which, name, shares(touch[use] // WEEK, (result[use] == 1).astype(float), real[use])

    kind, chart, real, way, zone, reaction, past, start, turned, _ = cases["candle"]
    use = chosen(start) & (turned >= 0)
    yield "bounced", "first test, after a candle that turns", "all", shares(start[use] // WEEK, (turned[use] == 1).astype(float), real[use])

    kind, chart, real, way, zone, reaction, past, start, beyond, five, twenty, again, went, gain = cases["breakouts"]
    here = chosen(start)
    charts = {"all": np.ones(len(chart), bool), **{name: chart == minutes for minutes, name in CHARTS.items()}}
    sizes = {"closed up to a quarter step beyond": beyond < 0.25, "closed a quarter to half a step beyond": (beyond >= 0.25) & (beyond < 0.5), "closed half to one step beyond": (beyond >= 0.5) & (beyond < 1), "closed one step or more beyond": beyond >= 1}
    groups = [("any close beyond the line", name, on) for name, on in charts.items()] + [(name, "all", on) for name, on in sizes.items()]
    for question, value in (("false breakout within 5 candles", five), ("false breakout within 20 candles", twenty), ("came back to the line within 20 candles", again), ("went on", went)):
        for which, name, on in groups:
            use = here & on & (value >= 0)
            yield question, which, name, shares(start[use] // WEEK, (value[use] == 1).astype(float), real[use])


def trades(cases, chosen):
    """The six trades: trades, winners and the average trade before and after fees, for real lines and for nobody's."""
    kind, chart, real, way, *_, test, touch, _, gain = cases["tests"]
    turning = kind == "turning points"
    bets = {"order at the line, first test": (chart, real, touch, gain, turning & (test == 1)), "order at a broken line, first return": (chart, real, touch, gain, turning & (test == 0))}
    kind, chart, real, way, zone, reaction, past, early, touch, _, gain = cases["before"]
    one = (kind == "turning points") & (early == 1)
    bets["order one step before the line"] = chart, real, touch, gain, one
    for name, on in (("short of", past < 0), ("beyond", past > 0)):
        bets[f"order one step before the line, random lines {name} the real one"] = chart, real, touch, gain, one & (real | on)
    chart, real, start, gain = (cases["candle"][i] for i in (1, 2, 7, 9))
    bets["after a candle that turns, first test"] = chart, real, start, gain, np.ones(len(chart), bool)
    chart, real, start, beyond, gain = (cases["breakouts"][i] for i in (1, 2, 7, 8, 13))
    bets["breakout"] = chart, real, start, gain, np.ones(len(chart), bool)
    bets["breakout, closed one step or more beyond"] = chart, real, start, gain, beyond >= 1
    for bet, (chart, real, start, gain, use) in bets.items():
        for name, minutes in {"all": None, **({} if "random lines" in bet else {name: minutes for minutes, name in CHARTS.items()})}.items():
            on = use & chosen(start) & ~np.isnan(gain) & (True if minutes is None else chart == minutes)
            found = shares(start[on] // WEEK, (gain[on] > 0).astype(float), real[on])
            if found:
                result = gain[on][real[on]], gain[on][~real[on]]
                after = [float(((1 + one) * (1 - FEE) ** 2 - 1).mean()) for one in result]
                yield bet, name, *found, float(result[0].mean()), after[0], float(result[1].mean()), after[1]


def together(parts):
    return {what: [np.concatenate(column) for column in zip(*(part[what] for part in parts))] for what in parts[0]}


def drawn(name):
    """The price and direction of every line, once for each chart it is on."""
    five = read(name)
    return [(name, *line) for minutes in CHARTS for line in zip(*(column.tolist() for column in lines(longer(five, minutes // 5))[1:3]))]


if __name__ == "__main__":
    with ProcessPoolExecutor(int(sys.argv[1]) if len(sys.argv) > 1 else 4) as pool:  # python levels.py 1: slower, with less memory
        bitcoin, ether, *made = pool.map(run, [*COINS, *range(4)])
    always = lambda at: np.ones(len(at), bool)
    both = together([bitcoin, ether])
    groups = {"Bitcoin and Ether": (both, always), "Bitcoin": (bitcoin, always), "Ether": (ether, always), "October 2024 to September 2025": (both, lambda at: at < HALF),
              "October 2025 to September 2026": (both, lambda at: at >= HALF), "Pure chance": (together(made), always)}
    results, bets = [], []
    every = [line for name in COINS for line in drawn(name)]
    print(f"{len(every):,} lines at old highs and lows on the five charts, {len(set(every)):,} of them different\n")
    for prices, (cases, chosen) in groups.items():
        print(prices)
        for question, which, chart, found in questions(cases, chosen):
            if found:
                many, share, others, usual, gap, margin = found
                results.append([prices, question, which, chart, *found])
                print(f"  {question:<40} {which:<60} {chart:<10} {many:>6,}: {share:6.1%}   nobody's lines {others:>7,}: {usual:6.1%}   {100 * gap:+5.1f} (give or take {100 * margin:.1f})")
        for bet, chart, many, share, others, usual, gap, margin, before, after, before_other, after_other in trades(cases, chosen):
            bets.append([prices, bet, chart, many, share, others, usual, gap, margin, before, after, before_other, after_other])
            print(f"  trade: {bet:<42} {chart:<10} {many:>6,}: {share:6.1%} won, nobody's lines {usual:6.1%}, {100 * gap:+5.1f} (give or take {100 * margin:.1f}); average {before:+.3%}, after fees {after:+.3%}; nobody's {before_other:+.3%}, {after_other:+.3%}")
    write("results.csv", ["prices", "question", "which", "chart", "real_lines", "share", "other_lines", "share_others", "difference", "margin"], results)
    write("trades.csv", ["prices", "trade", "chart", "real_lines", "won", "other_lines", "won_others", "difference", "margin", "average", "average_after_fees", "average_others", "average_others_after_fees"], bets)
