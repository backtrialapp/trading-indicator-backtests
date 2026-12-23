// The same test worked out a second time, on its own and one candle at a time, so a mistake in one program
// would show up as a difference. Put eurofxref-hist.csv and eth-btc-5-minutes.csv in this folder
// (win_rates.py says where they come from) and run: node check.mjs
import { readFileSync } from "node:fs";

/** Each strategy gets one price at a time and says 1 for buy, -1 for sell and 0 for nothing. */
const average = (length) => {
  let now;
  return (value) => (now = now === undefined ? value : now + (2 / (length + 1)) * (value - now));
};
const crossed = () => {
  let was;
  return (gap) => {
    const side = Math.sign(gap);
    const signal = was !== undefined && side && side !== was ? side : 0;
    was = side;
    return signal;
  };
};
/** Buy on the way back up through the lower line, sell on the way back down through the upper one. */
const comesBack = () => {
  let below, above;
  return (value, lower, upper) => {
    const signal = below && value > lower ? 1 : above && value < upper ? -1 : 0;
    below = value <= lower;
    above = value >= upper;
    return signal;
  };
};
const rsi = (length, lower) => () => {
  let up = 0, down = 0, last;
  const back = comesBack();
  return (price) => {
    const move = last === undefined ? 0 : price - last;
    last = price;
    up += (Math.max(move, 0) - up) / length;
    down += (Math.max(-move, 0) - down) / length;
    return back((100 * up) / (up + down || 1), lower, 100 - lower);
  };
};
const last = (length) => {
  const kept = [];
  return (price) => {
    kept.push(price);
    if (kept.length > length) kept.shift();
    return kept.length === length ? kept : undefined;
  };
};
const mean = (list) => list.reduce((sum, one) => sum + one, 0) / list.length;

const STRATEGIES = {
  "RSI 14, 30 and 70": rsi(14, 30),
  "RSI 2, 10 and 90": rsi(2, 10),
  "Bollinger Bands 20, 2": () => {
    const window = last(20), back = comesBack();
    return (price) => {
      const kept = window(price);
      if (!kept) return 0;
      const middle = mean(kept);
      const spread = 2 * Math.sqrt(mean(kept.map((one) => (one - middle) ** 2)));
      return back(price, middle - spread, middle + spread);
    };
  },
  "MACD 12, 26, 9": () => {
    const [fast, slow, signal, cross] = [average(12), average(26), average(9), crossed()];
    return (price) => {
      const line = fast(price) - slow(price);
      return cross(line - signal(line));
    };
  },
  "EMA 9 and 21": () => {
    const [fast, slow, cross] = [average(9), average(21), crossed()];
    return (price) => cross(fast(price) - slow(price));
  },
  "Golden cross 50 and 200": () => {
    const [fast, slow, cross] = [last(50), last(200), crossed()];
    return (price) => {
      const [a, b] = [fast(price), slow(price)];
      return b ? cross(mean(a) - mean(b)) : 0;
    };
  },
  "Breakout of 20 candles": () => {
    const window = last(21);
    return (price) => {
      const kept = window(price);
      if (!kept) return 0;
      const earlier = kept.slice(0, 20);
      return price > Math.max(...earlier) ? 1 : price < Math.min(...earlier) ? -1 : 0;
    };
  },
};

function walk(prices, strategy) {
  const listen = strategy();
  let held = 0, order = 0, paid = 0;
  const results = [];
  prices.forEach((price, i) => {
    if (order) {
      if (held) results.push(held * (price / paid - 1));
      [held, paid, order] = [order, price, 0];
    }
    const signal = listen(price);
    if (signal && signal !== held && i >= 200 && i + 1 < prices.length) order = signal;
  });
  return results;
}

function read(file) {
  const [head, ...lines] = readFileSync(file, "utf8").trim().split("\n");
  const columns = head.trim().split(",");
  return lines.map((line) => Object.fromEntries(line.split(",").map((cell, i) => [columns[i], cell])));
}
const days = read("eurofxref-hist.csv").filter((day) => day.Date >= "1999-01-01" && day.Date <= "2026-10-31").reverse();
const euro = (day, currency) => (currency === "EUR" ? 1 : Number(day[currency]));
const rows = read("eth-btc-5-minutes.csv");
const coins = (minutes) => ["eth", "btc"].map((name) => rows.filter((_, i) => i % (minutes / 5) === 0).map((row) => Number(row[name])));
const groups = {
  "Currencies, daily": ["EUR/USD", "GBP/USD", "USD/JPY", "USD/CHF", "AUD/USD", "USD/CAD", "NZD/USD"].map((name) => {
    const [bought, paidWith] = name.split("/");
    return days.map((day) => euro(day, paidWith) / euro(day, bought));
  }),
  "Coins, 5-minute": coins(5),
  "Coins, hourly": coins(60),
};

for (const [group, markets] of Object.entries(groups)) {
  console.log(`\n${group}`);
  for (const [name, strategy] of Object.entries(STRATEGIES)) {
    const results = markets.flatMap((prices) => walk(prices, strategy));
    const won = results.filter((result) => result > 0);
    console.log(`  ${name}: ${results.length} trades, ${((100 * won.length) / results.length).toFixed(1)}% won, average trade ${(100 * mean(results)).toFixed(3)}%`);
  }
}
