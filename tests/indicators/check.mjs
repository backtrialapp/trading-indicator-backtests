// The same test worked out a second time, on its own and one signal at a time, so a mistake in one program would show up
// as a difference. First run indicators.py (it says which price files you need), then, in the same folder: node check.mjs
import { readFileSync } from "node:fs";

const SETTLE = 200, FEE = 0.001, AHEAD = [1, 5, 10, 20, 50], WEEK = 2016, YEAR = 365 * 288;
const table = (name) => {
  const [head, ...rows] = readFileSync(name, "utf8").trim().split("\n").map((line) => line.split(","));
  return rows.map((row) => Object.fromEntries(row.map((value, i) => [head[i], value])));
};
const sum = (values) => values.reduce((all, one) => all + one, 0);
const mean = (values) => sum(values) / values.length;

function read(name, count) {
  const five = table(`${name}-5-minute.csv`).map(({ open, high, low, close }) => ({ open: +open, high: +high, low: +low, close: +close }));
  const made = [];
  for (let i = 0; i < five.length; i += count) {
    const group = five.slice(i, i + count);
    made.push({ open: group[0].open, high: Math.max(...group.map((one) => one.high)), low: Math.min(...group.map((one) => one.low)), close: group.at(-1).close });
  }
  return made;
}

/** The last `length` candles up to number i. Before there are that many, the first one stands in for the missing ones. */
const last = (candles, i, length) => (i >= length - 1 ? candles.slice(i - length + 1, i + 1) : [...Array(length - 1 - i).fill(candles[0]), ...candles.slice(0, i + 1)]);
const highest = (candles) => Math.max(...candles.map((one) => one.high));
const lowest = (candles) => Math.min(...candles.map((one) => one.low));

/** Wilder's running average: a plain one until there are enough values. */
function wilder(length) {
  let seen = 0, now = 0;
  return (value) => ((seen = Math.min(seen + 1, length)), (now = (now * (seen - 1) + value) / seen));
}
function exponential(length) {
  let now;
  return (value) => (now = now === undefined ? value : now + ((value - now) * 2) / (length + 1));
}
/** Gives 1 or -1 on the candle where a yes-or-no question changes its answer. */
function change() {
  let was;
  return (yes) => {
    const turned = was !== undefined && yes !== was;
    was = yes;
    return turned ? (yes ? 1 : -1) : 0;
  };
}
const span = (candles, i) => (i ? Math.max(candles[i].high - candles[i].low, Math.abs(candles[i].high - candles[i - 1].close), Math.abs(candles[i].low - candles[i - 1].close)) : candles[i].high - candles[i].low);

