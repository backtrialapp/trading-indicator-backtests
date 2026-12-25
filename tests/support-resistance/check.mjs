// Does the whole test again in another language, written from the rules in words, and compares every number about Bitcoin and
// Ether in results.csv and trades.csv. The made-up prices of "Pure chance" aren't repeated here. Needs Node 18 or newer and, in
// the same folder: bitcoin-5-minute.csv, ether-5-minute.csv, results.csv, trades.csv.
//
//     node check.mjs
import { readFileSync } from "node:fs";

const CHARTS = [[1, "5 minutes"], [3, "15 minutes"], [12, "1 hour"], [48, "4 hours"], [288, "1 day"]];
const WEEKS = 105;
const table = (name) => readFileSync(new URL(name, import.meta.url), "utf8").trim().split("\n").slice(1).map((line) => line.split(","));

// Counts: group | question | which | chart → for real lines and nobody's lines, cases and hits of each week, and sums of results
const counts = new Map();
function count(groups, question, which, chart, real, at, hit, result) {
  for (const group of groups) for (const name of chart === null ? ["all"] : ["all", chart]) {
    const key = `${group}|${question}|${which}|${name}`;
    let one = counts.get(key);
    if (!one) counts.set(key, (one = [0, 1].map(() => ({ n: 0, hits: 0, before: 0, after: 0, weekN: new Float64Array(WEEKS), weekHits: new Float64Array(WEEKS) }))));
    const side = one[real ? 0 : 1], week = Math.floor(at / 2016);
    side.n++; side.weekN[week]++;
    if (hit) { side.hits++; side.weekHits[week]++; }
    if (result !== undefined) { side.before += result; side.after += (1 + result) * 0.999 * 0.999 - 1; }
  }
}

