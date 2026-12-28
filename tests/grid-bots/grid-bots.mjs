// Are grid bots profitable? Four spot grid bots started on every day of a year, 72 other settings, the same bots with
// borrowed money or with small changes, and all of it next to holding the coin and to prices that move by pure chance.
//
// Needs Node 20 or newer, and two free files in the same folder:
//   bitcoin-5-minute.csv   from https://backtrial.com/tests/prices/bitcoin-5-minute.csv
//   ether-5-minute.csv     from https://backtrial.com/tests/prices/ether-5-minute.csv
//
//   node grid-bots.mjs
//
// The bot      splits its price range into grids. Each grid is one amount of coin that is bought at the lower line of the grid
//              and sold at its upper line, again and again. All grids hold the same amount of coin. At the start the bot buys
//              the coin for every grid above the price at once. The grid with the price in it waits for its lower line.
// Its money    is what all these orders cost together, with fees. Profits are put aside and don't make the orders larger.
// Fees         0.1% on every order.
// One candle   can trade each grid once: what was bought in a candle is sold in a later one at the earliest.
//              When a candle opens beyond an order (the grid had traded in the candle before), the order gets the opening price.
// Out of range nothing happens until the price comes back. The moving bot instead sells everything at the next candle and
//              starts again around the new price with the money it has then.
// Grid profit  what the app calls it: for every sale the step from the lower to the upper line, less the fees of both orders.
// Result       all the bot's money and its coins at today's price, less the fee for selling them, against the money at the start.
// Holding      all the money put into the coin on the same day, with a fee for buying and one for selling.
// First buy    the coins the bot bought at the start, simply kept, and the rest of the money left alone. The result less this
//              is what all the buying and selling afterwards added.
// Same bots    the lines called "same bots" follow only bots that have a whole year ahead of them, at every length.
// Chance       two years in which every five minutes are as restless as they really were, but the direction is drawn anew,
//              and the price goes nowhere on average. Both coins get the same draws, so that they move together.
//
// Our prices trail the market a little (they come from two pools on the Ethereum blockchain), so every high above its
// candle's opening price is moved up and every low below it down, by 0.05% for Ether and 0.025% for Bitcoin. In the crash of
// 10 October 2025 those pools were too low, so no price of that hour and a quarter counts as lower than 104,782 for Bitcoin
// (CoinGecko's figure) and 3,436 for Ether. variants.csv has the results with other lows.
//
// CORES=4 before the command uses four processor cores instead of two. Writes bots.csv, chance.csv, weather.csv,
// settings.csv, borrowed.csv, variants.csv and example.csv.
import { readFileSync, writeFileSync } from "node:fs";
import { Worker, isMainThread, parentPort, workerData } from "node:worker_threads";

const COINS = { Bitcoin: ["bitcoin", 0.00025, 104_782], Ether: ["ether", 0.0005, 3_436] };
const LOWS = { Bitcoin: [102_000, 103_000, 107_000], Ether: [3_350, 3_600, 3_600] };
const CRASH = ["2025-10-10 21:00", "2025-10-10 22:15"];
export const BOTS = {
  "Usual bot": { down: 0.1, up: 0.1, grids: 20 }, // 10% down and up, 20 grids: the example of Bitsgap and of two other tests
  "Wide bot": { down: 0.3, up: 0.3, grids: 20 },
  "7-day bot": { week: true, grids: 20 }, // from the lowest to the highest price of the seven days before
  "Moving bot": { down: 0.1, up: 0.1, grids: 20, moves: true },
};
const FEE = 0.001, DAY = 288, HOUR = 12, DAYS = 730, FIRST = 7, LENGTHS = [30, 90, 180, 365], BORROWED = [10, 5, 3, 2];
const HISTORIES = 200, HALF = 365;

