// Are DCA bots (martingale bots) profitable? Three bots started on every day of two years, 600 settings,
// the same bots with borrowed money or with their orders moved a little, the old "double after a loss", and most of it once
// more on prices that move by pure chance.
//
// Needs Node 20 or newer, and two free files in the same folder:
//   bitcoin-5-minute.csv   from https://backtrial.com/tests/prices/bitcoin-5-minute.csv
//   ether-5-minute.csv     from https://backtrial.com/tests/prices/ether-5-minute.csv
//
//   node dca-bots.mjs
//
// The bot      buys at once. If the price falls by the first step below that first price, it buys again, and so on, each
//              step and each order larger by its multiplier. It sells everything when the whole deal is up by the target
//              after fees, and buys again at the next candle's opening price. No stop: when all orders are used, it waits.
// Its money    is what all orders of one deal cost together. Profits are put aside and not used for larger orders.
// Fees         0.1% on every order.
// One candle   that reaches a lower order and the target: the lower order counts first, and the deal can't end in it.
// Result       profits put aside, plus the open deal at today's price, less the fee for selling it.
// Holding      the same money put into the coin on the same day, with a fee for buying and one for selling.
// Same bots    the lines called "same bots" follow only bots that have a whole year ahead of them, at every length.
// Weekly       the money in 52 equal parts, one bought every seven days. That is what DCA means outside of these bots.
// Chance       two years in which every five minutes are as restless as they really were, but the direction is drawn anew,
//              and the price goes nowhere on average. Both coins get the same draws, so that they move together.
//
// Our prices trail the market a little (they come from two pools on the Ethereum blockchain), so every high above its
// candle's opening price is moved up and every low below it down, by 0.05% for Ether and 0.025% for Bitcoin.
//
// In the crash of 10 October 2025 those pools were too low: Bitcoin at 98,967, when CoinGecko gives 104,782 and
// others report lows from 102,000 to 110,000. So no price of that hour and a quarter counts as lower than 104,782 for Bitcoin and 3,436
// for Ether. For one of the bots this decides the whole year; crash.csv and
// crash-moved.csv have the results with other lows.
//
// Takes about ten minutes; CORES=8 before the command uses eight processor cores instead of four. Writes bots.csv, chance.csv,
// weather.csv, weekly.csv, deals.csv, borrowed.csv, settings.csv,
// doubling.csv, crash.csv, crash-moved.csv, variants.csv and example.csv.
import { readFileSync, writeFileSync } from "node:fs";
import { Worker, isMainThread, parentPort, workerData } from "node:worker_threads";

// The third number is the lowest price we let count in the crash of 10 October 2025, 21:00 to 22:15 UTC. See the note above.
const COINS = { Bitcoin: ["bitcoin", 0.00025, 104_782], Ether: ["ether", 0.0005, 3_436] };
const LOWS = { Bitcoin: [102_000, 103_000, 104_782, 107_000], Ether: [3_350, 3_436, 3_600] };
const CRASH = ["2025-10-10 21:00", "2025-10-10 22:15"];
export const BOTS = {
  "3Commas preset": { step: 0.01, wider: 4, second: 1, larger: 1.7, orders: 3, target: 0.01 }, // help.3commas.io, "Classic trading"
  // The table on blockresearch.ai/blog/dca-bot, order by order. Its rule (first step 1.8%, each 1.2 times as wide) gives
  // slightly other prices for the last orders; variants.csv has both.
  "Block Research": { below: [0, 0.018, 0.039, 0.064, 0.094, 0.13, 0.173, 0.224], money: [50, 75, 112, 168, 252, 378, 567, 850], target: 0.015 },
  "Plain doubling": { step: 0.02, wider: 1, second: 2, larger: 2, orders: 5, target: 0.02 }, // ours: every order is twice the one before
};
const FEE = 0.001, DAY = 288, DAYS = 730, LENGTHS = [30, 90, 180, 365], BORROWED = [2, 3, 5, 10];
const HISTORIES = 200; // made-up histories of two years for each coin
const HALF = 365;