function study(coin, file, moved, round) {
  const O = [], H = [], L = [], C = [];
  for (const row of table(file)) {
    const [open, high, low, close] = row.slice(-4).map(Number);
    O.push(open); C.push(close);
    H.push(high > open ? high * (1 + moved) : high);
    L.push(low < open ? low * (1 - moved) : low);
  }
  const end = O.length;
  const groupsAt = (at) => ["Bitcoin and Ether", coin, at < 365 * 288 ? "October 2024 to September 2025" : "October 2025 to September 2026"];

  const bigger = (size) => {
    const c = { o: [], h: [], l: [], c: [], step: [] };
    for (let i = 0; i + size <= end; i += size) {
      let high = -Infinity, low = Infinity;
      for (let j = i; j < i + size; j++) { if (H[j] > high) high = H[j]; if (L[j] < low) low = L[j]; }
      c.o.push(O[i]); c.h.push(high); c.l.push(low); c.c.push(C[i + size - 1]);
    }
    let average = 0;
    for (let i = 0; i < c.o.length; i++) {
      const range = i ? Math.max(c.h[i], c.c[i - 1]) - Math.min(c.l[i], c.c[i - 1]) : c.h[0] - c.l[0];
      average = i < 14 ? (average * i + range) / (i + 1) : (average * 13 + range) / 14;
      c.step.push(average);
    }
    return c;
  };

  // up = the line lies above the price, so "on" means higher
  const reaches = (at, price, above) => (above ? H[at] >= price : L[at] <= price);
  const closedAt = (at, price, above) => (above ? C[at] >= price : C[at] <= price);

  // Which of two prices comes first from candle `from` on? "on", "back", "both" in one candle, or "none"
  const firstOf = (from, on, back, up) => {
    for (let i = from; i < end; i++) {
      const a = reaches(i, on, up), b = reaches(i, back, !up);
      if (a || b) return [a && b ? "both" : a ? "on" : "back", i];
    }
    return ["none", end];
  };
  // The candle that touches a line may already go through, or close far enough back
  const afterTouch = (at, on, back, up) => {
    const a = reaches(at, on, up), b = closedAt(at, back, !up);
    if (a || b) return [a && b ? "both" : a ? "on" : "back", at];
    return firstOf(at + 1, on, back, up);
  };
  const lineTrade = (at, price, step, up) => {
    const way = up ? 1 : -1, [first] = afterTouch(at, price + way * step, price - 2 * way * step, up);
    return first === "none" ? null : first === "back" ? (2 * step) / price : -step / price;
  };
  const waitFor = (from, until, price, above) => { for (let i = from; i < Math.min(until, end); i++) if (reaches(i, price, above)) return i; return -1; };

  function testLine({ where, price, up, from, until, real, size, chart, big, tests, labels, zone, away }) {
    const way = up ? 1 : -1;
    for (let number = 1; number <= tests; number++) {
      const at = waitFor(from, until, price, up);
      if (at < 0) return;
      const step = big.step[Math.floor(at / size) - 1], groups = groupsAt(at);
      const [first, when] = afterTouch(at, price + way * step, price - way * step, up);
      const clear = first === "on" || first === "back", bounced = first === "back";
      if (labels) { if (clear) for (const label of labels) count(groups, "bounced", label, chart, real, at, bounced); }
      else {
        if (clear) {
          if (number === 1) {
            count(groups, "bounced", "first test", chart, real, at, bounced);
            for (const side of real ? ["short of", "beyond"] : [where]) if (side) count(groups, "bounced", `first test, random lines ${side} the real one`, null, real, at, bounced);
            count(groups, "bounced", `first test, ${up ? "resistance" : "support"}`, null, real, at, bounced);
            count(groups, "bounced", `zone with ${zone === 0 ? "no" : zone < 3 ? zone : "3 or more"} other turning points`, null, real, at, bounced);
            count(groups, "bounced", `the price had gone ${away < 2 ? "less than 2" : away < 4 ? "2 to 4" : "4 or more"} steps away`, null, real, at, bounced);
          } else count(groups, "bounced", `test ${number}`, null, real, at, bounced);
        }
        if (number === 1) {
          const gain = lineTrade(at, price, step, up);
          if (gain !== null) count(groups, "trade", "order at the line, first test", chart, real, at, gain > 0, gain);
          // Waiting for the candle to close on the right side and in the right colour
          const j = Math.floor(at / size), next = (j + 1) * size;
          if (next < end && way * (price - big.c[j]) > 0 && way * (big.o[j] - big.c[j]) > 0) {
            const entry = big.c[j], s = big.step[j], then = groupsAt(next);
            const [turned] = firstOf(next, entry + way * s, entry - way * s, up), [paid] = firstOf(next, entry + way * s, entry - 2 * way * s, up);
            if (turned === "on" || turned === "back") count(then, "bounced", "first test, after a candle that turns", null, real, next, turned === "back");
            if (paid !== "none") count(then, "trade", "after a candle that turns, first test", chart, real, next, paid === "back", paid === "back" ? (2 * s) / entry : -s / entry);
          }
        }
        if (first === "on" && when + 1 < end) {
          const again = waitFor(when + 1, until, price, !up);
          if (again >= 0) {
            const s = big.step[Math.floor(again / size) - 1], [then] = afterTouch(again, price - way * s, price + way * s, !up);
            if (then === "on" || then === "back") count(groupsAt(again), "held after a breakout", "broken line, first return", chart, real, again, then === "back");
            const gain = lineTrade(again, price, s, !up);
            if (gain !== null) count(groupsAt(again), "trade", "order at a broken line, first return", chart, real, again, gain > 0, gain);
          }
        }
      }
      if (!bounced) return;
      from = when + 1;
    }
  }

  // The same count from a price that lies some steps before the line, fixed when the line appears
  function beforeLine({ where, price, up, away, known, from, until, real, size, chart, big, label, zone }) {
    const way = up ? 1 : -1;
    for (const early of [0.25, 0.5, 0.75, 1, 1.5, 2]) {
      if (!(away > early)) continue;
      const here = price - way * early * big.step[known], at = waitFor(from, until, here, up);
      if (at < 0) continue;
      const step = big.step[Math.floor(at / size) - 1], groups = groupsAt(at), [first] = afterTouch(at, here + way * step, here - way * step, up);
      const say = (which, name) => count(groups, "turned back", which, name, real, at, first === "back");
      if (first === "on" || first === "back") {
        if (label) { if (early === 1) say(`1 step before: ${label}`, chart); }
        else {
          say(`${early} step${early > 1 ? "s" : ""} before the line`, early === 1 ? chart : null);
          if (early === 1) {
            for (const side of real ? ["short of", "beyond"] : [where]) if (side) say(`1 step before the line, random lines ${side} the real one`, null);
            say(`1 step before ${up ? "resistance" : "support"}`, null);
            say(`1 step before a zone with ${zone === 0 ? "no" : zone < 3 ? zone : "3 or more"} other turning points`, null);
          }
        }
      }
      if (early === 1 && !label) {
        const gain = lineTrade(at, here, step, up);
        if (gain !== null) count(groups, "trade", "order one step before the line", chart, real, at, gain > 0, gain);
        if (gain !== null) for (const side of real ? ["short of", "beyond"] : [where]) if (side) count(groups, "trade", `order one step before the line, random lines ${side} the real one`, null, real, at, gain > 0, gain);
      }
    }
  }

  function breakout({ price, up, known, real, size, chart, big }) {
    const way = up ? 1 : -1, many = big.c.length;
    let j = known + 1;
    while (j < many && !(up ? big.c[j] > price : big.c[j] < price)) j++;
    if (j + 21 >= many) return;
    const backIn = (candles) => { for (let k = 1; k <= candles; k++) if (up ? big.c[j + k] <= price : big.c[j + k] >= price) return true; return false; };
    const step = big.step[j], beyond = (way * (big.c[j] - price)) / step, start = (j + 1) * size, entry = O[start], groups = groupsAt(start);
    const sizes = beyond < 0.25 ? "closed up to a quarter step beyond" : beyond < 0.5 ? "closed a quarter to half a step beyond" : beyond < 1 ? "closed half to one step beyond" : "closed one step or more beyond";
    const say = (question, hit) => { count(groups, question, "any close beyond the line", chart, real, start, hit); count(groups, question, sizes, null, real, start, hit); };
    say("false breakout within 5 candles", backIn(5));
    say("false breakout within 20 candles", backIn(20));
    say("came back to the line within 20 candles", waitFor(start, start + 20 * size, price, !up) >= 0);
    const [first] = firstOf(start, entry + way * step, entry - way * step, up);
    if (first === "on" || first === "back") say("went on", first === "on");
    const [paid] = firstOf(start, entry + 2 * way * step, entry - way * step, up);
    if (paid !== "none") {
      const gain = paid === "on" ? (2 * step) / entry : -step / entry;
      count(groups, "trade", "breakout", chart, real, start, gain > 0, gain);
      if (beyond >= 1) count(groups, "trade", "breakout, closed one step or more beyond", chart, real, start, gain > 0, gain);
    }
  }

  // Ten more lines for each, with the distance of the lines 97, 194 ... places later on the same side
  const withNobody = (lines, big) => {
    const all = [];
    for (const up of [true, false]) {
      const mine = lines.filter((line) => line.up === up);
      for (const line of mine) line.away = ((up ? 1 : -1) * (line.price - big.c[line.known])) / big.step[line.known];
      mine.forEach((line, i) => {
        all.push({ ...line, real: true });
        for (let k = 1; k <= 10; k++) {
          const away = mine[(i + 97 * k) % mine.length].away, where = away < line.away ? "short of" : away > line.away ? "beyond" : "";
          all.push({ ...line, away, where, price: big.c[line.known] + (up ? 1 : -1) * away * big.step[line.known], real: false });
        }
      });
    }
    return all;
  };

  for (const [size, chart] of CHARTS) {
    const big = bigger(size), lines = [];
    for (let i = 10; i + 10 < big.c.length; i++) {
      let top = true, bottom = true;
      for (let k = 1; k <= 10; k++) {
        if (big.h[i - k] >= big.h[i] || big.h[i + k] > big.h[i]) top = false;
        if (big.l[i - k] <= big.l[i] || big.l[i + k] < big.l[i]) bottom = false;
      }
      if (i + 10 < 14) continue;
      if (bottom) lines.push({ known: i + 10, up: false, price: big.l[i] });
      if (top) lines.push({ known: i + 10, up: true, price: big.h[i] });
    }
    for (const line of withNobody(lines, big)) {
      let zone = line.real ? -1 : 0; // without the line itself
      for (const other of near(lines, line.known)) if (Math.abs(other.price - line.price) <= big.step[line.known] / 2) zone++;
      testLine({ ...line, zone, from: (line.known + 1) * size, until: end, size, chart, big, tests: 5 });
      beforeLine({ ...line, zone, from: (line.known + 1) * size, until: end, size, chart, big });
      breakout({ ...line, size, chart, big });
    }
  }

  const hours = bigger(12);
  for (const [label, length] of [["yesterday", 288], ["last week", 2016]]) {
    const old = bigger(length), lines = [];
    for (let i = 1; i < old.c.length; i++) for (const up of [true, false]) lines.push({ known: (i * length) / 12 - 1, up, price: up ? old.h[i - 1] : old.l[i - 1] });
    for (const line of withNobody(lines, hours)) {
      const all = { ...line, from: (line.known + 1) * 12, until: (line.known + 1) * 12 + length, size: 12, chart: "1 hour", big: hours };
      testLine({ ...all, tests: 1, labels: [label] });
      beforeLine({ ...all, label });
    }
  }
  for (const [label, apart] of [["round numbers", round], ["very round numbers", 5 * round]]) {
    for (let day = 1; day < Math.floor(end / 288); day++) for (let tenth = 0; tenth < 10; tenth++) {
      const known = day * 24 - 1, shift = (tenth * apart) / 10, under = Math.floor((hours.c[known] - shift) / apart) * apart + shift;
      for (const up of [true, false]) {
        const price = up ? under + apart : under, away = Math.abs(price - hours.c[known]) / hours.step[known];
        const all = { price, up, away, known, from: day * 288, until: day * 288 + 288, real: tenth === 0, size: 12, chart: "1 hour", big: hours };
        testLine({ ...all, tests: 1, labels: [label] });
        beforeLine({ ...all, label });
      }
    }
  }
}