const INDICATORS = {
  RSI(candles) {
    const gain = wilder(14), loss = wilder(14);
    let before = 50;
    return candles.map(({ close }, i) => {
      if (!i) return 0;
      const step = close - candles[i - 1].close, won = gain(Math.max(step, 0)), lost = loss(Math.max(-step, 0));
      const now = lost ? 100 - 100 / (1 + won / lost) : won ? 100 : 0, signal = now > 30 && before <= 30 ? 1 : now < 70 && before >= 70 ? -1 : 0;
      before = now;
      return signal;
    });
  },
  Stochastic(candles) {
    const raw = [], k = [];
    let d = 0;
    const three = (values) => (values.length < 3 ? [...Array(3 - values.length).fill(values[0]), ...values] : values.slice(-3)).reduce((a, b) => a + b) / 3;
    return candles.map(({ close }, i) => {
      const group = last(candles, i, 14), top = highest(group), bottom = lowest(group), before = k.at(-1), old = d;
      raw.push(top > bottom ? (100 * (close - bottom)) / (top - bottom) : 50);
      k.push(three(raw));
      d = three(k);
      const now = k.at(-1);
      return now > d && !(before > old) && now < 20 ? 1 : now < d && !(before < old) && now > 80 ? -1 : 0;
    });
  },
  "Bollinger Bands"(candles) {
    let place = 0;
    return candles.map(({ close }, i) => {
      const group = last(candles, i, 20).map((one) => one.close), middle = mean(group), reach = 2 * Math.sqrt(mean(group.map((one) => (one - middle) ** 2)));
      const was = place;
      place = close <= middle - reach ? -1 : close >= middle + reach ? 1 : 0;
      return was === -1 && place !== -1 ? 1 : was === 1 && place !== 1 ? -1 : 0;
    });
  },
  MACD(candles) {
    const fast = exponential(12), slow = exponential(26), signal = exponential(9), turn = change();
    return candles.map(({ close }) => {
      const line = fast(close) - slow(close);
      return turn(line > signal(line));
    });
  },
  "EMA 9 and 21"(candles) {
    const fast = exponential(9), slow = exponential(21), turn = change();
    return candles.map(({ close }) => turn(fast(close) > slow(close)));
  },
  "Golden cross"(candles) {
    const turn = change();
    let fifty = 50 * candles[0].close, twoHundred = 200 * candles[0].close;
    return candles.map(({ close }, i) => {
      fifty += close - candles[Math.max(i - 50, 0)].close;
      twoHundred += close - candles[Math.max(i - 200, 0)].close;
      return turn(fifty / 50 > twoHundred / 200);
    });
  },
  Supertrend(candles) {
    const average = wilder(10), turn = change();
    let rising = false, stop = Infinity, other = -Infinity; // the line itself, and the band waiting on the other side
    return candles.map(({ high, low, close }, i) => {
      const reach = 3 * average(span(candles, i)), top = (high + low) / 2 + reach, bottom = (high + low) / 2 - reach, before = candles[i - 1]?.close;
      if (i < 9) return turn(false);
      if (i === 9) [stop, other] = [top, bottom];
      else if (rising) [stop, other] = [Math.max(stop, bottom), before > other ? top : Math.min(other, top)];
      else [stop, other] = [Math.min(stop, top), before < other ? bottom : Math.max(other, bottom)];
      if (rising ? close < stop : close > stop) [rising, stop, other] = [!rising, other, stop];
      return turn(rising);
    });
  },
  "Parabolic SAR"(candles) {
    const turn = change();
    let rising, stop, extreme, pace;
    return candles.map((candle, i) => {
      if (!i) return turn(false);
      const old = candles.slice(Math.max(i - 2, 0), i);
      if (i === 1) {
        rising = candle.close > candles[0].close;
        [stop, extreme, pace] = rising ? [candles[0].low, candle.high, 0.02] : [candles[0].high, candle.low, 0.02];
      }
      stop += pace * (extreme - stop);
      if (rising ? candle.low < stop : candle.high > stop) {
        rising = !rising;
        [stop, extreme, pace] = rising ? [Math.min(candle.low, extreme), candle.high, 0.02] : [Math.max(candle.high, extreme), candle.low, 0.02];
      } else if (i > 1 && (rising ? candle.high > extreme : candle.low < extreme)) {
        extreme = rising ? candle.high : candle.low;
        pace = Math.min(pace + 0.02, 0.2);
      }
      stop = rising ? Math.min(stop, lowest(old)) : Math.max(stop, highest(old));
      return turn(rising);
    });
  },
  ADX(candles) {
    const range = wilder(14), plus = wilder(14), minus = wilder(14), strength = wilder(14), turn = change();
    return candles.map((candle, i) => {
      if (!i) return 0;
      const up = candle.high - candles[i - 1].high, down = candles[i - 1].low - candle.low;
      const all = range(span(candles, i)), rise = (100 * plus(up > down && up > 0 ? up : 0)) / all, fall = (100 * minus(down > up && down > 0 ? down : 0)) / all;
      const signal = turn(rise > fall);
      return strength(rise + fall > 0 ? (100 * Math.abs(rise - fall)) / (rise + fall) : 0) > 25 ? signal : 0;
    });
  },
  Ichimoku(candles) {
    let side = 0;
    return candles.map((_, i) => {
      const short = last(candles, i, 9), long = last(candles, i, 26), gap = highest(short) + lowest(short) - (highest(long) + lowest(long));
      if (!gap || Math.sign(gap) === side) return 0;
      return (side = Math.sign(gap));
    });
  },
};

/** The signals that count: from the 200th candle on, and with a candle after them to trade on. */
const signalsOf = (name, candles) => INDICATORS[name](candles).flatMap((way, i) => (way && i >= SETTLE && i < candles.length - 1 ? [{ i, way }] : []));

