// The same test worked out a second time, on its own and one signal at a time, so a mistake in one program
// would show up as a difference. Put bitcoin-5-minute.csv and ether-5-minute.csv in this folder
// (ict_smc.py says where they come from) and run: node check.mjs
import { readFileSync } from "node:fs";

const WAIT = 100, SWING = 5, SETTLE = 200, FEE = 0.001, RATIOS = [1, 2, 3], BULLET_HOURS = [3, 10, 14], WEEK = 7 * 24 * 12;
const newYork = new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", hour: "numeric", hourCycle: "h23" });

const read = (name) =>
  readFileSync(`${name}-5-minute.csv`, "utf8").trim().split("\n").slice(1).map((line) => {
    const [time, open, high, low, close] = line.split(",");
    return { time, open: +open, high: +high, low: +low, close: +close };
  });
const hourOf = (time) => Number(newYork.format(new Date(`${time.replace(" ", "T")}:00Z`)));

function longer(candles, count) {
  const made = [];
  for (let i = 0; i < candles.length; i += count) {
    const group = candles.slice(i, i + count);
    made.push({ open: group[0].open, close: group.at(-1).close, high: Math.max(...group.map((one) => one.high)), low: Math.min(...group.map((one) => one.low)) });
  }
  return made;
}

/** Wilder's average true range of 14 candles. A plain average until there are 14. */
function averageRange(candles) {
  let average = 0;
  return candles.map(({ high, low }, i) => {
    const last = candles[i - 1]?.close ?? high;
    const range = i ? Math.max(high - low, Math.abs(high - last), Math.abs(low - last)) : high - low;
    const share = Math.min(i + 1, 14);
    return (average = (average * (share - 1) + range) / share);
  });
}

function findGaps(candles) {
  const ranges = averageRange(candles), found = [];
  for (let i = SETTLE; i < candles.length; i++) {
    const first = candles[i - 2], third = candles[i];
    if (third.low - first.high > ranges[i] / 4) found.push({ known: i, way: 1, edge: third.low, far: first.high, stop: first.low });
    else if (first.low - third.high > ranges[i] / 4) found.push({ known: i, way: -1, edge: third.high, far: first.low, stop: first.high });
  }
  return found;
}

function findBlocks(candles) {
  const found = [];
  let top = Infinity, bottom = -Infinity;
  for (let i = 2 * SWING; i < candles.length; i++) {
    const middle = i - SWING, around = candles.slice(middle - SWING, i + 1).filter((_, k) => k !== SWING);
    if (around.every((one) => one.high < candles[middle].high)) top = candles[middle].high;
    if (around.every((one) => one.low > candles[middle].low)) bottom = candles[middle].low;
    const { close } = candles[i], way = close > top ? 1 : close < bottom ? -1 : 0;
    if (!way) continue;
    if (way > 0) top = Infinity;
    else bottom = -Infinity;
    for (let k = i - 1; k > Math.max(i - 1 - WAIT, 0); k--) {
      const one = candles[k];
      if (way * (one.close - one.open) >= 0) continue;
      if (i >= SETTLE) found.push(way > 0 ? { known: i, way, edge: one.high, far: one.low, stop: one.low } : { known: i, way, edge: one.low, far: one.high, stop: one.high });
      break;
    }
  }
  return found;
}

/** What each target would have given for one trade: { 1: result, 2: result, 3: result }, without the ones that never ended. */
function result(five, entry, way, paid, stop, risk) {
  const targets = RATIOS.map((ratio) => paid + way * ratio * risk * paid), trades = {};
  let reached = 0;
  for (let i = entry; i < five.length && reached < 3; i++) {
    if (way > 0 ? five[i].low <= stop : five[i].high >= stop) {
      for (let k = reached; k < 3; k++) trades[RATIOS[k]] = -risk;
      break;
    }
    while (reached < 3 && (way > 0 ? five[i].high >= targets[reached] : five[i].low <= targets[reached])) trades[RATIOS[reached]] = RATIOS[reached++] * risk;
  }
  return trades;
}

