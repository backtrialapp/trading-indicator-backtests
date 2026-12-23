// The same test worked out a second time, on its own and one setting at a time, so a mistake in one program
// would show up as a difference. Put bitcoin-5-minute.csv and ether-5-minute.csv in this folder
// (supertrend_settings.py says where they come from) and run: node check.mjs
import { readFileSync } from "node:fs";

const FEE = 0.001; // on every order, where fees are counted
const START = 200; // the first candle that may be traded
const POPULAR = [[10, 3], [7, 3], [14, 3], [7, 2], [10, 2], [10, 1], [14, 4], [20, 4], [10, 5]];

function read(file) {
  return readFileSync(file, "utf8").trim().split("\n").slice(1).map((line) => {
    const [time, ...prices] = line.split(",");
    const [open, high, low, close] = prices.map(Number);
    return { time, open, high, low, close };
  });
}

/** Put `count` candles in a row together. */
function longer(candles, count) {
  const made = [];
  for (let i = 0; i < candles.length; i += count) {
    const group = candles.slice(i, i + count);
    made.push({
      time: group[0].time,
      open: group[0].open,
      high: Math.max(...group.map((one) => one.high)),
      low: Math.min(...group.map((one) => one.low)),
      close: group[count - 1].close,
    });
  }
  return made;
}

/** Wilder's average true range. Nothing until there are `length` candles. */
function averageRange(candles, length) {
  const found = new Float64Array(candles.length).fill(NaN);
  let sum = 0;
  candles.forEach(({ high, low }, i) => {
    const last = i ? candles[i - 1].close : NaN;
    const range = i ? Math.max(high - low, Math.abs(high - last), Math.abs(low - last)) : high - low;
    if (i < length) sum += range;
    if (i === length - 1) found[i] = sum / length;
    if (i >= length) found[i] = (found[i - 1] * (length - 1) + range) / length;
  });
  return found;
}

/** The trend after each candle: 1 with the line below the price, -1 with the line above it. */
function trends(candles, ranges, length, factor) {
  const found = new Int8Array(candles.length).fill(-1);
  let upper, lower, trend = -1;
  for (let i = length - 1; i < candles.length; i++) {
    const { high, low, close } = candles[i];
    const top = (high + low) / 2 + factor * ranges[i], bottom = (high + low) / 2 - factor * ranges[i];
    if (i === length - 1) [upper, lower] = [top, bottom];
    else {
      const last = candles[i - 1].close;
      if (top < upper || last > upper) upper = top;
      if (bottom > lower || last < lower) lower = bottom;
      if (trend === -1 && close > upper) trend = 1;
      else if (trend === 1 && close < lower) trend = -1;
    }
    found[i] = trend;
  }
  return found;
}

/** Trade every flip between two candles, at the opening price of the candle after it. */
function trade(candles, trend, begin, end) {
  let held = 0, paid = 0, balance = 1, trades = 0, won = 0, wonAfterFees = 0;
  for (let i = begin; i + 1 < end; i++) {
    if (trend[i] === trend[i - 1]) continue;
    const price = candles[i + 1].open;
    if (held) {
      const result = held * (price / paid - 1);
      balance *= 1 + result;
      trades += 1;
      if (result > 0) won += 1;
      if ((1 + result) * (1 - FEE) ** 2 > 1) wonAfterFees += 1;
    }
    [held, paid] = [trend[i], price];
  }
  if (held) balance *= 1 + held * (candles[end - 1].close / paid - 1);
  const orders = 2 * (trades + (held ? 1 : 0));
  return { balance, afterFees: balance * (1 - FEE) ** orders, orders, trades, won, wonAfterFees };
}

const coins = Object.entries({ BTC: "bitcoin", ETH: "ether" }).map(([name, file]) => [name, read(`${file}-5-minute.csv`)]);
for (const minutes of [5, 15, 60, 240]) {
  const markets = coins.map(([name, all]) => {
    const candles = longer(all, minutes / 5);
    return { name: `${name} ${minutes}m`, candles, divide: candles.findIndex((one) => one.time >= "2025-10-01") };
  });
  console.log(`\n${minutes} minutes`);
  for (const [length, factor] of POPULAR) {
    const both = markets.map(({ candles }) => trade(candles, trends(candles, averageRange(candles, length), length, factor), START, candles.length));
    const [trades, won, wonAfterFees] = ["trades", "won", "wonAfterFees"].map((what) => both[0][what] + both[1][what]);
    console.log(`  ${length}, ${factor}: ${trades} trades, ${((100 * won) / trades).toFixed(1)}% won, ${((100 * wonAfterFees) / trades).toFixed(1)}% after fees`);
  }
  for (const { name, candles, divide } of markets) {
    let best = { first: 0 }, blind = 0;
    const byFactor = [], byLength = [], lengths = [5, 7, 10, 14, 20, 50];
    const madeMoney = { "before fees": [0, 0, 0], "after fees": [0, 0, 0] };
    for (let length = 5; length <= 50; length++) {
      const ranges = averageRange(candles, length);
      for (let step = 10; step <= 60; step++) {
        const trend = trends(candles, ranges, length, step / 10);
        const first = trade(candles, trend, START, divide), second = trade(candles, trend, divide, candles.length);
        blind += second.afterFees / 2346;
        if (first.afterFees > best.first) best = { first: first.afterFees, second: second.afterFees, length, factor: step / 10 };
        const both = `${length} and ${step / 10}: ${Math.round(1e4 * first.afterFees * second.afterFees)} (${first.orders / 2 + second.orders / 2})`;
        if (length === 10 && step % 10 === 0) byFactor.push(both);
        if (step === 30 && lengths.includes(length)) byLength.push(both);
        for (const [kind, one, two] of [["before fees", first.balance > 1, second.balance > 1], ["after fees", first.afterFees > 1, second.afterFees > 1]])
          [one, two, one && two].forEach((yes, i) => (madeMoney[kind][i] += yes));
      }
    }
    console.log(`  ${name}: ${best.length}, ${best.factor} made 10,000 into ${Math.round(1e4 * best.first)} after fees, then into ${Math.round(1e4 * best.second)}; picked blind ${Math.round(1e4 * blind)}`);
    console.log(`    both years after fees, by multiplier: ${byFactor.join(", ")}`);
    console.log(`    both years after fees, by length: ${byLength.join(", ")}`);
    for (const [kind, [one, two, both]] of Object.entries(madeMoney)) console.log(`    made money, ${kind}: ${one} settings in the first year, ${two} in the second, ${both} in both`);
  }
}
