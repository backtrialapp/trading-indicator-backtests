// The same test worked out a second time, on its own and one trade at a time, so a mistake in one
// program would show up as a difference. Then the win rates when prices are nothing but chance.
// Put eurofxref-hist.csv and eth-btc-5-minutes.csv in this folder (ema_settings.py says where they come from)
// and run: node check.mjs
import { existsSync, readFileSync } from "node:fs";

const FEE = 0.001; // on every order, where fees are counted
const POPULAR = [[5, 13], [9, 15], [8, 21], [9, 21], [12, 26], [20, 50], [50, 200]];
const MARKETS = {
  "EUR/USD": (r) => r.USD,
  "GBP/USD": (r) => r.USD / r.GBP,
  "USD/JPY": (r) => r.JPY / r.USD,
  "USD/CHF": (r) => r.CHF / r.USD,
  "AUD/USD": (r) => r.USD / r.AUD,
  "USD/CAD": (r) => r.CAD / r.USD,
  "NZD/USD": (r) => r.USD / r.NZD,
};

/** Walk through the prices once. A cross on one candle is traded on the next. */
function walk(prices, fastLength, slowLength, start, end) {
  let fast = prices[0], slow = prices[0], side = 0, order = 0;
  let held = 0, paid = 0, balance = 1, trades = 0, won = 0;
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
    fast += (2 / (fastLength + 1)) * (price - fast);
    slow += (2 / (slowLength + 1)) * (price - slow);
    const now = Math.sign(fast - slow);
    if (now !== side && i >= start && i + 1 < end) order = now;
    side = now;
  }
  if (held) balance *= 1 + held * (prices[end - 1] / paid - 1);
  // a trade is one order in and one out
  const afterFees = balance * (1 - FEE) ** (2 * (trades + (held ? 1 : 0)));
  return { balance, afterFees, trades, won };
}

const [head, ...lines] = readFileSync("eurofxref-hist.csv", "utf8").trim().split("\n");
const columns = head.split(",");
const days = lines
  .map((line) => Object.fromEntries(line.split(",").map((cell, i) => [columns[i], i ? Number(cell) : cell])))
  .filter((day) => day.Date >= "1999-01-01" && day.Date <= "2026-10-31")
  .reverse();
const divide = days.findIndex((day) => day.Date >= "2013-01-01");

const pairs = [];
for (let fast = 3; fast <= 60; fast++)
  for (let slow = 4; slow <= 200; slow += slow < 60 ? 1 : 5) if (slow > fast) pairs.push([fast, slow]);

console.log(`${days.length} days, ${pairs.length} pairs of averages`);
const total = POPULAR.map(() => ({ trades: 0, won: 0 }));
for (const [market, rate] of Object.entries(MARKETS)) {
  const prices = days.map(rate);
  const before = pairs.map(([fast, slow]) => walk(prices, fast, slow, 200, divide).balance);
  const best = before.indexOf(Math.max(...before));
  const after = walk(prices, ...pairs[best], divide, prices.length).balance;
  console.log(`${market}: ${pairs[best].join("/")} made 10,000 into ${Math.round(1e4 * before[best])}, then into ${Math.round(1e4 * after)}`);
  POPULAR.forEach(([fast, slow], i) => {
    const { trades, won } = walk(prices, fast, slow, 200, prices.length);
    total[i].trades += trades;
    total[i].won += won;
  });
}

if (existsSync("eth-btc-5-minutes.csv")) {
  const [head, ...lines] = readFileSync("eth-btc-5-minutes.csv", "utf8").trim().split("\n");
  const rows = lines.map((line) => line.split(","));
  for (const minutes of [5, 15, 60]) {
    const every = rows.filter((_, i) => i % (minutes / 5) === 0);
    const yearTwo = every.findIndex((row) => row[0] >= "2025-10-01");
    const coins = ["eth", "btc"].map((name) => [name, Float64Array.from(every, (row) => Number(row[head.split(",").indexOf(name)]))]);
    console.log(`\nEther and Bitcoin on a ${minutes}-minute chart`);
    for (const [fast, slow] of POPULAR) {
      const [eth, btc] = coins.map(([, prices]) => walk(prices, fast, slow, 200, prices.length));
      const trades = eth.trades + btc.trades;
      console.log(`${fast} and ${slow}: ${trades} trades, ${((100 * (eth.won + btc.won)) / trades).toFixed(1)}% won`);
    }
    for (const [name, prices] of coins) {
      const both = pairs.map(([fast, slow]) => [walk(prices, fast, slow, 200, yearTwo), walk(prices, fast, slow, yearTwo, prices.length)]);
      const best = both.reduce((top, now, i) => (now[0].balance > both[top][0].balance ? i : top), 0);
      console.log(`${name}: ${pairs[best].join("/")} made 10,000 into ${Math.round(1e4 * both[best][0].balance)}, then into ${Math.round(1e4 * both[best][1].balance)}`);
      for (const kind of ["balance", "afterFees"]) {
        const [first, second] = [0, 1].map((year) => both.map((one) => one[year][kind] > 1));
        const count = (list) => list.filter(Boolean).length;
        console.log(`  made money ${kind === "balance" ? "before" : "after"} fees: ${count(first)} pairs in the first year, ${count(second)} in the second, ${count(first.map((yes, i) => yes && second[i]))} in both`);
      }
    }
  }
}

// Four million candles of pure chance. The same start always gives the same prices.
let state = 21;
const random = () => {
  state = (state + 0x6d2b79f5) | 0;
  let t = Math.imul(state ^ (state >>> 15), 1 | state);
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
  return ((t ^ (t >>> 14)) >>> 0) / 2 ** 32;
};
const chance = new Float64Array(4_000_000);
for (let i = 0, price = 0; i < chance.length; i++) {
  price += 0.004 * Math.sqrt(-2 * Math.log(1 - random())) * Math.cos(2 * Math.PI * random());
  chance[i] = Math.exp(price);
}

console.log("\nWinners on real exchange rates, and when prices are pure chance");
POPULAR.forEach(([fast, slow], i) => {
  const luck = walk(chance, fast, slow, 2000, chance.length);
  const share = ({ won, trades }) => `${((100 * won) / trades).toFixed(1)}% of ${trades.toLocaleString("en-US")}`;
  console.log(`${fast} and ${slow}: ${share(total[i])} trades, chance ${share(luck)}, ${((1000 * luck.trades) / (chance.length - 2000)).toFixed(1)} crosses per 1,000 candles`);
});