function read(coin, lowest = COINS[coin][2], trail = COINS[coin][1]) {
  const rows = readFileSync(`${COINS[coin][0]}-5-minute.csv`, "utf8").trim().split("\n").slice(1), n = rows.length;
  const c = { open: new Float64Array(n), high: new Float64Array(n), low: new Float64Array(n), close: new Float64Array(n) };
  rows.forEach((row, i) => {
    const [time, ...four] = row.split(","), least = time >= CRASH[0] && time < CRASH[1] ? lowest : 0;
    const [open, high, low, close] = four.map((one) => Math.max(one, least));
    c.open[i] = open, c.close[i] = close, c.high[i] = high > open ? high * (1 + trail) : high, c.low[i] = low < open ? low * (1 - trail) : low;
  });
  return hours(c);
}
/** The highest and lowest price of every hour, so that quiet hours can be skipped. */
function hours(c) {
  const n = Math.floor(c.open.length / HOUR);
  c.top = new Float64Array(n), c.bottom = new Float64Array(n);
  for (let h = 0; h < n; h++) {
    let top = 0, bottom = Infinity;
    for (let i = h * HOUR; i < (h + 1) * HOUR; i++) top = Math.max(top, c.high[i]), bottom = Math.min(bottom, c.low[i]);
    c.top[h] = top, c.bottom[h] = bottom;
  }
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
  return hours(c);
}

/** The lines of the grid around a price, from the lowest to the highest. */
function lines(c, bot, i) {
  let low = c.open[i] * (1 - bot.down), high = c.open[i] * (1 + bot.up);
  if (bot.week) {
    low = Infinity, high = 0;
    for (let k = i - 7 * DAY; k < i; k++) low = Math.min(low, c.low[k]), high = Math.max(high, c.high[k]);
  }
  return Float64Array.from({ length: bot.grids + 1 }, (_, k) => (k === bot.grids ? high : bot.even ? low + ((high - low) * k) / bot.grids : low * (high / low) ** (k / bot.grids)));
}

/** One bot from one day on. Returns how it stands at the end of each of `lengths` days. `gone` holds, for 10, 5, 3 and 2
 *  times its own money, the day on which its loss was as large as all it had (borrowed money makes every order that many times
 *  as large, and with it every gain and loss). `rides` lets a grid trade several times in one candle: opening price, then
 *  whichever of high and low is nearer, then the other one, then the closing price. */
function run(c, bot, day, lengths, { fee = FEE, daily } = {}) {
  const { open, high, low, close, top, bottom } = c, from = day * DAY, count = bot.grids, holds = new Uint8Array(count), out = [];
  let line, each, cash = 0, coins = 0, grid = 0, buy = 0, sell = Infinity, left = 0, outside = 0, moves = 0, stopped = false, leaves = false, sales = 0;
  const gone = BORROWED.map(() => null);
  let debt = 0, ruin = 0;
  const look = () => {
    buy = 0, sell = Infinity;
    for (let k = 0; k < count; k++) if (holds[k]) sell = Math.min(sell, line[k + 1]); else buy = Math.max(buy, line[k]);
    ruin = debt < BORROWED.length && coins > 1e-15 ? (1 - 1 / BORROWED[debt] - cash) / (coins * (1 - fee)) : 0;
  };
  const start = (i, money) => {
    const price = open[i];
    let cost = 0, many = 0;
    line = lines(c, bot, i);
    for (let k = 0; k < count; k++) {
      holds[k] = line[k] >= price * (1 - 1e-9) ? 1 : 0, many += holds[k];
      cost += (holds[k] ? price : line[k]) * (1 + fee);
    }
    each = money / cost, coins = each * many, cash = money - coins * price * (1 + fee);
    look();
  };
  start(from, 1);
  const first = coins, kept = cash;
  const pass = (most, least, i, now = open[i]) => { // trades every grid once between the highest and the lowest price
    const had = holds.slice();
    for (let k = count - 1; k >= 0; k--) if (!had[k] && line[k] >= least) holds[k] = 1, coins += each, cash -= each * Math.min(line[k], now) * (1 + fee);
    look();
    ruined(least, i);
    for (let k = 0; k < count; k++) if (had[k] && line[k + 1] <= most) {
      holds[k] = 0, coins -= each, cash += each * Math.max(line[k + 1], now) * (1 - fee), sales++;
      grid += each * (line[k + 1] - line[k] - fee * (line[k + 1] + line[k]));
    }
    look();
  };
  const ruined = (price, i) => { while (price <= ruin) gone[debt++] = (i - from) / DAY, look(); };
  const last = lengths.at(-1);
  for (let d = 0, i = from; d < last; d++) {
    for (const end = i + DAY; i < end; ) {
      if (leaves) { // the candle before closed outside the range
        const money = cash + coins * open[i] * (1 - fee);
        leaves = false;
        if (bot.moves) moves++, start(i, money);
        else cash = money, coins = 0, stopped = true, holds.fill(1), buy = 0, sell = Infinity, ruin = 0;
      }
      if (i % HOUR === 0) {
        const h = i / HOUR, up = top[h], down = bottom[h];
        if ((stopped || (down > buy && up < sell && down > ruin)) && ((up <= line[count] && down >= line[0]) || down > line[count] || up < line[0])) {
          if (down > line[count] || up < line[0]) outside += HOUR, left ||= (i - from) / DAY + 1e-9;
          i += HOUR;
          continue;
        }
      }
      if (bot.rides) {
        const upFirst = high[i] - open[i] < open[i] - low[i], path = upFirst ? [high[i], low[i], close[i]] : [low[i], high[i], close[i]];
        let at = open[i];
        for (const to of path) { if (to <= buy || to >= sell) pass(Math.max(at, to), Math.min(at, to), i, at); at = to; }
        ruined(low[i], i);
      } else if (low[i] <= buy || high[i] >= sell) pass(high[i], low[i], i);
      else ruined(low[i], i);
      if (low[i] < line[0] || high[i] > line[count]) left ||= (i - from) / DAY + 1e-9;
      if (close[i] < line[0] || close[i] > line[count]) {
        outside++;
        leaves = bot.moves || (bot.stops && !stopped && close[i] < line[0]);
      }
      i++;
    }
    const price = close[i - 1], result = cash + coins * price * (1 - fee) - 1;
    daily?.(d, price, result, grid, first * price * (1 - fee) + kept - 1);
    if (lengths.includes(d + 1)) out.push({ result, grid, first: first * price * (1 - fee) + kept - 1, hold: (price / open[from]) * (1 - fee) ** 2 - 1, outside: outside / ((d + 1) * DAY), left: left > 0, out: price < line[0] || price > line[count], below: price < line[0], moves, sales, gone: gone.map((one) => one !== null) });
  }
  return out;
}