/** Wait for the price to come back, trade, and open the same trade again 1 to 4 weeks later. */
function follow(five, zone, count) {
  const { way, edge, far, stop } = zone, start = (zone.known + 1) * count, until = Math.min(start + WAIT * count, five.length - 1);
  let back = start;
  while (back < until && !(way > 0 ? five[back].low <= edge : five[back].high >= edge)) back++;
  if (back >= until) return { cameBack: false };
  let fill = back;
  while (fill < until && !(way > 0 ? five[fill].low <= far : five[fill].high >= far)) fill++;
  const seen = { cameBack: true, waited: Math.floor((back - start) / count), filled: fill < until, at: back, trades: {}, later: [] };
  const entry = Math.min(back + 1, five.length - 1), paid = five[entry].open, risk = (way * (paid - stop)) / paid;
  if (risk <= 0) return seen;
  seen.trades = result(five, entry, way, paid, stop, risk);
  seen.week = Math.floor(entry / WEEK);
  for (let again = entry + WEEK; again <= entry + 4 * WEEK && again < five.length; again += WEEK) {
    const price = five[again].open;
    seen.later.push(result(five, again, way, price, price - way * risk * price, risk));
  }
  return seen;
}

function describe(all, ratio) {
  const pick = (trades) => trades?.[ratio] ?? [], results = all.flatMap((one) => pick(one.trades)), later = all.flatMap((one) => (one.later ?? []).flatMap(pick));
  const share = (list, test) => list.filter(test).length / list.length, percent = (part) => (100 * part).toFixed(1);
  const won = share(results, (one) => one > 0), lucky = share(later, (one) => one > 0);
  // All trades of one week count as one for the margin, because they hang together.
  const pulls = Array(105).fill(0);
  for (const one of all) {
    for (const value of [pick(one.trades)].flat()) pulls[one.week] += ((value > 0) - won) / results.length;
    for (const value of (one.later ?? []).flatMap(pick)) pulls[one.week] -= ((value > 0) - lucky) / later.length;
  }
  const margin = 1.96 * Math.sqrt(pulls.reduce((sum, one) => sum + one * one, 0));
  const mean = (100 * results.reduce((sum, one) => sum + one, 0)) / results.length;
  return `${results.length} trades, ${percent(won)}% won, ${percent(share(results, (one) => (1 + one) * (1 - FEE) ** 2 > 1))}% after fees, average ${mean.toFixed(3)}%; without a signal ${later.length} trades, ${percent(lucky)}% won; difference ${percent(won - lucky)} points, give or take ${percent(margin)}`;
}

const coins = ["bitcoin", "ether"].map(read), bullets = { "the three silver bullet hours": [], "the other 21 hours": [] };
for (const [what, find] of [["gaps", findGaps], ["blocks", findBlocks]])
  for (const minutes of [5, 15, 60]) {
    const all = coins.flatMap((five) => {
      const candles = longer(five, minutes / 5);
      return find(candles).map((zone) => {
        const seen = { ...follow(five, zone, minutes / 5), whole: zone.known + WAIT < candles.length };
        if (what === "gaps" && minutes === 5 && seen.cameBack && seen.waited < 12) {
          const hour = hourOf(five[zone.known].time);
          if (hour === hourOf(five[Math.min(seen.at + 1, five.length - 1)].time)) bullets[BULLET_HOURS.includes(hour) ? "the three silver bullet hours" : "the other 21 hours"].push(seen);
        }
        return seen;
      });
    });
    const whole = all.filter((one) => one.whole), share = (test) => ((100 * whole.filter(test).length) / whole.length).toFixed(1);
    const filled = what === "gaps" ? `, filled ${share((one) => one.filled)}%` : "";
    console.log(`\n${what}, ${minutes} minutes: ${all.length}; came back in the next candle ${share((one) => one.waited < 1)}%, within 10 ${share((one) => one.waited < 10)}%, within 100 ${share((one) => one.cameBack)}%${filled}`);
    for (const ratio of RATIOS) console.log(`  1:${ratio}  ${describe(all, ratio)}`);
  }
for (const [name, all] of Object.entries(bullets)) {
  console.log(`\ngaps made and traded in ${name}`);
  for (const ratio of RATIOS) console.log(`  1:${ratio}  ${describe(all, ratio)}`);
}
