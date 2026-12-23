// The right answer for test 1 again, written separately and built the other way round:
// first which candles hold a trade, then the money. Run it with: node right_answer.mjs [fee]
import { readFileSync } from "node:fs";

const fee = Number(process.argv[2] ?? 0.001);
const [, ...lines] = readFileSync("prices.csv", "utf8").trim().split("\n");
const candles = lines.map((line) => {
  const [, open, , , close] = line.split(",");
  return { open: Number(open), close: Number(close) };
});

// An average that starts at the first close is a weighted sum of every close so far.
function average(length, at) {
  const weight = 2 / (length + 1);
  let sum = candles[0].close * (1 - weight) ** at;
  for (let i = 1; i <= at; i++) sum += weight * (1 - weight) ** (at - i) * candles[i].close;
  return sum;
}
const side = candles.map((_, i) => Math.sign(average(9, i) - average(21, i)));

const trades = [];
for (let i = 1; i < candles.length - 1; i++) {
  const last = trades.at(-1);
  const open = last && last.sold === undefined;
  if (!open && side[i] > 0 && side[i - 1] <= 0) trades.push({ from: i + 1, bought: candles[i + 1].open });
  if (open && side[i] < 0 && side[i - 1] >= 0) Object.assign(last, { to: i + 1, sold: candles[i + 1].open });
}
if (trades.at(-1).sold === undefined) Object.assign(trades.at(-1), { to: candles.length, sold: candles.at(-1).close });

const growth = trades.map((t) => (t.sold / t.bought) * (1 - fee) ** 2);
const after = (count) => growth.slice(0, count).reduce((money, g) => money * g, 10_000);

// What the account is worth at every close.
let peak = 10_000;
let fall = 0;
candles.forEach(({ close }, i) => {
  const done = trades.filter((t) => t.to <= i).length;
  const now = trades.find((t) => t.from <= i && i < t.to);
  const value = now ? (after(done) * (1 - fee) * close) / now.bought : after(done);
  peak = Math.max(peak, value);
  fall = Math.max(fall, 1 - value / peak);
});

const wins = growth.filter((g) => g > 1).length;
console.log({
  trades: trades.length,
  win_rate_pct: Number(((100 * wins) / trades.length).toFixed(2)),
  final_balance: Number(after(trades.length).toFixed(2)),
  max_drawdown_pct: Number((100 * fall).toFixed(2)),
});
