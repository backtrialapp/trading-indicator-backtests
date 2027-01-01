# Popular trading advice, tested in the open

"Keep RSI at 14." "The silver bullet hour wins." "Ask ChatGPT for the best settings." We took advice like this and tested it on real prices.

Here are fifteen tests with everything they need: the programs, the results and the prices. You can run any of them again with one command. Each one was worked out twice, by two separate programs in Python and JavaScript, so that a mistake in one of them shows up. `printed.txt` next to each test holds everything it printed.

![Ten trading indicators on 5-minute charts of Bitcoin and Ether. Bollinger Bands were right 53.6% of the time, RSI 53.2%, the Stochastic 53.1%, Ichimoku 49.2%, MACD 49.1%, the 9 and 21 EMA 49.0%, the golden cross 49.0%, Parabolic SAR 48.9%, Supertrend 48.2% and ADX 47.5%.](images/ten-indicators.png)

## What came out

Wherever it says "made money", every order cost a fee of 0.1%.

| Question | What we found | Files |
|---|---|---|
| [Which indicator is right most often?](https://backtrial.com/most-accurate-trading-indicator) | On 5-minute charts Bollinger Bands were right 53.6% of the time, RSI 53.2% and the Stochastic 53.1%. Seven trend followers got 47.5% to 49.2%. None of the ten made money on charts up to an hour. | [indicators](tests/indicators) |
| [What are the best RSI settings?](https://backtrial.com/best-rsi-settings) | Of 2,009 settings, 3 made money on 5-minute Bitcoin in both years, and 5 on Ether. | [rsi-settings](tests/rsi-settings) |
| [What are the best MACD settings?](https://backtrial.com/best-macd-settings) | None of 18,036 settings made money on either coin, on a 5-minute, 15-minute or hourly chart. | [macd-settings](tests/macd-settings) |
| [What are the best EMA crossover settings?](https://backtrial.com/best-ema-crossover-settings) | The best pair of 1999 to 2012 lost money from 2013 to 2026 in all seven currency pairs. None of 3,277 pairs made money on 5-minute coin charts. | [ema-settings](tests/ema-settings) |
| [What are the best Bollinger Bands settings?](https://backtrial.com/best-bollinger-bands-settings) | On 5-minute charts, no setting that buys at the lower band made money in both years. Six that trade the breakout did, out of 2,016. | [bollinger-settings](tests/bollinger-settings) |
| [What are the best Supertrend settings?](https://backtrial.com/best-supertrend-settings) | None of 2,346 settings made money on 5 or 15-minute charts. On hourly charts a few did it in both years, all with a multiplier of about 5 or 6. | [supertrend-settings](tests/supertrend-settings) |
| [Which strategy has the highest win rate?](https://backtrial.com/highest-win-rate-trading-strategy) | RSI won 66% of its trades. On made-up prices that move by pure chance it wins almost as often. | [win-rates](tests/win-rates) |
| [Which risk to reward ratio is best?](https://backtrial.com/risk-reward-ratio-win-rate) | None. 20.6 million trades without any signal won 50.0% at 1:1, 34.4% at 1:2 and 26.9% at 1:3. That is very close to what you need to break even, before fees. | [risk-reward](tests/risk-reward) |
| [How often do ICT and SMC trades win?](https://backtrial.com/ict-smc-win-rate) | With the target twice as far away as the stop, fair value gaps won 36%, and order blocks and the silver bullet 35%. The same trades without a signal won 34% to 36%. | [ict-smc](tests/ict-smc) |
| [ChatGPT or Claude for backtesting?](https://backtrial.com/chatgpt-vs-claude-for-trading) | With every rule written down, both coding tools were right to the cent, 10 times out of 10. Asked in everyday words, their answers opened differently. All 60 answers are here. | [chatgpt-vs-claude](tests/chatgpt-vs-claude) |
| [Are DCA bots profitable?](https://backtrial.com/are-dca-bots-profitable) | Mostly not. We started 732 bots with 3Commas' ready-made settings, one on each coin every day for a year. A year after its start, 35% of them were in profit, although every deal they closed was a win. The loss sits in the deal that is still open. We also tried 600 settings: the best one of the first year lost money in the second, on both coins. | [dca-bots](tests/dca-bots) |
| [Does support and resistance work?](https://backtrial.com/does-support-and-resistance-work) | No better than random lines. When the price came back to an old high or low, it turned there 43.9% of the time. At random lines it was 46.3%. 56% of breakouts were false within five candles, and 57.5% at random lines. None of six ways to trade the lines made money, all charts taken together. | [support-resistance](tests/support-resistance) |
| [Does Fibonacci retracement work?](https://backtrial.com/does-fibonacci-retracement-work) | No better than any other line. An order at the 61.8% level won 38.3% of 14,709 trades, and pure chance gives 38.2%. The price bounced there in 46.8% of cases, and just as often at 56%, a line nobody draws. We tried 82 levels between 20% and 95%: none beat chance by more than luck explains, and after fees all of them lost money. | [fibonacci](tests/fibonacci) |
| [Are grid bots profitable?](https://backtrial.com/are-grid-bots-profitable) | Not on average. We started 718 usual bots, 20 grids from 10% below the price to 10% above it, one on each coin every day for a year. A year after its start, every one of them showed a "grid profit", 12.8% on average, but only 46.2% had made money, and the average bot lost 5.8%. Holding the coin lost 13.5%. On made-up prices that move by pure chance, 55.4% of the bots end in profit, so one year can't show whether they are better or worse than chance. | [grid-bots](tests/grid-bots) |
| [Is crypto scalping profitable?](https://backtrial.com/is-crypto-scalping-profitable) | Even with the direction known in advance, only 14.1% of 419,498 five-minute Bitcoin and Ether moves left a profit after a 0.1% fee each way. After a move of at least 0.5%, that rose to 55.9% of 8,062 moves. Could the last move tell us which way to go? Following it lost $1.97 per $1,000 on average, reversing it lost $2.03 and a coin toss lost $2.00. | [scalping](tests/scalping) |

## Run it yourself

```
pip install numpy
python3 run.py indicators
```

```
indicators: Which of ten indicators is right most often?
  indicators.py: done in 7 seconds
  check.mjs: done in 7 seconds
  results.csv: same as published (1,624 values)
  pairs.csv: same as published (3,372 values)

Everything matches.
```

`python3 run.py` lists the tests, and `python3 run.py all` runs them one after the other, which takes fifteen to thirty minutes. It needs Python 3.9 or newer. With Node installed, the second program runs too. The tests of DCA bots and grid bots need Node 20 or newer, because there the first program is in JavaScript.

To test your own idea, copy a program from `tests`, put it next to the price files and change the rule.

## The prices

Everything in [`prices`](prices), from 1 October 2024 to 30 September 2026, in UTC and without a gap.

| File | Rows | Columns |
|---|---|---|
| `bitcoin-5-minute.csv`, `ether-5-minute.csv` | 210,240 each | time, open, high, low, close |
| `bitcoin-15-minute.csv`, `ether-15-minute.csv` | 70,080 each | the same |
| `bitcoin-1-hour.csv`, `ether-1-hour.csv` | 17,520 each | the same |
| `bitcoin-1-day.csv`, `ether-1-day.csv` | 730 each | the same |
| `eth-btc-5-minutes.csv` | 210,241 | time, block, eth, btc (one price of each coin) |
| `eurofxref-hist.csv` | 7,163 | daily exchange rates of the European Central Bank since 1999, unchanged |

The coin prices come from the trades in two pools of Uniswap, an exchange that runs on the Ethereum blockchain. So you don't have to trust us: `check_candles.py` compares any candle with the blockchain.

```
cd prices
python3 check_candles.py 20
```

Good to know before you use them:

- The candles are calmer than on a big exchange. Compared with Coinbase, the 5-minute ones are about 20% shorter for Bitcoin and 35% for Ether. A stop close to the price may be hit less often here.
- There is no volume in them.
- In the crash of 10 October 2025 both prices were up to 13% below Coinbase for about 40 minutes.

[More about how they were made](https://backtrial.com/free-historical-data-for-backtesting)

## What this can't tell you

- It is two coins over two years, and seven currency pairs. Shares and gold can behave differently.
- A program follows the rule to the letter. Many traders use an indicator to confirm what they see, and that can't be tested this way.
- It is for learning. Nothing here is financial advice.

## Who made this

We make [Backtrial](https://backtrial.com), a backtesting tool that isn't open yet. So we have an interest in this subject, and that is why every file is here. AI helped us write the programs and the texts.

Found a mistake? Please open an issue.

## Use it for anything

Everything is [CC0](LICENSE): copy it, change it, sell it. If you write about a test, a link to its page helps others check it.

One exception: `prices/eurofxref-hist.csv` belongs to the [European Central Bank](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html). You may use it freely if you name the bank as the source and say what you changed.