function read(coin, lowest = COINS[coin][2], trail = COINS[coin][1]) {
  const [file] = COINS[coin], rows = readFileSync(`${file}-5-minute.csv`, "utf8").trim().split("\n").slice(1);
  const c = { open: new Float64Array(rows.length), high: new Float64Array(rows.length), low: new Float64Array(rows.length), close: new Float64Array(rows.length) };
  rows.forEach((row, i) => {
    const [time, ...four] = row.split(","), least = time >= CRASH[0] && time < CRASH[1] ? lowest : 0;
    const [open, high, low, close] = four.map((one) => Math.max(one, least));
    c.open[i] = open, c.close[i] = close, c.high[i] = high > open ? high * (1 + trail) : high, c.low[i] = low < open ? low * (1 - trail) : low;
  });
  return c;
}

function random(seed) { // mulberry32
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Two years in which every step is pure chance. Each candle is as restless as the real one of the same moment (its usual
 *  move is the size of the real move), but whether it goes up or down, and how far, is drawn anew. The high and the low are
 *  drawn the way a price that moves without jumps reaches them. On average the price goes nowhere. */
function madeUp(real, seed) {
  const next = random(seed), n = real.open.length, c = { open: new Float64Array(n), high: new Float64Array(n), low: new Float64Array(n), close: new Float64Array(n) };
  let price = 1000;
  for (let i = 0; i < n; i++) {
    const size = Math.abs(Math.log(real.close[i] / real.open[i])), spread = 2 * size * size;
    const move = size * Math.sqrt(-2 * Math.log(1 - next())) * Math.cos(2 * Math.PI * next()) - (size * size) / 2;
    const up = (move + Math.sqrt(move * move - spread * Math.log(1 - next()))) / 2, down = (move - Math.sqrt(move * move - spread * Math.log(1 - next()))) / 2;
    c.open[i] = price, c.high[i] = price * Math.exp(up), c.low[i] = price * Math.exp(down);
    c.close[i] = price *= Math.exp(move);
  }
  return c;
}

/** The orders of one deal, the first one and `orders` more, the second one `second` times as large as the first: how far below the first price each one waits, and its size. All sizes together are 1. */
function ladder({ step, wider, second, larger, orders, below: given, money }) {
  if (given) return { below: given, size: money.map((one) => one / money.reduce((a, b) => a + b)) };
  const below = [0], size = [1];
  for (let i = 0, gap = step, down = 0, much = second; i < orders; i++, gap *= wider, much *= larger) below.push((down += gap)), size.push(much);
  const all = size.reduce((a, b) => a + b);
  return { below, size: size.map((one) => one / all) };
}

/** One bot from one day on. `seen(day, value, used, all)` is told at the end of each of its days how it stands.
 *  `fee` on every order; `times` is how many times its own money the orders cost together. */
function run(c, bot, from, days, { fee = FEE, times = 1, seen, closed } = {}) {
  const { below, size } = bot.ladder ??= ladder(bot), last = size.length, { open, high, low, close } = c;
  let aside = 0, coins = 0, cost = 0, filled = 0, first = 0, sell = 0, next = 0, bust = 0, began = 0, both = 0;
  for (let day = 0, i = from * DAY; day < days; day++) {
    let used = 0;
    for (const end = i + DAY; i < end; i++) {
      if (!filled) first = open[i], began = i;
      let bought = false;
      while (filled < last && (!filled || low[i] <= next)) {
        const price = first * (1 - below[filled]), money = size[filled] * times;
        coins += (money * (1 - fee)) / price, cost += money, filled++, bought = filled > 1 || bought;
        next = filled < last ? first * (1 - below[filled]) : 0;
        sell = (cost * (1 + bot.target)) / (coins * (1 - fee));
        bust = (cost - 1 - aside) / (coins * (1 - fee));
      }
      if (low[i] <= bust) return { bust: day + (i % DAY) / DAY, aside };
      if (high[i] >= sell) {
        if (bought) both++;
        else { aside += cost * bot.target; closed?.(began, i, filled); coins = cost = filled = 0; }
      }
      used += cost;
    }
    const value = aside + coins * close[i - 1] * (1 - fee) - cost;
    seen?.(day, value, used / DAY, filled === last, aside);
  }
  return { aside, both, open: filled, since: filled ? ((from + days) * DAY - began) / DAY : 0 };
}

/** One start day: result of the bot, of holding, and the bot's average share in the coin, at the end of each length. */
function fresh(c, bot, from, fee = FEE) {
  const out = [], most = Math.min(365, DAYS - from);
  let used = 0;
  run(c, bot, from, most, { fee, seen(day, value, share) {
    used += share;
    if (LENGTHS.includes(day + 1)) {
      const hold = (c.close[(from + day + 1) * DAY - 1] / c.open[from * DAY]) * (1 - fee) ** 2 - 1, average = used / (day + 1);
      out.push([value, hold, average]);
    }
  } });
  return out; // one row for each length that fits before the prices end
}

/** Averages over a set of start days. `year`: only bots with a whole year ahead of them. */
function gather(c, bot, every, fee, from = 0, to = DAYS, year = false) {
  const sums = LENGTHS.map(() => [0, 0, 0, 0, 0, 0, Infinity]);
  for (let start = from; start < to && !(year && start + 365 > to); start += every) {
    fresh(c, bot, start, fee).forEach(([value, hold, share], i) => {
      if (start + LENGTHS[i] > to) return;
      const s = sums[i];
      s[0]++, s[1] += value > 0, s[2] += value, s[3] += hold, s[4] += hold > 0, s[5] += share, s[6] = Math.min(s[6], value);
    });
  }
  return sums.map(([n, won, value, hold, held, share, worst]) => (n ? { bots: n, in_profit: won / n, result: value / n, holding: hold / n, holding_in_profit: held / n, share_used: share / n, worst } : null));
}
const WHEN = { all: [0, DAYS], "first year": [0, HALF], "second year": [HALF, DAYS], "same bots": [0, DAYS, true] };

/** Buying for the same amount every seven days, 52 times. */
function weekly(c) {
  const results = [];
  for (let start = 0; start + 365 <= DAYS; start++) {
    let coins = 0;
    for (let week = 0; week < 52; week++) coins += (1 - FEE) / 52 / c.open[(start + 7 * week) * DAY];
    results.push(coins * c.close[(start + 365) * DAY - 1] * (1 - FEE) - 1);
  }
  return results;
}

/** The same bots after small changes: only bots with a whole year, after that year. */
function variants(coin) {
  const c = read(coin), rows = [], add = (bot, change, one, prices = c, to = DAYS) => {
    const { bots, in_profit, result } = gather(prices, { ...one, ladder: undefined }, 1, FEE, 0, to, true)[3];
    rows.push({ bot, change, bots, in_profit, result });
  };
  const half = Object.fromEntries(Object.entries(c).map(([key, list]) => [key, list.subarray(DAY / 2)])), raw = read(coin, COINS[coin][2], 0);
  for (const [name, bot] of Object.entries(BOTS)) {
    for (let k = 90; k <= 110; k++) {
      const { below, size } = ladder(bot);
      add(name, `every order at ${k}% of its distance`, { below: below.map((one) => (one * k) / 100), money: size, target: bot.target });
    }
    add(name, "started at noon", bot, half, DAYS - 1);
    add(name, "prices as the pools gave them", bot, raw);
  }
  add("3Commas preset", "steps multiplied by 1.04 instead of 4", { ...BOTS["3Commas preset"], wider: 1.04 });
  const rule = { step: 0.018, wider: 1.2, second: 1.5, larger: 1.5, target: 0.015 };
  add("Block Research", "order prices by its rule", { ...rule, orders: 7 });
  add("Block Research", "order prices by its rule and one order more", { ...rule, orders: 8 });
  return rows;
}

/** The Block Research bot with its orders moved, and with other lows in the crash of 10 October 2025: after a year. */
function moved(coin) {
  const { below, money, target } = BOTS["Block Research"], rule = { step: 0.018, wider: 1.2, second: 1.5, larger: 1.5, orders: 7, target };
  const bots = [["order prices by its rule", rule], ...Array.from({ length: 21 }, (_, i) => [`every order at ${90 + i}% of its distance`, { below: below.map((one) => (one * (90 + i)) / 100), money, target }])];
  return LOWS[coin].flatMap((lowest) => {
    const c = read(coin, lowest);
    return bots.map(([change, bot]) => {
      const { in_profit, result } = gather(c, { ...bot }, 1, FEE, 0, DAYS, true)[3];
      return { coin, lowest, change, in_profit, result };
    });
  });
}

/** Every bot of 90 days and of a year next to what the coin did in the same days. */
function pairs(c, bot) {
  const out = { 90: [], 365: [] };
  for (let start = 0; start < DAYS; start++) fresh(c, bot, start).forEach(([value, hold], i) => out[LENGTHS[i]]?.push([value, hold]));
  return out;
}

/** Doubling after each loss. Stop and target are equally far away. The first bet risks 1% of the account; after a win it
 *  starts again with 1% of the first account. It ends when the account has doubled, or can't pay for the next bet. */
function doubling(c, from, gap, way, fee) {
  const n = c.open.length;
  let account = 1, risk = 0.01, i = from * DAY, trades = 0, longest = 0, row = 0;
  while (i < n) {
    const entry = c.open[i], stop = entry * (1 - way * gap), aim = entry * (1 + way * gap);
    let won = null;
    for (; i < n && won === null; i++) {
      if (way > 0 ? c.low[i] <= stop : c.high[i] >= stop) won = false;
      else if (way > 0 ? c.high[i] >= aim : c.low[i] <= aim) won = true;
    }
    if (won === null) break;
    trades++;
    const size = risk / gap;
    account += (won ? risk : -risk) - size * fee * (2 + (won ? way * gap : -way * gap));
    row = won ? 0 : row + 1, longest = Math.max(longest, row);
    risk = won ? 0.01 : risk * 2;
    if (account >= 2 - CRUMB) return { end: "doubled", trades, days: i / DAY - from, longest };
    if (account < risk - CRUMB) return { end: "broke", trades, days: i / DAY - from, longest };
  }
  return { end: "open", trades, days: DAYS - from, longest };
}
const GAPS = [0.01, 0.02, 0.03], CRUMB = 1e-9; // an account that holds exactly the next bet can pay it

export const SETTINGS = [];
for (const step of [0.005, 0.01, 0.02, 0.03, 0.05]) for (const wider of [1, 1.5, 2]) for (const larger of [1, 1.5, 2]) for (const orders of [3, 5, 8, 12]) for (const target of [0.005, 0.01, 0.02, 0.03, 0.05]) {
  const bot = { step, wider, second: 1, larger, orders, target };
  if (ladder(bot).below.at(-1) < 0.9) SETTINGS.push(bot);
}

// ---------------------------------------------------------------- work that is shared out among the processor's cores
const JOBS = {
  bots: ({ coin }) => Object.values(BOTS).map((bot) => [FEE, 0].map((fee) => Object.values(WHEN).map((when) => gather(read(coin), bot, 1, fee, ...when)))),
  weekly: ({ coin }) => weekly(read(coin)),
  variants: ({ coin }) => variants(coin),
  moved: ({ coin }) => moved(coin),
  crash: ({ coin }) => LOWS[coin].map((low) => Object.values(BOTS).map((bot) => [gather(read(coin, low), bot, 1, FEE), borrowed(read(coin, low), bot, 3, 1)])),
  weather: ({ coin }) => Object.values(BOTS).map((bot) => pairs(read(coin), bot)),
  settings: ({ coin, part, parts }) => {
    const c = read(coin);
    return SETTINGS.map((bot, i) => (i % parts === part ? [[0, HALF], [HALF, DAYS]].map(([a, b]) => gather90(c, bot, a, b)) : null));
  },
  chance: ({ coin, seeds }) => {
    const real = read(coin);
    return seeds.map((seed) => {
      const c = madeUp(real, seed);
      const bots = Object.values(BOTS).map((bot) => [gather(c, bot, 7, FEE), gather(c, bot, 7, 0), gather(c, bot, 7, FEE, 0, DAYS, true)]);
      const debt = Object.values(BOTS).map((bot) => BORROWED.map((times) => borrowed(c, bot, times, 7)));
      const twice = GAPS.map((gap) => [FEE, 0].map((fee) => [1, -1].map((way) => doubled(c, gap, way, fee, 7))));
      return { bots, debt, twice };
    });
  },
};
function gather90(c, bot, from, to) {
  let n = 0, total = 0, won = 0, worst = Infinity;
  for (let start = from; start + 90 <= to; start += 5) {
    let value = 0;
    run(c, bot, start, 90, { seen: (day, now) => (value = now) });
    n++, total += value, won += value > 0, worst = Math.min(worst, value);
  }
  return { bots: n, result: total / n, in_profit: won / n, worst };
}
function borrowed(c, bot, times, every) {
  let n = 0, gone = 0, within = 0, months = 0;
  for (let start = 0; start + 365 <= DAYS; start += every) {
    const { bust } = run(c, bot, start, 365, { times });
    n++, gone += bust !== undefined, within += bust < 90;
  }
  return { bots: n, gone_in_90_days: within / n, gone_in_a_year: gone / n };
}
function doubled(c, gap, way, fee, every) {
  const all = [];
  for (let start = 0; start < DAYS; start += every) all.push(doubling(c, start, gap, way, fee));
  const ended = all.filter((one) => one.end !== "open"), days = ended.map((one) => one.days).sort((a, b) => a - b);
  return { starts: all.length, doubled: all.filter((one) => one.end === "doubled").length, broke: all.filter((one) => one.end === "broke").length, middle_days: days[Math.floor(days.length / 2)] ?? null, longest: Math.max(...all.map((one) => one.longest)) };
}

const write = (name, rows) => {
  const heads = Object.keys(rows[0]);
  writeFileSync(name, [heads.join(), ...rows.map((row) => heads.map((key) => (typeof row[key] === "number" && !Number.isInteger(row[key]) ? +row[key].toFixed(6) : row[key] ?? "")).join())].join("\n") + "\n");
};
const average = (list) => list.reduce((a, b) => a + b, 0) / list.length;
const spread = (list) => { const s = [...list].sort((a, b) => a - b); return [s[Math.floor(s.length * 0.025)], s[Math.ceil(s.length * 0.975) - 1]]; };
const pc = (x, d = 1) => (100 * x).toFixed(d) + "%";

async function main() {
  const began = Date.now(), jobs = [];
  for (const coin in COINS) {
    jobs.push({ job: "bots", coin }, { job: "weather", coin }, { job: "crash", coin }, { job: "weekly", coin }, { job: "variants", coin }, { job: "moved", coin });
    for (let part = 0; part < 4; part++) jobs.push({ job: "settings", coin, part, parts: 4 });
    for (let k = 0; k < HISTORIES; k += 20) jobs.push({ job: "chance", coin, seeds: Array.from({ length: 20 }, (_, i) => k + i + 1) });
  }
  const queue = [...jobs];
  await Promise.all(Array.from({ length: Number(process.env.CORES ?? 4) }, async () => {
    for (let one; (one = queue.shift()); )
      one.result = await new Promise((done, fail) => new Worker(new URL(import.meta.url), { workerData: one }).once("message", done).once("error", fail));
  }));
  const of = (job, coin) => jobs.filter((one) => one.job === job && one.coin === coin);
  const names = Object.keys(BOTS), rows = [], luck = [];

  console.log("Bots started on every day, each with 0.1% per order");
  const mix = (a, b) => a && Object.fromEntries(Object.keys(a).map((key) => [key, key === "bots" ? a[key] + b[key] : key === "worst" ? Math.min(a[key], b[key]) : (a[key] + b[key]) / 2]));
  const both = (a, b) => (Array.isArray(a) ? a.map((one, i) => both(one, b[i])) : mix(a, b));
  const results = Object.fromEntries(Object.keys(COINS).map((coin) => [coin, [of("bots", coin)[0].result, of("chance", coin).flatMap((one) => one.result)]]));
  results["Both coins"] = [both(results.Bitcoin[0], results.Ether[0]), results.Bitcoin[1].map((one, i) => ({ bots: both(one.bots, results.Ether[1][i].bots) }))];
  for (const coin in results) {
    const [real, made] = results[coin];
    names.forEach((bot, b) => LENGTHS.forEach((days, l) => {
      Object.keys(WHEN).forEach((when, w) => {
        const now = real[b][0][w][l], free = real[b][1][w][l];
        if (now) rows.push({ coin, bot, days, when, ...now, result_without_fees: free.result, in_profit_without_fees: free.in_profit });
      });
      ["all", "same bots"].forEach((when, w) => {
        const now = real[b][0][w ? 3 : 0][l], each = (key, fee = w ? 2 : 0) => made.map((one) => one.bots[b][fee][l][key]), row = { coin, bot, days, when, histories: made.length };
        // `against_holding`: the bot less the coin, held with the share of the money that the bot had in it on average
        const against = made.map((one) => one.bots[b][w ? 2 : 0][l]).map((one) => one.result - now.share_used * one.holding);
        for (const [key, list] of [...["in_profit", "result"].map((key) => [key, each(key)]), ["against_holding", against]]) {
          const [low, high] = spread(list);
          Object.assign(row, { [key]: average(list), [key + "_low"]: low, [key + "_high"]: high });
        }
        luck.push(w ? row : { ...row, result_without_fees: average(each("result", 1)) });
        const gap = now.result - now.share_used * now.holding, odd = [["in profit", now.in_profit, row.in_profit_low, row.in_profit_high], ["result", now.result, row.result_low, row.result_high], ["against holding", gap, row.against_holding_low, row.against_holding_high]].filter(([, x, low, high]) => x < low || x > high);
        console.log(`  ${coin.padEnd(11)}${bot.padEnd(15)}${String(days).padStart(4)} days, ${when.padEnd(9)}: ${pc(now.in_profit)} of ${now.bots} in profit, result ${pc(now.result, 2)}, worst ${pc(now.worst)}; holding ${pc(now.holding, 2)}, with the bot's share of ${pc(now.share_used)} ${pc(now.share_used * now.holding, 2)}`
          + ` | chance: ${pc(row.in_profit)} in profit (${pc(row.in_profit_low, 0)} to ${pc(row.in_profit_high, 0)}), result ${pc(row.result, 2)} (${pc(row.result_low)} to ${pc(row.result_high)})${w ? "" : `, without fees ${pc(average(each("result", 1)), 2)}`}, against holding ${pc(gap, 2)} vs ${pc(row.against_holding_low)} to ${pc(row.against_holding_high)}${odd.length ? " OUTSIDE: " + odd.map(([name]) => name).join(", ") : ""}`);
      });
    }));
  }
  write("bots.csv", rows), write("chance.csv", luck);

  const buys = Object.keys(COINS).map((coin) => [coin, of("weekly", coin)[0].result]);
  buys.push(["Both coins", buys.flatMap(([, list]) => list)]);
  write("weekly.csv", buys.map(([coin, list]) => ({ coin, starts: list.length, in_profit: list.filter((one) => one > 0).length / list.length, result: average(list), worst: Math.min(...list) })));
  console.log("\nBuying for the same amount every week for a year");
  for (const [coin, list] of buys) console.log(`  ${coin.padEnd(11)}${pc(list.filter((one) => one > 0).length / list.length)} of ${list.length} in profit, result ${pc(average(list))}, worst ${pc(Math.min(...list))}`);

  console.log("\nSmall changes to the bots, after a year");
  const changed = Object.keys(COINS).map((coin) => of("variants", coin)[0].result), small = [];
  changed[0].forEach(({ bot, change }, i) => {
    const [a, b] = changed.map((list) => list[i]);
    small.push({ bot, change, in_profit: (a.in_profit + b.in_profit) / 2, result: (a.result + b.result) / 2, bitcoin_in_profit: a.in_profit, bitcoin_result: a.result, ether_in_profit: b.in_profit, ether_result: b.result });
    const s = small.at(-1);
    console.log(`  ${bot.padEnd(15)}${change.padEnd(42)} ${pc(s.in_profit)} in profit, ${pc(s.result)} (Bitcoin ${pc(a.in_profit)}, ${pc(a.result)}; Ether ${pc(b.in_profit)}, ${pc(b.result)})`);
  });
  write("variants.csv", small);

  console.log("\nThe same bots by what the coin did in the same days");
  const weather = [], EDGES = [["fell by more than 10%", -Infinity, -0.1], ["between", -0.1, 0.1], ["rose by more than 10%", 0.1, Infinity]];
  for (const days of [90, 365]) names.forEach((bot, b) => EDGES.forEach(([coin_did, low, high]) => {
    const here = Object.keys(COINS).flatMap((coin) => of("weather", coin)[0].result[b][days]).filter(([, hold]) => hold >= low && hold < high);
    if (!here.length) return;
    weather.push({ days, bot, coin_did, bots: here.length, in_profit: here.filter(([value]) => value > 0).length / here.length, result: average(here.map(([value]) => value)), holding: average(here.map(([, hold]) => hold)) });
    const w = weather.at(-1);
    console.log(`  ${String(days).padStart(3)} days ${bot.padEnd(15)} coin ${coin_did.padEnd(22)} ${w.bots} bots, ${pc(w.in_profit)} in profit, result ${pc(w.result)}, holding ${pc(w.holding)}`);
  }));
  write("weather.csv", weather);

  console.log("\nThe same bots when the crash of 10 October 2025 went less or more deep");
  const crash = [];
  for (const coin in COINS) of("crash", coin)[0].result.forEach((one, i) => names.forEach((bot, b) => {
    const [all, debt] = one[b];
    for (const l of [1, 3]) crash.push({ coin, lowest: LOWS[coin][i], bot, days: LENGTHS[l], bots: all[l].bots, in_profit: all[l].in_profit, result: all[l].result, gone_in_a_year_with_3x: debt.gone_in_a_year });
    console.log(`  ${coin.padEnd(8)}${LOWS[coin][i]} ${bot.padEnd(15)} 90 days ${pc(all[1].in_profit)} in profit, ${pc(all[1].result)}; 365 days ${pc(all[3].in_profit)}, ${pc(all[3].result)}; 3x gone in a year ${pc(debt.gone_in_a_year)}`);
  }));
  write("crash.csv", crash);

  console.log("\nThe Block Research bot with its orders moved, by how deep the crash went, after a year");
  const deeper = Object.keys(COINS).flatMap((coin) => of("moved", coin)[0].result);
  write("crash-moved.csv", deeper);
  for (const lowest of LOWS.Bitcoin) for (const { change, in_profit, result } of deeper.filter((one) => one.coin === "Bitcoin" && one.lowest === lowest)) {
    const other = deeper.find((one) => one.coin === "Ether" && one.lowest === COINS.Ether[2] && one.change === change);
    console.log(`  Bitcoin at ${lowest}, ${change.padEnd(34)} ${pc((in_profit + other.in_profit) / 2)} in profit, ${pc((result + other.result) / 2)} on both coins (Bitcoin ${pc(in_profit)}, ${pc(result)})`);
  }

  // Every deal of the bots that started on the first day and ran for two years
  const deals = [], example = [];
  console.log("\nOne bot for the whole two years");
  for (const coin in COINS) {
    const c = read(coin);
    for (const bot of names) {
      const hours = [], used = Array(12).fill(0);
      let stuck = 0, deepest = 0, value = 0, aside = 0, red = 0;
      const end = run(c, BOTS[bot], 0, DAYS, {
        closed: (a, b, filled) => { hours.push((b - a + 1) / 12); used[filled]++; },
        seen: (day, now, share, all, profit) => {
          stuck += all, value = now, aside = profit, deepest = Math.min(deepest, now - profit), red += now < profit;
          if (bot === names[0]) example.push({ coin, day: new Date(Date.UTC(2024, 9, 1 + day)).toISOString().slice(0, 10), price: c.close[(day + 1) * DAY - 1], put_aside: profit, result: now, share_used: share });
        },
      });
      const s = [...hours].sort((a, b) => a - b);
      deals.push({ coin, bot, deals_closed: hours.length, closed_in_profit: hours.length, one_order: used[1], all_orders: used[ladder(BOTS[bot]).size.length], middle_hours: s[s.length >> 1], longest_days: s.at(-1) / 24, days_all_orders_used: stuck, deepest_open_loss: deepest, put_aside: aside, result: value, open_orders: end.open, open_for_days: end.since, candles_with_both: end.both });
      const d = deals.at(-1);
      console.log(`  ${coin.padEnd(8)}${bot.padEnd(15)} ${d.deals_closed} deals closed, all in profit; half within ${d.middle_hours.toFixed(1)} hours, longest ${d.longest_days.toFixed(0)} days; all orders used on ${stuck} of ${DAYS} days; open deal at worst ${pc(deepest)}; put aside ${pc(aside)}, result ${pc(value)}; still open with ${end.open} orders after ${end.since.toFixed(0)} days`);
    }
  }
  write("deals.csv", deals), write("example.csv", example);

  console.log("\nThe same bots with borrowed money: share whose money was gone");
  const debt = [];
  for (const coin in COINS) {
    const c = read(coin), made = of("chance", coin).flatMap((one) => one.result);
    names.forEach((bot, b) => BORROWED.forEach((times, t) => {
      const real = borrowed(c, BOTS[bot], times, 1), each = (key) => average(made.map((one) => one.debt[b][t][key]));
      debt.push({ coin, bot, times, ...real, chance_in_90_days: each("gone_in_90_days"), chance_in_a_year: each("gone_in_a_year") });
      const d = debt.at(-1);
      console.log(`  ${coin.padEnd(8)}${bot.padEnd(15)} ${times}x: within 90 days ${pc(d.gone_in_90_days)}, within a year ${pc(d.gone_in_a_year)} of ${d.bots} | chance ${pc(d.chance_in_90_days)}, ${pc(d.chance_in_a_year)}`);
    }));
  }
  write("borrowed.csv", debt);

  console.log(`\n${SETTINGS.length} settings, bots of 90 days`);
  const table = SETTINGS.map(({ second, ...bot }) => ({ ...bot, reach: ladder({ ...bot, second }).below.at(-1) }));
  for (const coin in COINS) {
    const parts = of("settings", coin);
    table.forEach((row, i) => {
      const [one, two] = parts[i % 4].result[i], key = coin.toLowerCase();
      Object.assign(row, { [key + "_first_year"]: one.result, [key + "_second_year"]: two.result, [key + "_first_in_profit"]: one.in_profit, [key + "_second_in_profit"]: two.in_profit });
    });
  }
  write("settings.csv", table);
  for (const coin of ["bitcoin", "ether"]) {
    const by = [...table].sort((a, b) => b[coin + "_first_year"] - a[coin + "_first_year"]), then = [...table].sort((a, b) => b[coin + "_second_year"] - a[coin + "_second_year"]);
    const top = by.slice(0, 20), say = (year) => { const s = table.map((row) => row[`${coin}_${year}_year`]).sort((a, b) => a - b); return `${pc(s[0])} to ${pc(s.at(-1))}, middle ${pc(s[s.length >> 1])}, ${table.filter((row) => row[`${coin}_${year}_year`] > 0).length} above zero`; };
    console.log(`  ${coin}: first year ${say("first")}; second year ${say("second")}`);
    console.log(`    best of the first year: ${JSON.stringify((({ step, wider, larger, orders, target }) => ({ step, wider, larger, orders, target }))(by[0]))} ${pc(by[0][coin + "_first_year"])}, then ${pc(by[0][coin + "_second_year"])}, place ${then.indexOf(by[0]) + 1}`);
    console.log(`    the 20 best of the first year in the second: ${pc(average(top.map((row) => row[coin + "_second_year"])))} against ${pc(average(table.map((row) => row[coin + "_second_year"])))} for all`);
  }

  console.log("\nDoubling after a loss: did the account double before it was gone?");
  const twice = [];
  for (const coin in COINS) {
    const c = read(coin), made = of("chance", coin).flatMap((one) => one.result);
    GAPS.forEach((gap, g) => [FEE, 0].forEach((fee, f) => [1, -1].forEach((way, w) => {
      const real = doubled(c, gap, way, fee, 1), sum = (key) => made.reduce((a, one) => a + one.twice[g][f][w][key], 0);
      twice.push({ coin, gap, fee, way: way > 0 ? "up" : "down", ...real, doubled_share: real.doubled / (real.doubled + real.broke), chance_doubled_share: sum("doubled") / (sum("doubled") + sum("broke")) });
      const d = twice.at(-1);
      console.log(`  ${coin.padEnd(8)}${pc(gap, 0)} ${d.way.padEnd(4)} fee ${pc(fee)}: ${d.doubled} doubled, ${d.broke} broke, ${d.starts - d.doubled - d.broke} open: ${pc(d.doubled_share)} | chance ${pc(d.chance_doubled_share)}; middle ${d.middle_days?.toFixed(1)} days; longest row ${d.longest}`);
    })));
  }
  write("doubling.csv", twice);
  console.error(`${((Date.now() - began) / 1000).toFixed(0)} seconds`);
}

if (isMainThread) await main();
else parentPort.postMessage(JOBS[workerData.job](workerData));
