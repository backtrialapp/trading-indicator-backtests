// The same test worked out a second time, on its own and one drawing at a time, so a mistake in one program would show up
// as a difference. Run fibonacci.py first: this reads the two price files and compares its numbers with the results.
//
//   node check.mjs
//
// Here every price is turned into points of the move: 0 is where the move ended, 100 where it began. After that, moves up
// and moves down are the same thing.
import { readFileSync } from "node:fs";

const COINS = { bitcoin: 0.00025, ether: 0.0005 }; // how far the pool's price trails the market
const CHARTS = { 5: "5 minutes", 15: "15 minutes", 60: "1 hour", 240: "4 hours", 1440: "1 day" };
const FEE = 0.001, WEEK = 7 * 24 * 12, WEEKS = 105;

const value = (text) => (text === "" || Number.isNaN(Number(text)) ? text : Number(text));
const table = (name) => {
  const [head, ...rows] = readFileSync(name, "utf8").trim().split("\n").map((line) => line.split(","));
  return rows.map((row) => Object.fromEntries(head.map((key, i) => [key, value(row[i])])));
};
const published = Object.fromEntries(["levels", "ends", "confirmed", "stops", "settings", "targets"].map((name) => [name, table(`${name}.csv`)]));
const LINES = [...new Set(published.levels.map((row) => row.line))];
const CONFIRMED = [...new Set(published.confirmed.map((row) => row.line))];
const STOPS = [...new Set(published.stops.map((row) => [row.line, row.stop, row.target].join()))].map((key) => key.split(",").map(Number));
const SETTINGS = [...new Set(published.settings.map((row) => [row.deviation, row.depth].join()))].map((key) => key.split(",").map(Number));
const TARGETS = [...new Set(published.targets.map((row) => row.target))];

function read(coin) {
  const trail = COINS[coin];
  return table(`${coin}-5-minute.csv`).map((row) => {
    const { open, high, low, close } = row;
    return { open, high: high > open ? high * (1 + trail) : high, low: low < open ? low * (1 - trail) : low, close };
  });
}

function longer(five, count) {
  const candles = [];
  for (let i = 0; i < five.length; i += count) {
    const part = five.slice(i, i + count);
    candles.push({ open: part[0].open, high: Math.max(...part.map((one) => one.high)), low: Math.min(...part.map((one) => one.low)), close: part.at(-1).close });
  }
  return candles;
}

/** An average in which a new value counts for `pull`, once there are `length` of them. Before that, a plain average. */
function average(values, length, pull) {
  let total = 0, line = 0;
  return values.map((value, i) => (i < length ? (line = (total += value) / (i + 1)) : (line = line * (1 - pull) + value * pull)));
}

const averageRange = (candles, length) =>
  average(candles.map(({ high, low }, i) => (i ? Math.max(high - low, high - candles[i - 1].close, candles[i - 1].close - low) : high - low)), length, 1 / length);

function rsi(closes) {
  const change = closes.map((close, i) => (i ? close - closes[i - 1] : 0));
  const up = average(change.map((one) => Math.max(one, 0)), 14, 1 / 14), down = average(change.map((one) => Math.max(-one, 0)), 14, 1 / 14);
  return up.map((one, i) => (one + down[i] ? (100 * one) / (one + down[i]) : 0));
}

/** All drawings that TradingView's Auto Fib Retracement would have made. */
function draw(candles, deviation, depth) {
  const half = Math.max(2, Math.floor(depth / 2)), range = averageRange(candles, 10), drawings = [], points = [];
  for (let now = 2 * half; now < candles.length; now++) {
    const at = now - half, before = candles.slice(at - half, at), after = candles.slice(at + 1, now + 1);
    let changed = false;
    const meet = (price, side) => {
      const last = points.at(-1);
      if (last?.side === side) {
        if (side * price <= side * last.price) return;
        points.pop();
        changed = points.length > 0;
      } else if (last) {
        if ((side * 100 * (price - last.price)) / last.price < (deviation * 100 * range[now]) / candles[now].close) return;
        changed = true;
      }
      points.push({ price, side, at });
    };
    const { high, low } = candles[at];
    if (before.every((one) => one.high < high) && after.every((one) => one.high <= high)) meet(high, 1);
    if (before.every((one) => one.low > low) && after.every((one) => one.low >= low)) meet(low, -1);
    const [from, to] = points.slice(-2);
    if (changed && to && from.at !== to.at) drawings.push({ now, from, to, older: points.slice(-12, -2).map((one) => one.price) });
  }
  return drawings;
}

