// The same test worked out a second time, on its own and one setting at a time, so a mistake in one program
// would show up as a difference. Put eurofxref-hist.csv and eth-btc-5-minutes.csv in this folder
// (macd_settings.py says where they come from) and run: node check.mjs
import { existsSync, readFileSync } from "node:fs";

const FEE = 0.001; // on every order, where fees are counted
const POPULAR = [[12, 26, 9], [8, 17, 9], [8, 17, 5], [5, 13, 3], [5, 35, 5], [3, 10, 16], [24, 52, 18]];

/** Walk through the prices once. A crossing on one candle is traded on the next. */
function walk(prices, [fast, slow, signal], start, end) {
  const [a, b, c] = [2 / (fast + 1), 2 / (slow + 1), 2 / (signal + 1)];
  let quick = prices[0], calm = prices[0], trigger = 0, above = false, held = 0, order = 0, paid = 0;
  let balance = 1, trades = 0, won = 0;
  for (let i = 0; i < end; i++) {
    const price = prices[i];
    if (order) {
      if (held) {
        const result = held * (price / paid - 1);
        balance *= 1 + result;
        trades += 1;
        if (result > 0) won += 1;
      }
      held = order;
      paid = price;
      order = 0;
    }
    quick += a * (price - quick);
    calm += b * (price - calm);
    const line = quick - calm;
    trigger += c * (line - trigger);
    const now = line > trigger;
    if (now !== above && i >= start && i + 1 < end) order = now ? 1 : -1;
    above = now;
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

const settings = [];
for (let fast = 3; fast <= 24; fast++)
  for (let slow = Math.max(10, fast + 1); slow <= 60; slow++) for (let signal = 3; signal <= 20; signal++) settings.push([fast, slow, signal]);

console.log("How large a share of the settings made money on the currencies in each stretch of years, before and after fees");
for (const [first, last] of [[2000, 2005], [2005, 2010], [2010, 2015], [2015, 2020], [2020, 2027]]) {
  const [start, end] = [first, last].map((year) => (days.findIndex((day) => day.Date >= `${year}-01-01`) + days.length + 1) % (days.length + 1));
  const all = groups["Currencies, daily"].flatMap(({ prices }) => settings.map((setting) => walk(prices, setting, start, end)));
  const share = (kind) => `${((100 * all.filter((one) => one[kind] > 1).length) / all.length).toFixed(1)}%`;
  console.log(`  ${first} to ${last - 1}: ${share("balance")}, ${share("afterFees")}`);
}

for (const [group, markets] of Object.entries(groups)) {
  console.log(`\n${group}`);
  for (const setting of POPULAR) {
    const all = markets.map(({ prices }) => walk(prices, setting, 200, prices.length));
    // walk() counts finished trades only, like the other program
    const [trades, won] = ["trades", "won"].map((what) => all.reduce((sum, one) => sum + one[what], 0));
    console.log(`  ${setting.join("/")}: ${trades} trades, ${((100 * won) / trades).toFixed(1)}% won`);
  }
  for (const { name, prices, divide } of markets) {
    let best = { balance: 0 };
    const madeMoney = { "before fees": [0, 0, 0], "after fees": [0, 0, 0] };
    for (const setting of settings) {
      const first = walk(prices, setting, 200, divide);
      // the averages are worked out from the first candle, but nothing is traded before the dividing line
      const second = walk(prices, setting, divide, prices.length);
      if (first.balance > best.balance) best = { balance: first.balance, after: second.balance, setting };
      for (const [kind, one, two] of [["before fees", first.balance > 1, second.balance > 1], ["after fees", first.afterFees > 1, second.afterFees > 1]])
        [one, two, one && two].forEach((yes, i) => (madeMoney[kind][i] += yes));
    }
    console.log(`  ${name}: ${best.setting.join("/")} made 10,000 into ${Math.round(1e4 * best.balance)}, then into ${Math.round(1e4 * best.after)}`);
    for (const [kind, [one, two, both]] of Object.entries(madeMoney)) console.log(`    made money ${kind}: ${one} settings in the first part, ${two} in the second, ${both} in both`);
  }
}
