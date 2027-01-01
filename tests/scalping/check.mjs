// Does the last five-minute move help a scalper? Independent event-by-event check.
// Node 22: node check.mjs after scalping.py. Put both *-5-minute.csv files beside
// this program or in ../prices. Compares every result, including the weekly margins.
import { existsSync, readFileSync } from "node:fs";
import assert from "node:assert/strict";

const windows = [5, 15, 30, 60, 240, 1440];
const cases = [
  ...windows.map(minutes => [minutes, 0, 1, 10]),
  [5, 40, 1, 10], [5, 50, 1, 10], [5, 60, 1, 10], [5, 50, 2, 10],
  [5, 0, 1, 5], [5, 0, 1, 2], [5, 50, 1, 5], [5, 50, 1, 2],
];
const start = Date.UTC(2024, 9, 1);
const groups = new Map();
for (const coin of ["bitcoin", "ether"]) {
  const file = coin + "-5-minute.csv";
  const records = readFileSync(existsSync(file) ? file : "../prices/" + file, "utf8").trim().split(/\r?\n/).slice(1);
  assert.equal(records.length, 730 * 288);
  const bars = records.map((line, i) => {
    const [time, a, , , b] = line.split(",");
    assert.equal(Date.parse(time.replace(" ", "T") + "Z"), start + 300000 * i);
    return { date: time.slice(0, 10), open: Math.round(+a * 100), close: Math.round(+b * 100) };
  });
  for (const [minutes, threshold, lag, fee] of cases) {
    const step = minutes / 5;
    for (let i = 0; i < bars.length; i += step) {
      if (i - lag < 200 || bars[i].date === "2025-10-10" || bars[i - 2].date === "2025-10-10") continue;
      // Require both candidate entry times to be usable for the delay test.
      if (threshold === 50) {
        const immediate = i - lag + 1;
        if (!bars[immediate + 1] || bars[immediate + 1].date === "2025-10-10" ||
            bars[immediate - 2].date === "2025-10-10") continue;
      }
      const prev = bars[i - lag], delta = prev.close - prev.open;
      if (10000 * Math.abs(delta) < threshold * prev.open) continue;
      const a = bars[i].open, b = bars[i + step - 1].close;
      const cost = (a + b) * fee / 10000, units = 1000 / a;
      const follow = (b - a) * (delta < 0 ? -1 : 1);
      const best = Math.abs(b - a);
      // Average the two equally likely cash flows, including their exit costs.
      const values = [1, best * units, (best - cost) * units, +(best > cost),
        follow * units, (follow - cost) * units, +(follow > cost),
        (-follow - cost) * units, +(-follow > cost),
        ((a - b - cost) + (b - a - cost)) * units / 2, +(best > cost) / 2,
        +(best * prev.open > Math.abs(delta) * a)];
      const week = Math.floor(i / 2016);
      const slices = ["both", coin + (bars[i].date < "2025-10-01" ? "-1" : "-2")];
      // The short holds also have a matched comparison at every 60-minute start.
      if (minutes < 60 && threshold === 0 && fee === 10 &&
          new Date(start + i * 300000).getUTCMinutes() === 0) {
        slices.push(...slices.map(name => "hourly-" + name));
      }
      for (const slice of slices) {
        const key = [minutes, threshold, lag, fee, slice].join(",");
        if (!groups.has(key)) groups.set(key, new Map());
        const weeks = groups.get(key);
        if (!weeks.has(week)) weeks.set(week, values.map(() => 0));
        const bucket = weeks.get(week);
        for (let j = 0; j < values.length; j++) bucket[j] += values[j];
      }
    }
  }
}
for (const threshold of [0, 50]) {
  const key = [5, threshold, 1, 10].join(",");
  const weeks = new Map(groups.get(key + ",both"));
  const top = [...weeks].sort(([, a], [, b]) => b[1] / b[0] - a[1] / a[0])[0][0];
  weeks.delete(top);
  groups.set(key + ",omit-" + top, weeks);
}

const [header, ...lines] = readFileSync("results.csv", "utf8").trim().split(/\r?\n/);
assert.equal(header, "minutes,prior_bp,lag_bars,fee_bp,group,n,weeks,perfect_gross,perfect_net,perfect_wins,follow_gross,follow_net,follow_wins,reverse_net,reverse_wins,random_net,random_wins,larger,perfect_net_margin,follow_net_margin,follow_vs_random_margin,perfect_wins_margin");
assert.equal(lines.length, groups.size);
let checked = 0;
for (const line of lines) {
  const fields = line.split(","), key = fields.splice(0, 5).join(",");
  assert(groups.has(key), key);
  const weeks = [...groups.get(key).values()];
  groups.delete(key);
  const totals = weeks.reduce((sum, row) => sum.map((v, i) => v + row[i]));
  const n = totals[0], w = weeks.length;
  const margin = j => {
    const average = totals[j] / n;
    const ss = weeks.reduce((s, row) => s + (row[j] - average * row[0]) ** 2, 0);
    return 1.96 * Math.sqrt(ss * w / (w - 1)) / n;
  };
  const expected = [n, w, ...totals.slice(1).map(v => v / n), margin(2), margin(5), margin(4), margin(3)];
  assert.equal(fields.length, expected.length);
  fields.forEach((v, i) => {
    assert(v && Math.abs(Number(v) - expected[i]) < 1e-8, key + " " + i + ": " + v + " vs " + expected[i]);
    checked++;
  });
}
assert.equal(groups.size, 0);
console.log(lines.length, "rows and", checked, "results agree.");