const KEYS = {
  in_profit: (o) => o.result > 0, grid_in_profit: (o) => o.grid > 0, result: (o) => o.result, grid_profit: (o) => o.grid,
  first_buy: (o) => o.first, trades_added: (o) => o.result - o.first, better_than_first_buy: (o) => o.result > o.first,
  holding: (o) => o.hold, holding_in_profit: (o) => o.hold > 0, better_than_holding: (o) => o.result > o.hold,
  left_range: (o) => o.left, outside_at_end: (o) => o.out, time_outside: (o) => o.outside, moves: (o) => o.moves, sales: (o) => o.sales,
  ...Object.fromEntries(BORROWED.map((times, i) => [`gone_with_${times}x`, (o) => o.gone[i]])),
};
const average = (list) => list.reduce((a, b) => a + b, 0) / list.length;
const sum = (list) => ({ bots: list.length, ...Object.fromEntries(Object.entries(KEYS).map(([key, of]) => [key, average(list.map((one) => +of(one)))])), worst: Math.min(...list.map((one) => one.result)) });

/** All bots of one kind over a set of days. `year`: only bots with a whole year ahead of them. One summary for each length. */
function gather(c, bot, { every = 1, from = FIRST, to = DAYS, year = false, fee = FEE } = {}) {
  const lists = LENGTHS.map(() => []);
  for (let day = from; day + 30 <= to; day += every) {
    if (year && day + 365 > to) break;
    run(c, bot, day, LENGTHS.filter((one) => day + one <= to), { fee }).forEach((one, i) => lists[i].push(one));
  }
  return lists.map((list) => (list.length ? sum(list) : null));
}
const WHEN = { all: {}, "first year": { to: HALF }, "second year": { from: HALF }, "same bots": { year: true } };

export const SETTINGS = [];
for (const even of [false, true]) for (const range of [0.05, 0.1, 0.15, 0.2, 0.3, 0.5]) for (const grids of [5, 10, 20, 50, 100, 200]) SETTINGS.push({ down: range, up: range, grids, even });

