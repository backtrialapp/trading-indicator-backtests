// The same test worked out a second time, on its own and one trade at a time, so a mistake in one program
// would show up as a difference. Put bitcoin-5-minute.csv and ether-5-minute.csv in this folder
// (risk_reward.py says where they come from) and run: node check.mjs
import { readFileSync } from "node:fs";

const RATIOS = [0.5, 1, 1.5, 2, 3, 4, 5];
const FEE = 0.001; // on every order

const coins = ["bitcoin", "ether"].map((name) => {
  const rows = readFileSync(`${name}-5-minute.csv`, "utf8").trim().split("\n").slice(1).map((line) => line.split(","));
  const [open, high, low, close] = [1, 2, 3, 4].map((column) => Float64Array.from(rows, (row) => Number(row[column])));
  return { open, high, low, close, last: rows.findIndex(([time]) => time >= "2026-07-01") };
});

/** Follow one trade until its stop, or until it has gone five times as far the right way. Adds a win for every target it reached before the stop. */
function follow({ open, high, low }, entry, way, stop, count) {
  const paid = open[entry], stopped = paid * (1 - way * stop);
  const targets = RATIOS.map((ratio) => paid * (1 + way * ratio * stop));
  let reached = 0; // targets so far
  for (let i = entry; i < open.length; i++) {
    const lost = way > 0 ? low[i] <= stopped : high[i] >= stopped;
    if (!lost) while (reached < RATIOS.length && (way > 0 ? high[i] >= targets[reached] : low[i] <= targets[reached])) reached++;
    if (lost || reached === RATIOS.length) {
      for (let k = 0; k < RATIOS.length; k++) {
        count.done[k]++;
        if (k < reached) count.won[k]++;
      }
      return;
    }
  }
  // the prices ended first: only the targets it already reached are finished trades
  for (let k = 0; k < reached; k++) count.done[k]++, count.won[k]++;
}
const nothing = () => ({ done: RATIOS.map(() => 0), won: RATIOS.map(() => 0) });

function show(label, { done, won }, stop) {
  const keep = (1 - FEE) ** 2;
  const line = RATIOS.map((ratio, k) => {
    const share = won[k] / done[k], win = (1 + ratio * stop) * keep - 1, loss = (1 - stop) * keep - 1;
    return `1:${ratio} ${(100 * share).toFixed(1)}% (average ${(100 * (share * win + (1 - share) * loss)).toFixed(3)}% after fees)`;
  });
  console.log(`  ${label}, ${done[0]} trades: ${line.join("  ")}`);
}

console.log("A trade up and a trade down on every candle");
for (const stop of [0.0025, 0.005, 0.01, 0.02]) {
  const count = nothing();
  for (const coin of coins) for (let entry = 0; entry < coin.last; entry++) for (const way of [1, -1]) follow(coin, entry, way, stop, count);
  show(`stop ${100 * stop}%`, count, stop);
}

/** Put `count` candles in a row together: only the closing price, the high and the low are needed. */
function longer({ high, low, close }, count) {
  const made = [];
  for (let i = 0; i < close.length; i += count) {
    let [top, bottom] = [-Infinity, Infinity];
    for (let k = i; k < i + count; k++) [top, bottom] = [Math.max(top, high[k]), Math.min(bottom, low[k])];
    made.push({ high: top, low: bottom, close: close[i + count - 1] });
  }
  return made;
}
const average = (list) => list.reduce((sum, one) => sum + one, 0) / list.length;
const exact = (value) => Math.round(value * 1e6) / 1e6;