/** How far the price went the way of a signal, or nothing if the candles end before that. */
function move(candles, { i, way }, ahead, wait = 1) {
  const from = candles[i + wait], to = candles[i + wait + ahead];
  return from && to && way * (to.open / from.open - 1);
}
const right = (moved) => (moved > 0 ? 1 : moved < 0 ? 0 : 0.5);

/** The share that was right, the average move, and how far luck can take both: all signals of one block count as one. */
function judge(found) {
  const share = mean(found.map((one) => right(one.moved))), average = mean(found.map((one) => one.moved)), pulls = new Map();
  for (const { block, moved } of found) {
    const pull = pulls.get(block) ?? [0, 0];
    pulls.set(block, [pull[0] + right(moved) - share, pull[1] + moved - average]);
  }
  const margin = (k) => (1.96 * Math.sqrt(sum([...pulls.values()].map((pull) => pull[k] ** 2)))) / found.length;
  return { count: found.length, share, margin: margin(0), average, spread: margin(1) };
}
const all = (markets, ahead, wait = 1, only = () => true) =>
  markets.flatMap(({ candles, signals, block }) => signals.filter(only).flatMap((signal) => {
    const moved = move(candles, signal, ahead, wait);
    return moved === undefined ? [] : [{ moved, block: Math.floor(signal.i / block) }];
  }));

function traded(candles, signals) {
  const results = [];
  let side = 0, paid = 0, balance = 1, orders = 0;
  for (const { i, way } of signals) {
    if (way === side) continue;
    const price = candles[i + 1].open;
    if (side) results.push(side * (price / paid - 1));
    [side, paid, orders] = [way, price, orders + 1];
  }
  for (const result of results) balance *= 1 + result;
  return { results, balance: balance * (1 + side * (candles.at(-1).close / paid - 1)) * (1 - FEE) ** (2 * orders) };
}

let same = 0, different = 0;
function check(what, ours, theirs) {
  const digits = theirs.split(".")[1]?.length ?? 0;
  if (Math.abs(ours - theirs) <= 0.5 * 10 ** -digits + 1e-9) return same++;
  different++;
  console.log("DIFFERENT", what, ours, theirs);
}

const charts = Object.fromEntries([5, 15, 60, 240].map((minutes) => [`${minutes} minutes`, ["bitcoin", "ether"].map((name) => ({ candles: read(name, minutes / 5), week: WEEK / (minutes / 5), block: WEEK / (minutes / 5), year: YEAR / (minutes / 5) }))]));
const days = table("eurofxref-hist.csv").filter((day) => day.Date >= "1999-01-01" && day.Date <= "2026-10-31").reverse();
charts["Seven currency pairs"] = ["EUR/USD", "GBP/USD", "USD/JPY", "USD/CHF", "AUD/USD", "USD/CAD", "NZD/USD"].map((pair) => {
  const [bought, paid] = pair.split("/").map((name) => (day) => (name === "EUR" ? 1 : +day[name]));
  return { candles: days.map((day) => paid(day) / bought(day)).map((rate) => ({ open: rate, high: rate, low: rate, close: rate })), week: 5, block: 20 };
});
const results = table("results.csv"), pairs = table("pairs.csv"), known = {};

