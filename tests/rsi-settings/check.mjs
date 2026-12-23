// The same test worked out a second time, on its own and one candle at a time, so a mistake in one program
// would show up as a difference. Put eurofxref-hist.csv and eth-btc-5-minutes.csv in this folder
// (rsi_settings.py says where they come from) and run: node check.mjs
import { existsSync, readFileSync } from "node:fs";

const FEE = 0.001; // on every order, where fees are counted
const POPULAR = [[2, 10], [7, 20], [9, 25], [9, 30], [14, 20], [14, 30], [21, 30], [21, 35]];

/** Walk through the prices once. A signal on one candle is traded on the next. */
function walk(prices, length, lower, start, end) {
  let up = 0, down = 0, before = 50, held = 0, order = 0, paid = 0;
  let balance = 1, trades = 0, won = 0;
  for (let i = 1; i < end; i++) {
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
    const move = price - prices[i - 1];
    up += (Math.max(move, 0) - up) / length;
    down += (Math.max(-move, 0) - down) / length;
    const now = up + down ? (100 * up) / (up + down) : 50;
    if (i >= start && i + 1 < end) {
      if (before <= lower && now > lower && held !== 1) order = 1;
      if (before >= 100 - lower && now < 100 - lower && held !== -1) order = -1;
    }
    before = now;
  }
  if (held) balance *= 1 + held * (prices[end - 1] / paid - 1);
  // a trade is one order in and one out
  const afterFees = balance * (1 - FEE) ** (2 * (trades + (held ? 1 : 0)));
  return { balance, afterFees, trades, won };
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
    return { name, prices: days.map((day) => euro(day, paidWith) / euro(day, bought)), divide: days.findIndex((day) => day.Date >= "2013-01-01") };
  }),
};
if (existsSync("eth-btc-5-minutes.csv")) {
  const rows = read("eth-btc-5-minutes.csv");
  for (const minutes of [5, 15, 60]) {
    const every = rows.filter((_, i) => i % (minutes / 5) === 0);
    const divide = every.findIndex((row) => row.time >= "2025-10-01");
    groups[`Coins, ${minutes} minutes`] = ["eth", "btc"].map((name) => ({ name, prices: every.map((row) => Number(row[name])), divide }));
  }
}

for (const [group, markets] of Object.entries(groups)) {
  console.log(`\n${group}`);
  for (const [length, lower] of POPULAR) {
    const all = markets.map(({ prices }) => walk(prices, length, lower, 200, prices.length));
    const [trades, won] = ["trades", "won"].map((what) => all.reduce((sum, one) => sum + one[what], 0));
    console.log(`  ${length} with ${lower}/${100 - lower}: ${trades} trades, ${((100 * won) / trades).toFixed(1)}% won`);
  }
  for (const { name, prices, divide } of markets) {
    let best = { balance: 0 };
    const madeMoney = { "before fees": [0, 0, 0], "after fees": [0, 0, 0] };
    for (let length = 2; length <= 50; length++)
      for (let lower = 5; lower <= 45; lower++) {
        const first = walk(prices, length, lower, 200, divide);
        // RSI is worked out from the first candle, but nothing is traded before the dividing line
        const second = walk(prices, length, lower, divide, prices.length);
        if (first.balance > best.balance) best = { balance: first.balance, after: second.balance, length, lower };
        for (const [kind, one, two] of [["before fees", first.balance > 1, second.balance > 1], ["after fees", first.afterFees > 1, second.afterFees > 1]])
          [one, two, one && two].forEach((yes, i) => (madeMoney[kind][i] += yes));
      }
    console.log(`  ${name}: ${best.length} with ${best.lower}/${100 - best.lower} made 10,000 into ${Math.round(1e4 * best.balance)}, then into ${Math.round(1e4 * best.after)}`);
    for (const [kind, [one, two, both]] of Object.entries(madeMoney)) console.log(`    made money ${kind}: ${one} settings in the first part, ${two} in the second, ${both} in both`);
  }
}