/** Each strategy looks at one candle after another and says 1 (up), -1 (down) or 0 (nothing). */
const strategies = {
  "RSI 14, 30 and 70": () => {
    let last, up = 0, down = 0, before;
    return ({ close }) => {
      const move = last === undefined ? 0 : close - last;
      last = close;
      up += (Math.max(move, 0) - up) / 14;
      down += (Math.max(-move, 0) - down) / 14;
      const now = exact((100 * up) / Math.max(up + down, 1e-300)), was = before ?? now;
      before = now;
      return now < 70 && was >= 70 ? -1 : now > 30 && was <= 30 ? 1 : 0;
    };
  },
  "Bollinger Bands 20, 2": () => {
    const seen = [];
    let before = 0;
    return ({ close }) => {
      seen.push(close);
      if (seen.length > 20) seen.shift();
      if (seen.length < 20) return 0;
      const middle = average(seen), spread = Math.sqrt(average(seen.map((one) => (one - middle) ** 2)));
      const now = spread > 1e-9 * middle ? exact((close - middle) / spread) : 0, was = before;
      before = now;
      return now <= 2 && was > 2 ? -1 : now >= -2 && was < -2 ? 1 : 0;
    };
  },
  "MACD 12, 26, 9": () => {
    let fast, slow, signal, above;
    return ({ close }) => {
      fast = fast === undefined ? close : fast + (close - fast) * (2 / 13);
      slow = slow === undefined ? close : slow + (close - slow) * (2 / 27);
      const line = fast - slow;
      signal = signal === undefined ? line : signal + (line - signal) * (2 / 10);
      const was = above;
      above = Math.sign(line - signal);
      return was === undefined || above === was ? 0 : above;
    };
  },
  "EMA 9 and 21": () => {
    let fast, slow, above;
    return ({ close }) => {
      fast = fast === undefined ? close : fast + (close - fast) * 0.2;
      slow = slow === undefined ? close : slow + (close - slow) * (2 / 22);
      const was = above;
      above = Math.sign(fast - slow);
      return was === undefined || above === was ? 0 : above;
    };
  },
  "Supertrend 10, 3": () => {
    const ranges = [];
    let last, range, upper, lower, trend = -1;
    return ({ high, low, close }) => {
      const now = last === undefined ? high - low : Math.max(high - low, Math.abs(high - last), Math.abs(low - last)), before = last;
      last = close;
      if (ranges.length < 10) {
        ranges.push(now);
        if (ranges.length < 10) return 0;
        range = average(ranges);
      } else range = (range * 9 + now) / 10;
      const top = (high + low) / 2 + 3 * range, bottom = (high + low) / 2 - 3 * range, was = trend;
      if (upper === undefined || top < upper || before > upper) upper = top;
      if (lower === undefined || bottom > lower || before < lower) lower = bottom;
      if (trend < 0 && close > upper) trend = 1;
      else if (trend > 0 && close < lower) trend = -1;
      return trend === was ? 0 : trend;
    };
  },
  "Golden cross 50 and 200": () => {
    const seen = [];
    let above;
    return ({ close }) => {
      seen.push(close);
      if (seen.length > 200) seen.shift();
      if (seen.length < 200) return 0;
      const was = above;
      above = Math.sign(exact(average(seen.slice(-50))) - exact(average(seen)));
      return was === undefined || above === was ? 0 : above;
    };
  },
  "Breakout of 20 candles": () => {
    const seen = [];
    let before = 0;
    return (candle) => {
      const ready = seen.length === 20, was = before;
      const now = !ready ? 0 : candle.close > Math.max(...seen.map((one) => one.high)) ? 1 : candle.close < Math.min(...seen.map((one) => one.low)) ? -1 : 0;
      seen.push(candle);
      if (seen.length > 20) seen.shift();
      before = now;
      return now === was ? 0 : now;
    };
  },
};

for (const minutes of [15, 60])
  for (const stop of [0.01, 0.02]) {
    console.log(`\nOnly at the signals of a strategy on the ${minutes}-minute chart, stop ${100 * stop}%`);
    for (const [name, make] of Object.entries(strategies)) {
      const count = nothing();
      for (const coin of coins) {
        const strategy = make();
        longer(coin, minutes / 5).forEach((candle, i) => {
          const way = strategy(candle), entry = ((i + 1) * minutes) / 5;
          if (way && i >= 200 && entry < coin.last) follow(coin, entry, way, stop, count);
        });
      }
      show(name, count, stop);
    }
  }