/** Adds up trades, winners, winners by distance and results, week by week. */
class Tally {
  weeks = Array.from({ length: WEEKS }, () => [0, 0, 0, 0, 0]);
  add(week, won, chance, result = 0) {
    [1, +won, chance, result, (1 + result) * (1 - FEE) ** 2 - 1].forEach((value, i) => (this.weeks[week][i] += value));
  }
  sums() {
    return this.weeks.reduce((all, week) => all.map((one, i) => one + week[i]));
  }
  compare() {
    const [trades, won, lucky, result, after] = this.sums(), better = (won - lucky) / trades;
    const margin = 1.96 * Math.sqrt(this.weeks.reduce((sum, week) => sum + ((week[1] - week[2] - better * week[0]) / trades) ** 2, 0));
    return [trades, won / trades, lucky / trades, better, margin, result / trades, after / trades];
  }
  share() {
    const [many, good] = this.sums();
    return [many, good / many, 1.96 * Math.sqrt(this.weeks.reduce((sum, week) => sum + ((week[1] - (good / many) * week[0]) / many) ** 2, 0))];
  }
}

const tallies = new Map(), ends = {};
const tally = (...key) => tallies.get(key.join()) ?? tallies.set(key.join(), new Tally()).get(key.join());

/** Follows the 5-minute candles of one drawing in points of the move. */
function view(five, { from, to }) {
  const size = to.price - from.price, points = (price) => (100 * (to.price - price)) / size;
  return {
    near: (i) => points(size > 0 ? five[i].high : five[i].low),
    deep: (i) => points(size > 0 ? five[i].low : five[i].high),
    close: (i) => points(five[i].close),
    price: (line) => to.price - (line / 100) * size,
  };
}
const close = 1e-9; // a hair's breadth, so that the same price counts as the same in both programs

function trade(five, drawing, count, visit) {
  const { near, deep } = view(five, drawing), start = (drawing.now + 1) * count, many = five.length;
  if (start >= many - 1) return;
  let passed = -Infinity;
  for (let i = (drawing.to.at + 1) * count; i < start; i++) passed = Math.max(passed, deep(i));
  let end = start, deepest = -Infinity;
  const touched = [];
  for (; end < many && near(end) > close; end++) {
    if (deep(end) > deepest) touched.push([end, (deepest = deep(end))]);
    if (deepest >= 100 - close) break;
  }
  const finished = end < many, won = finished && deepest < 100 - close && deep(end) < 100 - close;
  /** The candle that first touches a line that could still be traded, before the price gets back to 0%. */
  const touch = (line) => (passed < line - close ? touched.find(([, depth]) => depth >= line - close)?.[0] : undefined);
  visit({ start, passed, end, won, finished, touch, week: Math.floor(start / WEEK) });
}