/** Other ranges and numbers of grids, the usual bot after small changes and with lower fees, and all bots after small changes: after a year. */
function variants(coin) {
  const c = read(coin), rows = [], usual = BOTS["Usual bot"];
  const add = (change, bot, prices = c, to = DAYS, fee = FEE) => rows.push({ change, ...gather(prices, bot, { year: true, to, fee })[3] });
  for (const range of [5, 10, 20, 30, 50]) for (const grids of [10, 20, 50]) if (range !== 10 || grids !== 20) add(`other bot: range ${range}% and ${grids} grids`, { down: range / 100, up: range / 100, grids });
  for (const fee of [0.0005, 0.0002]) add(`usual bot: ${+(100 * fee).toFixed(2)}% per order`, usual, c, DAYS, fee);
  for (let k = 90; k <= 110; k++) add(`usual bot: range ${(k / 10).toFixed(1)}%`, { ...usual, down: k / 1000, up: k / 1000 });
  for (const grids of [18, 19, 21, 22]) add(`usual bot: ${grids} grids`, { ...usual, grids });
  add("usual bot: 5% down and 15% up", { ...usual, down: 0.05, up: 0.15 });
  add("usual bot: 15% down and 5% up", { ...usual, down: 0.15, up: 0.05 });
  const half = hours(Object.fromEntries(["open", "high", "low", "close"].map((key) => [key, c[key].subarray(DAY / 2)]))), raw = read(coin, COINS[coin][2], 0);
  const lows = LOWS[coin].map((low) => read(coin, low));
  for (const [name, bot] of Object.entries(BOTS)) {
    const call = name.toLowerCase();
    add(`${call}: lines evenly spaced`, { ...bot, even: true });
    add(`${call}: grids may trade several times in a candle`, { ...bot, rides: true });
    add(`${call}: started at noon`, bot, half, DAYS - 1);
    add(`${call}: prices as the pools gave them`, bot, raw);
    ["deep crash", "deeper crash", "mild crash"].forEach((what, i) => add(`${call}: ${what}`, bot, lows[i]));
    if (!bot.moves) add(`${call}: sells everything below its range and stops`, { ...bot, stops: true });
  }
  return rows;
}

// ---------------------------------------------------------------- work that is shared out among the processor's cores
const JOBS = {
  bots: ({ coin }) => Object.values(BOTS).map((bot) => [FEE, 0].map((fee) => Object.values(WHEN).map((when) => gather(read(coin), bot, { ...when, fee })))),
  pairs: ({ coin }) => {
    const c = read(coin);
    return Object.values(BOTS).map((bot) => Array.from({ length: DAYS - 90 - FIRST + 1 }, (_, i) => run(c, bot, FIRST + i, [90])[0]));
  },
  variants: ({ coin }) => variants(coin),
  settings: ({ coin, part, parts }) => {
    const c = read(coin);
    return SETTINGS.map((bot, i) => (i % parts !== part ? null : [[0, HALF], [HALF, DAYS]].map(([from, to]) => {
      const list = [];
      for (let day = from; day + 90 <= to; day += 5) list.push(run(c, bot, day, [90])[0]);
      return sum(list);
    })));
  },
  chance: ({ coin, seeds }) => {
    const real = read(coin);
    return seeds.map((seed) => {
      const c = madeUp(real, seed);
      return Object.values(BOTS).map((bot) => [gather(c, bot, { every: 7 }), gather(c, bot, { every: 7, year: true }), gather(c, bot, { every: 7, fee: 0 })]);
    });
  },
};

const write = (name, rows) => {
  const heads = Object.keys(rows[0]);
  writeFileSync(name, [heads.join(), ...rows.map((row) => heads.map((key) => (typeof row[key] === "number" && !Number.isInteger(row[key]) ? +row[key].toFixed(6) : row[key] ?? "")).join())].join("\n") + "\n");
};
const spread = (list) => { const s = [...list].sort((a, b) => a - b); return [s[Math.floor(s.length * 0.025)], s[Math.ceil(s.length * 0.975) - 1]]; };
const pc = (x, d = 1) => (100 * x).toFixed(d) + "%";
const mix = (a, b) => a && Object.fromEntries(Object.keys(a).map((key) => [key, key === "bots" ? a[key] + b[key] : key === "worst" ? Math.min(a[key], b[key]) : (a[key] + b[key]) / 2]));
const both = (a, b) => (Array.isArray(a) ? a.map((one, i) => both(one, b[i])) : mix(a, b));

