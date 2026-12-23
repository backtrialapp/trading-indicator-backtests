// The same test worked out a second time, on its own and one candle at a time, so a mistake in one program
// would show up as a difference. Put eurofxref-hist.csv and eth-btc-5-minutes.csv in this folder
// (bollinger_settings.py says where they come from) and run: node check.mjs
import { existsSync, readFileSync } from "node:fs";

const FEE = 0.001; // on every order, where fees are counted
const POPULAR = [[10, 1.9], [20, 2], [50, 2.1], [10, 1.5], [20, 1], [20, 2.5], [20, 3]];

/** How many standard deviations each price is away from the average of the last `length` prices, candle by candle. */
function distances(prices, length) {
  const away = new Float64Array(prices.length);
  for (let i = length - 1; i < prices.length; i++) {
    let sum = 0;
    for (let k = i - length + 1; k <= i; k++) sum += prices[k];
    const middle = sum / length;
    let squares = 0;
    for (let k = i - length + 1; k <= i; k++) squares += (prices[k] - middle) ** 2;
    const spread = Math.sqrt(squares / length);
    // no bands around prices that stood still, and a price exactly on a band is inside, whatever its last digits say
    if (spread > 1e-9 * middle) away[i] = Math.round((1e6 * (prices[i] - middle)) / spread) / 1e6;
  }
  return away;
}

/** Walk through the prices once. A signal on one candle is traded on the next. */
function walk(prices, away, width, way, start, end) {
  let held = 0, order = 0, paid = 0, balance = 1, trades = 0, won = 0, inside = 0;
  let wasLow = false, wasHigh = false;
  for (let i = 0; i < end; i++) {
    const price = prices[i];
    if (order) {
      if (held) {
        const result = held * (price / paid - 1);
        balance *= 1 + result;
        trades += 1;
        if (result > 0) won += 1;
      }
      [held, paid, order] = [order, price, 0];
    }
    const isLow = away[i] < -width, isHigh = away[i] > width;
    if (i >= start) {
      if (!isLow && !isHigh) inside += 1;
      if (i + 1 < end) {
        const buy = way === "go on" ? isHigh && !wasHigh : wasLow && !isLow;
        const sell = way === "go on" ? isLow && !wasLow : wasHigh && !isHigh;
        // from below one band to above the other in a single candle: the sell signal counts
        if (buy && held !== 1) order = 1;
        if (sell) order = held === -1 ? 0 : -1;
      }
    }
    [wasLow, wasHigh] = [isLow, isHigh];
  }
  if (held) balance *= 1 + held * (prices[end - 1] / paid - 1);
  // a trade is one order in and one out
  const afterFees = balance * (1 - FEE) ** (2 * (trades + (held ? 1 : 0)));
  return { balance, afterFees, trades, won, inside: inside / (end - start) };
}

function read(file, wanted = () => true) {
  const [head, ...lines] = readFileSync(file, "utf8").trim().split("\n");
  const columns = head.trim().split(",");
  return lines.map((line) => Object.fromEntries(line.split(",").map((cell, i) => [columns[i], cell]))).filter(wanted);
}

const days = read("eurofxref-hist.csv", (day) => day.Date >= "1999-01-01" && day.Date <= "2026-10-31").reverse();
const euro = (day, currency) => (currency === "EUR" ? 1 : Number(day[currency]));
const groups = {
  "Currencies, daily": ["EUR/USD", "GBP/USD", "USD/JPY", "USD/CHF", "AUD/USD", "USD/CAD", "NZD/USD"].map((name) => {
    const [bought, paidWith] = name.split("/");
    return { name, prices: Float64Array.from(days, (day) => euro(day, paidWith) / euro(day, bought)), divide: days.findIndex((day) => day.Date >= "2013-01-01") };
  }),
};
if (existsSync("eth-btc-5-minutes.csv")) {
  const rows = read("eth-btc-5-minutes.csv");
  for (const minutes of [60, 15, 5]) {
    const every = rows.filter((_, i) => i % (minutes / 5) === 0);
    const divide = every.findIndex((row) => row.time >= "2025-10-01");
    groups[`Coins, ${minutes} minutes`] = ["eth", "btc"].map((name) => ({ name, prices: Float64Array.from(every, (row) => Number(row[name])), divide }));
  }
}

for (const [group, markets] of Object.entries(groups)) {
  console.log(`\n${group}`);
  for (const [length, width] of POPULAR) {
    const lines = markets.map(({ prices }) => distances(prices, length));
    for (const way of ["turn back", "go on"]) {
      const all = markets.map(({ prices }, i) => walk(prices, lines[i], width, way, 200, prices.length));
      const [trades, won] = ["trades", "won"].map((what) => all.reduce((sum, one) => sum + one[what], 0));
      const inside = all.reduce((sum, one) => sum + one.inside, 0) / all.length;
      console.log(`  ${length}, ${width} ${way}: ${trades} trades, ${((100 * won) / trades).toFixed(1)}% won, ${(100 * inside).toFixed(1)}% of prices inside`);
    }
  }
  for (const { name, prices, divide } of markets) {
    const best = {}, madeMoney = {};
    for (let length = 5; length <= 100; length++) {
      const lines = distances(prices, length);
      for (let step = 10; step <= 30; step++)
        for (const way of ["turn back", "go on"]) {
          const first = walk(prices, lines, step / 10, way, 200, divide), second = walk(prices, lines, step / 10, way, divide, prices.length);
          if (first.balance > (best[way]?.balance ?? 0)) best[way] = { balance: first.balance, after: second.balance, length, width: step / 10 };
          for (const [kind, one, two] of [["before fees", first.balance > 1, second.balance > 1], ["after fees", first.afterFees > 1, second.afterFees > 1]]) {
            const count = (madeMoney[`${way}, ${kind}`] ??= [0, 0, 0]);
            [one, two, one && two].forEach((yes, i) => (count[i] += yes));
          }
        }
    }
    for (const [way, one] of Object.entries(best)) console.log(`  ${name}, ${way}: ${one.length}, ${one.width} made 10,000 into ${Math.round(1e4 * one.balance)}, then into ${Math.round(1e4 * one.after)}`);
    for (const [kind, [one, two, both]] of Object.entries(madeMoney)) console.log(`    made money, ${kind}: ${one} settings in the first part, ${two} in the second, ${both} in both`);
  }
}