for (const coin of Object.keys(COINS)) {
  const five = read(coin), many = five.length, both = "Bitcoin and Ether", own = coin === "bitcoin" ? "Bitcoin" : "Ether";
  for (const [minutes, chart] of Object.entries(CHARTS)) {
    const count = minutes / 5, candles = longer(five, count), closes = candles.map((one) => one.close);
    const slow = average(closes, 200, 2 / 201), strength = rsi(closes), range = averageRange(candles, 14);
    ends[chart] ??= Array(100).fill(0);
    for (const drawing of draw(candles, 3, 10)) {
      const { from, to, older } = drawing, size = to.price - from.price, way = Math.sign(size), { near, deep, close: closing, price } = view(five, drawing);

      // Where the pullback ended, and how far the price went after that
      let i = Math.min((to.at + 1) * count, many - 1), depth = -Infinity;
      const week = Math.floor(Math.min((drawing.now + 1) * count, many - 1) / WEEK);
      for (; i < many; i++) {
        depth = Math.max(depth, deep(i));
        if (near(i) <= close || depth >= 100 - close) break;
      }
      if (i < many - 1 && depth < 100 - close) {
        ends[chart][Math.floor(depth + close)]++;
        let far = near(i), back = i + 1;
        for (; back < many; back++) {
          far = Math.min(far, near(back));
          if (deep(back) >= depth - close) break;
        }
        if (back < many) for (const target of TARGETS) tally("targets", chart, target).add(week, 100 - far >= target - close, depth / (depth + target - 100));
      } else if (i === many - 1 && depth < 100 - close) ends[chart][Math.floor(depth + close)]++;

      trade(five, drawing, count, ({ passed, end, won, finished, touch, week }) => {
        for (const line of LINES) {
          if (finished) for (const group of [both, own]) tally("seen", group, chart, line).add(week, passed >= line - close, 0);
          const at = touch(line);
          if (at === undefined || !finished) continue;
          const gain = Math.abs(((line / 100) * size) / price(line)), loss = Math.abs(((1 - line / 100) * size) / price(line)), result = won ? gain : -loss;
          for (const group of [both, own]) tally("line", group, chart, line).add(week, won, 1 - line / 100, result);

          // Ten points back before ten points on? In the candle that touched the line only its close tells about a return
          let through = deep(at) >= line + 10 - close, returned = closing(at) <= line - 10 + close;
          for (let k = at + 1; k < many && !through && !returned; k++) [through, returned] = [deep(k) >= line + 10 - close, near(k) <= line - 10 + close];
          if (through !== returned) for (const group of [both, own]) tally("bounce", group, chart, line).add(week, returned, 0);

          if (!CONFIRMED.includes(line)) continue;
          const candle = Math.floor(at / count), before = Math.max(candle - 1, 0), signs = [];
          if (way * (closes[before] - slow[before]) > 0) signs.push("with the trend");
          if (older.some((one) => Math.abs((100 * (one - price(line))) / size) <= 2.5)) signs.push("old turning point");
          if (way > 0 ? strength[before] <= 40 : strength[before] >= 60) signs.push("RSI");
          if (inGap(candles, range, drawing, way, price(line))) signs.push("fair value gap");
          if (signs.length > 1) signs.push("two or more of them");
          if (!signs.length) signs.push("none of them");
          signs.push("nothing else");
          for (const sign of signs) tally("confirmed", chart, line, sign, "order").add(week, won, 1 - line / 100, result);
          // The candle has to close back over the line and in the direction of the move, with neither end reached in it
          const closed = closes[candle];
          if (way * (closed - price(line)) > 0 && way * (closed - candles[candle].open) > 0 && end >= (candle + 1) * count) {
            const chance = (closed - from.price) / size, result = won ? Math.abs(to.price - closed) / closed : -Math.abs(closed - from.price) / closed;
            for (const sign of signs) tally("confirmed", chart, line, sign, "candle").add(week, won, chance, result);
          }
        }
        for (const [line, stop, target] of STOPS) {
          const at = touch(line);
          if (at === undefined) continue;
          for (let k = at; k < many; k++) {
            const lost = deep(k) >= stop - close, reached = k > at && near(k) <= target + close;
            if (!lost && !reached) continue;
            const result = lost ? -Math.abs((((stop - line) / 100) * size) / price(line)) : Math.abs((((line - target) / 100) * size) / price(line));
            tally("stops", chart, line, stop, target).add(week, !lost, (stop - line) / (stop - target), result);
            break;
          }
        }
      });
    }
    for (const [deviation, depth] of SETTINGS)
      for (const drawing of draw(candles, deviation, depth))
        trade(five, drawing, count, ({ won, finished, touch, week }) => {
          if (!finished || touch(61.8) === undefined) return;
          const { price } = view(five, drawing), size = Math.abs(drawing.to.price - drawing.from.price);
          tally("settings", chart, deviation, depth).add(week, won, 0.382, ((won ? 0.618 : -0.382) * size) / price(61.8));
        });
  }
}