async function main() {
  const began = Date.now(), jobs = [];
  for (const coin in COINS) {
    jobs.push({ job: "bots", coin }, { job: "pairs", coin }, { job: "variants", coin });
    for (let part = 0; part < 4; part++) jobs.push({ job: "settings", coin, part, parts: 4 });
    for (let k = 0; k < HISTORIES; k += 20) jobs.push({ job: "chance", coin, seeds: Array.from({ length: 20 }, (_, i) => k + i + 1) });
  }
  const queue = [...jobs];
  await Promise.all(Array.from({ length: Number(process.env.CORES ?? 2) }, async () => {
    for (let one; (one = queue.shift()); )
      one.result = await new Promise((done, fail) => new Worker(new URL(import.meta.url), { workerData: one }).once("message", done).once("error", fail));
  }));
  const of = (job, coin) => jobs.filter((one) => one.job === job && one.coin === coin);
  const names = Object.keys(BOTS), rows = [], luck = [];

  const results = Object.fromEntries(Object.keys(COINS).map((coin) => [coin, [of("bots", coin)[0].result, of("chance", coin).flatMap((one) => one.result)]]));
  results["Both coins"] = [both(results.Bitcoin[0], results.Ether[0]), results.Bitcoin[1].map((one, i) => both(one, results.Ether[1][i]))];
  console.log("Bots started on every day, 0.1% per order. In brackets: where 95 of 100 made-up histories lie");
  for (const coin in results) {
    const [real, made] = results[coin];
    names.forEach((bot, b) => LENGTHS.forEach((days, l) => {
      Object.keys(WHEN).forEach((when, w) => {
        const now = real[b][0][w][l], free = real[b][1][w][l];
        if (now) rows.push({ coin, bot, days, when, ...now, result_without_fees: free.result, in_profit_without_fees: free.in_profit });
      });
      ["all", "same bots"].forEach((when, w) => {
        const now = real[b][0][w ? 3 : 0][l], row = { coin, bot, days, when, histories: made.length }, odd = [];
        for (const key of ["in_profit", "grid_in_profit", "result", "grid_profit", "trades_added", "better_than_first_buy", "better_than_holding", "time_outside", "outside_at_end", ...BORROWED.map((times) => `gone_with_${times}x`)]) {
          const list = made.map((one) => one[b][w][l][key]), [low, high] = spread(list);
          Object.assign(row, { [key]: average(list), [key + "_low"]: low, [key + "_high"]: high });
          if (now[key] < low || now[key] > high) odd.push(key);
        }
        row.result_without_fees = w ? "" : average(made.map((one) => one[b][2][l].result));
        row.trades_added_without_fees = w ? "" : average(made.map((one) => one[b][2][l].trades_added));
        luck.push(row);
        console.log(`  ${coin.padEnd(11)}${bot.padEnd(11)}${String(days).padStart(4)} days, ${when.padEnd(9)}: ${now.bots} bots, ${pc(now.in_profit)} in profit (chance ${pc(row.in_profit)}, ${pc(row.in_profit_low, 0)} to ${pc(row.in_profit_high, 0)}), grid profit above zero ${pc(now.grid_in_profit)}; result ${pc(now.result, 2)} (chance ${pc(row.result, 2)}, ${pc(row.result_low)} to ${pc(row.result_high)}), worst ${pc(now.worst)}; grid profit ${pc(now.grid_profit, 2)}; first buy kept ${pc(now.first_buy, 2)}, trades added ${pc(now.trades_added, 2)} (chance ${pc(row.trades_added, 2)}, ${pc(row.trades_added_low)} to ${pc(row.trades_added_high)}); holding ${pc(now.holding, 2)}, ${pc(now.holding_in_profit)} in profit, beaten by ${pc(now.better_than_holding)}; outside ${pc(now.time_outside)} of the time, ${pc(now.outside_at_end)} at the end; moves ${now.moves.toFixed(1)}${odd.length ? " OUTSIDE CHANCE: " + odd.join(", ") : ""}`);
      });
    }));
  }
  write("bots.csv", rows), write("chance.csv", luck);

  console.log("\nBots of 90 days by what the coin did in the same days");
  const weather = [], EDGES = [["fell by more than 10%", -Infinity, -0.1], ["between", -0.1, 0.1], ["rose by more than 10%", 0.1, Infinity]];
  names.forEach((bot, b) => EDGES.forEach(([coin_did, low, high]) => {
    const here = Object.keys(COINS).flatMap((coin) => of("pairs", coin)[0].result[b]).filter(({ hold }) => hold >= low && hold < high);
    weather.push({ bot, coin_did, ...sum(here) });
    const w = weather.at(-1);
    console.log(`  ${bot.padEnd(11)} coin ${coin_did.padEnd(22)} ${w.bots} bots, ${pc(w.in_profit)} in profit, result ${pc(w.result)}, holding ${pc(w.holding)}, first buy ${pc(w.first_buy)}, grid profit ${pc(w.grid_profit)}`);
  }));
  write("weather.csv", weather);

  console.log("\nThe same bots with borrowed money: share whose money was gone within the time");
  const debt = [];
  for (const row of rows.filter((one) => one.when === "same bots" && [90, 365].includes(one.days))) for (const times of [...BORROWED].reverse()) {
    const made = luck.find((one) => one.coin === row.coin && one.bot === row.bot && one.days === row.days && one.when === row.when), key = `gone_with_${times}x`;
    debt.push({ coin: row.coin, bot: row.bot, days: row.days, times, bots: row.bots, gone: row[key], chance: made[key], chance_low: made[key + "_low"], chance_high: made[key + "_high"] });
    console.log(`  ${row.coin.padEnd(11)}${row.bot.padEnd(11)}${row.days} days ${times}x: ${pc(row[key])} (chance ${pc(made[key])})`);
  }
  write("borrowed.csv", debt);

  console.log(`\n${SETTINGS.length} settings, bots of 90 days`);
  const table = SETTINGS.map(({ up, grids, even }) => ({ range: up, grids, lines: even ? "same distance" : "same percentage", step: even ? (2 * up) / grids : ((1 + up) / (1 - up)) ** (1 / grids) - 1 }));
  for (const coin in COINS) table.forEach((row, i) => of("settings", coin)[i % 4].result[i].forEach((one, y) => {
    const key = `${coin.toLowerCase()}_${y ? "second" : "first"}`;
    Object.assign(row, { [`${key}_result`]: one.result, [`${key}_in_profit`]: one.in_profit, [`${key}_grid_profit`]: one.grid_profit, [`${key}_trades_added`]: one.trades_added });
  }));
  write("settings.csv", table);
  for (const coin of ["bitcoin", "ether"]) for (const what of ["result", "trades_added"]) {
    const a = `${coin}_first_${what}`, b = `${coin}_second_${what}`, by = [...table].sort((x, y) => y[a] - x[a]), then = [...table].sort((x, y) => y[b] - x[b]);
    const say = (key) => { const s = table.map((row) => row[key]).sort((x, y) => x - y); return `${pc(s[0])} to ${pc(s.at(-1))}, ${s.filter((x) => x > 0).length} above zero`; };
    console.log(`  ${coin} ${what}: first year ${say(a)}; second year ${say(b)}; best of the first: ${by[0].range} ${by[0].grids} ${by[0].lines} ${pc(by[0][a])}, then ${pc(by[0][b])}, place ${then.indexOf(by[0]) + 1}`);
  }

  console.log("\nSmall changes, after a year");
  const changed = Object.keys(COINS).map((coin) => of("variants", coin)[0].result), small = [];
  changed[0].forEach(({ change }, i) => {
    const pair = changed.map((list) => list[i]), s = mix(...pair.map(({ change: _, ...one }) => one));
    small.push({ change, ...s, bitcoin_in_profit: pair[0].in_profit, bitcoin_result: pair[0].result, ether_in_profit: pair[1].in_profit, ether_result: pair[1].result });
    console.log(`  ${change.padEnd(62)} ${pc(s.in_profit)} in profit, ${pc(s.result, 2)}, grid profit ${pc(s.grid_profit, 2)}, trades added ${pc(s.trades_added, 2)}, holding ${pc(s.holding, 2)}`);
  });
  write("variants.csv", small);

  const example = [];
  for (const coin in COINS) for (const day of [FIRST, HALF]) run(read(coin), BOTS["Usual bot"], day, [365], { daily: (d, price, result, grid, first) => example.push({ coin, started: new Date(Date.UTC(2024, 9, 1 + day)).toISOString().slice(0, 10), day: new Date(Date.UTC(2024, 9, 1 + day + d)).toISOString().slice(0, 10), price, grid_profit: grid, result, first_buy: first }) });
  write("example.csv", example);
  console.error(`${((Date.now() - began) / 1000).toFixed(0)} seconds`);
}

if (isMainThread) await main();
else parentPort.postMessage(JOBS[workerData.job](workerData));