for (const [chart, markets] of Object.entries(charts)) {
  console.log(`\n${chart}, right 10 candles later, and won when traded`);
  for (const row of results.filter((one) => one.chart === chart)) {
    const name = row.indicator, own = markets.map((market) => ({ ...market, signals: signalsOf(name, market.candles) }));
    (known[chart] ??= {})[name] = own;
    for (const ahead of AHEAD) {
      const { count, share, margin, average, spread } = judge(all(own, ahead));
      check([chart, name, ahead, "right"], share, row[`right_${ahead}_candles_later`]);
      check([chart, name, ahead, "margin"], margin, row[`margin_${ahead}_candles_later`]);
      if (ahead !== 10) continue;
      check([chart, name, "signals"], count, row.signals);
      check([chart, name, "average move"], average, row.average_move_10_candles_later);
      check([chart, name, "its margin"], spread, row.margin_of_the_move);
      const later = [1, 2, 3, 4].flatMap((weeks) => own.flatMap((one) => all([one], 10, 1 + weeks * one.week)));
      check([chart, name, "weeks later"], judge(later).share, row.right_weeks_later_without_signal);
      check([chart, name, "a candle late"], judge(all(own, 10, 2)).share, row.right_when_acting_a_candle_late);
    }
    if (own[0].year)
      ["bitcoin", "ether"].forEach((coin, k) => {
        check([chart, name, coin, "first year"], judge(all([own[k]], 10, 1, ({ i }) => i < own[k].year)).share, row[`${coin}_right_first_year`]);
        check([chart, name, coin, "second year"], judge(all([own[k]], 10, 1, ({ i }) => i >= own[k].year)).share, row[`${coin}_right_second_year`]);
      });
    const trades = own.map((one) => traded(one.candles, one.signals)), finished = trades.flatMap((one) => one.results), won = finished.filter((one) => one > 0);
    check([chart, name, "trades"], finished.length, row.trades);
    check([chart, name, "won"], won.length / finished.length, row.share_won);
    check([chart, name, "won after fees"], finished.filter((one) => (1 + one) * (1 - FEE) ** 2 > 1).length / finished.length, row.share_won_after_fees);
    check([chart, name, "average win"], mean(won), row.average_win);
    check([chart, name, "average loss"], -mean(finished.filter((one) => one <= 0)), row.average_loss);
    check([chart, name, "average trade"], mean(finished), row.average_trade);
    if (own[0].year) ["bitcoin", "ether"].forEach((coin, k) => check([chart, name, coin, "balance"], 10_000 * trades[k].balance, row[`${coin}_10000_becomes_after_fees`]));
    console.log(`  ${name.padEnd(16)} ${(100 * judge(all(own, 10)).share).toFixed(1)}%  ${((100 * won.length) / finished.length).toFixed(1)}% of ${finished.length}`);
  }
}

// every pair with 100 signals or more in the first year has to be in the file, the best one of that year first
const places = {};
for (const [chart, found] of Object.entries(known).filter(([, one]) => Object.values(one)[0][0].year)) for (const first in found) for (const second in found) {
  if (first === second) continue;
  const other = found[second], row = pairs.find((one) => one.chart === chart && one.signal_of === first && one.when_this_agrees === second);
  const own = found[first].map((market, k) => {
    let next = 0, side = 0;
    const agreed = market.signals.filter(({ i, way }) => {
      while (next < other[k].signals.length && other[k].signals[next].i <= i) side = other[k].signals[next++].way;
      return side === way;
    });
    return { ...market, signals: agreed };
  });
  // a signal belongs to the first year when its ten candles are over by the end of it
  const [before, after, both] = [(i, year) => i + 11 <= year, (i, year) => i >= year, (i, year) => i + 11 <= year || i >= year].map((when) => judge(own.flatMap((one) => all([one], 10, 1, ({ i }) => when(i, one.year)))));
  check([chart, first, second, "is in the file"], before.count >= 100 ? 1 : 0, row ? "1" : "0");
  if (!row) continue;
  (places[chart] ??= []).push([pairs.indexOf(row), before.share]);
  check([chart, first, second, "signals"], before.count, row.signals_first_year);
  check([chart, first, second, "right"], before.share, row.right_first_year);
  check([chart, first, second, "signals after"], after.count, row.signals_second_year);
  check([chart, first, second, "right after"], after.share, row.right_second_year);
  check([chart, first, second, "margin after"], after.margin, row.margin_second_year);
  check([chart, first, second, "right in both"], both.share, row.right_both_years);
  check([chart, first, second, "margin of both"], both.margin, row.margin_both_years);
  check([chart, first, second, "average move"], both.average, row.average_move_both_years);
  check([chart, first, second, "its margin"], both.spread, row.margin_of_the_move);
}
for (const [chart, list] of Object.entries(places)) list.sort((a, b) => a[0] - b[0]).forEach(([, share], i) => check([chart, "place", i + 1], i && share > list[i - 1][1] + 1e-12 ? 1 : 0, "0"));
console.log(`\n${same.toLocaleString("en")} numbers in results.csv and pairs.csv worked out again: the same. Different: ${different}`);