/** Whether the move left a fair value gap at this price: three candles whose first and third don't meet, and no candle there since. */
function inGap(candles, range, { from, to }, way, price) {
  for (let third = from.at + 2; third <= to.at; third++) {
    const edge = (k, side) => (side > 0 ? candles[k].high : candles[k].low), first = edge(third - 2, way);
    if (way * (edge(third, -way) - first) < range[third] / 4 || way * (price - first) < 0) continue;
    let open = true;
    for (let k = third; k <= to.at && open; k++) open = way * (edge(k, -way) - price) >= 0;
    if (open) return true;
  }
  return false;
}

/** The same tally for one chart, or for all of them together. */
function collect(what, chart, ...rest) {
  const all = new Tally(), group = what === "line" || what === "bounce" || what === "seen" ? [rest.shift()] : [];
  for (const name of chart === "all" ? Object.values(CHARTS) : [chart]) tallies.get([what, ...group, name, ...rest].join())?.weeks.forEach((week, k) => week.forEach((value, i) => (all.weeks[k][i] += value)));
  return all;
}

let worst = 0;
function hold(name, rows, keys, numbers) {
  let largest = 0, values = 0, where = "";
  for (const row of rows) {
    const mine = numbers(row);
    keys.forEach((key, i) => {
      if (row[key] === "") return;
      const gap = Math.abs(row[key] - mine[i]) / Math.max(1, Math.abs(row[key])), off = Number.isNaN(gap) ? Infinity : gap;
      values++;
      if (off > largest) [largest, where] = [off, `${Object.values(row).slice(0, 6).join(", ")}: ${key} ${row[key]}, here ${mine[i]}`];
    });
  }
  worst = Math.max(worst, largest);
  console.log(`${name}: ${values.toLocaleString("en-US")} numbers, the largest difference is ${largest.toFixed(6)}${largest > 0.00001 ? ` (${where})` : ""}`);
}
const real = (rows) => rows.filter((row) => row.prices !== "Pure chance"), result = ["trades", "won", "by_distance", "difference", "margin", "average_trade", "average_trade_after_fees"];
hold("levels.csv", real(published.levels), ["drawings", "already_passed", ...result, "touched_and_clear", "bounced", "bounced_margin"], ({ prices, chart, line }) => [
  ...collect("seen", chart, prices, line).share().slice(0, 2), ...collect("line", chart, prices, line).compare(), ...collect("bounce", chart, prices, line).share()]);
hold("confirmed.csv", real(published.confirmed), result, ({ chart, line, confirmed_by, entry }) => collect("confirmed", chart, line, confirmed_by, entry).compare());
hold("stops.csv", real(published.stops), result, ({ chart, line, stop, target }) => collect("stops", chart, line, stop, target).compare());
hold("settings.csv", real(published.settings), result, ({ chart, deviation, depth }) => collect("settings", chart, deviation, depth).compare());
hold("targets.csv", real(published.targets), ["moves", "reached", "by_distance", "difference", "margin"], ({ chart, target }) => collect("targets", chart, target).compare().slice(0, 5));
hold("ends.csv", published.ends, ["all", ...Object.values(CHARTS)].map((chart) => `bitcoin_and_ether_${chart.replace(" ", "_")}`), ({ from }) => {
  const each = Object.values(CHARTS).map((chart) => ends[chart][from]);
  return [each.reduce((sum, one) => sum + one, 0), ...each];
});
console.log(worst < 0.0005 ? "\nBoth programs agree." : "\nThe programs differ.");