// The turning points that came onto the chart within the last 200 candles
function near(lines, known) {
  let low = 0, high = lines.length;
  while (low < high) { const middle = (low + high) >> 1; if (lines[middle].known <= known - 200) low = middle + 1; else high = middle; }
  const found = [];
  for (let i = low; i < lines.length && lines[i].known <= known; i++) found.push(lines[i]);
  return found;
}

study("Bitcoin", "bitcoin-5-minute.csv", 0.00025, 1000);
study("Ether", "ether-5-minute.csv", 0.0005, 100);

let same = 0, other = 0;
function compare(name, mine, theirs, digits = 2e-6) {
  if (Math.abs(mine - Number(theirs)) <= digits) same++;
  else if (++other <= 20) console.log("DIFFERENT", name, mine, theirs);
}
const margin = ([a, b]) => {
  let sum = 0;
  for (let w = 0; w < WEEKS; w++) sum += ((a.weekHits[w] - (a.hits / a.n) * a.weekN[w]) / a.n - (b.weekHits[w] - (b.hits / b.n) * b.weekN[w]) / b.n) ** 2;
  return 1.96 * Math.sqrt(sum);
};
let rows = 0;
for (const [file, trade] of [["results.csv", false], ["trades.csv", true]]) for (const row of table(file)) {
  const cells = row.join(",").match(/("[^"]*"|[^,]*)(,|$)/g).map((cell) => cell.replace(/,$/, "").replaceAll('"', ""));
  if (cells[0] === "Pure chance") continue;
  const [group, question, which, chart, ...numbers] = trade ? [cells[0], "trade", ...cells.slice(1)] : cells;
  // Lines of one day or week are listed under the 1-hour chart; everything that isn't split by chart is under "all"
  const key = `${group}|${question}|${which}|${chart}`, one = counts.get(key);
  rows++;
  if (!one) { other++; console.log("MISSING", key); continue; }
  const [a, b] = one, name = key;
  [a.n, a.hits / a.n, b.n, b.hits / b.n, a.hits / a.n - b.hits / b.n, margin(one)].forEach((value, i) => compare(name, value, numbers[i]));
  if (trade) [a.before / a.n, a.after / a.n, b.before / b.n, b.after / b.n].forEach((value, i) => compare(name, value, numbers[6 + i]));
}
console.log(`${rows} rows: ${same.toLocaleString("en")} numbers the same, ${other} different`);
process.exit(other ? 1 : 0);
