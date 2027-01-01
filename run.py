"""Runs any of these tests again on your computer and compares the outcome with the published results.

    python3 run.py                 lists the tests
    python3 run.py indicators      runs one
    python3 run.py all             runs every one, one after the other (fifteen to thirty minutes)

Needs Python 3.9 or newer with numpy. If Node is installed too, the second program of each test runs as well.
dca-bots and grid-bots are the other way round: their first program is in JavaScript, so they need Node 20 or newer.
Nothing in this folder is changed: everything happens in a temporary copy.
"""
import csv
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CANDLES = ["bitcoin-5-minute.csv", "ether-5-minute.csv"]
ONE_PRICE = ["eth-btc-5-minutes.csv"]
RATES = ["eurofxref-hist.csv"]

# test: (what it asks, price files, Python programs, JavaScript programs, files to compare)
TESTS = {
    "indicators": ("Which of ten indicators is right most often?", CANDLES + RATES, ["indicators.py"], ["check.mjs"], ["results.csv", "pairs.csv"]),
    "rsi-settings": ("What are the best RSI settings?", ONE_PRICE + RATES, ["rsi_settings.py"], ["check.mjs"], ["results.csv"]),
    "macd-settings": ("What are the best MACD settings?", ONE_PRICE + RATES, ["macd_settings.py"], ["check.mjs"], ["results.csv"]),
    "ema-settings": ("What are the best EMA crossover settings?", ONE_PRICE + RATES, ["ema_settings.py"], ["check.mjs"], ["results.csv", "results-coins.csv"]),
    "bollinger-settings": ("What are the best Bollinger Bands settings?", ONE_PRICE + RATES, ["bollinger_settings.py"], ["check.mjs"], ["results.csv"]),
    "supertrend-settings": ("What are the best Supertrend settings?", CANDLES, ["supertrend_settings.py"], ["check.mjs"], ["results.csv"]),
    "win-rates": ("How often do seven well-known strategies win?", ONE_PRICE + RATES, ["win_rates.py"], ["check.mjs"], ["results.csv"]),
    "risk-reward": ("Which risk to reward ratio is best?", CANDLES, ["risk_reward.py"], ["check.mjs"], ["results.csv"]),
    "ict-smc": ("How often do ICT and SMC trades win?", CANDLES, ["ict_smc.py"], ["check.mjs"], ["results.csv"]),
    "chatgpt-vs-claude": ("ChatGPT or Claude? The right answers, worked out", [], ["right_answer.py", "random_prices.py", "best_settings.py"], ["right_answer.mjs"], ["random-prices.csv"]),
    "dca-bots": ("Are DCA and martingale bots profitable?", CANDLES, ["check.py"], ["dca-bots.mjs"],
                 ["bots.csv", "chance.csv", "variants.csv", "crash.csv", "crash-moved.csv", "weather.csv", "settings.csv", "weekly.csv", "borrowed.csv", "doubling.csv", "deals.csv", "example.csv"]),
    "support-resistance": ("Does support and resistance work, compared with random lines?", CANDLES, ["levels.py", "variants.py"], ["check.mjs"], ["results.csv", "trades.csv", "variants.csv"]),
    "fibonacci": ("Does Fibonacci retracement work, compared with lines nobody draws?", CANDLES, ["fibonacci.py", "touches.py"], ["check.mjs"],
                  ["levels.csv", "ends.csv", "confirmed.csv", "stops.csv", "settings.csv", "targets.csv", "touches.csv"]),
    "grid-bots": ("Are grid bots profitable, compared with holding and with chance?", CANDLES, ["check.py"], ["grid-bots.mjs"],
                  ["bots.csv", "chance.csv", "variants.csv", "weather.csv", "settings.csv", "borrowed.csv", "example.csv"]),
    "scalping": ("Is crypto scalping profitable after fees?", CANDLES, ["scalping.py"], ["check.mjs"], ["results.csv"]),
}
NODE_FIRST = {"dca-bots", "grid-bots"}  # here the program in JavaScript makes the results, and the one in Python checks them


def same(ours, theirs):
    """Equal, or numbers that differ only in how the last digit was rounded."""
    if ours == theirs:
        return True
    try:
        return abs(float(ours) - float(theirs)) <= 1.01 * 10 ** -len(theirs.partition(".")[2])
    except ValueError:
        return False


def compare(new, published):
    with open(new, newline="") as a, open(published, newline="") as b:
        ours, theirs = list(csv.reader(a)), list(csv.reader(b))
    if [len(row) for row in ours] != [len(row) for row in theirs]:
        return "has a different number of rows or columns"
    wrong = sum(not same(x, y) for one, two in zip(ours, theirs) for x, y in zip(one, two))
    return f"{wrong} values differ" if wrong else f"same as published ({sum(map(len, theirs)):,} values)"


def run(name):
    question, prices, python, node, results = TESTS[name]
    print(f"\n{name}: {question}", flush=True)
    if name in NODE_FIRST and not shutil.which("node"):
        print("  NOT RUN: this test needs Node 20 or newer")
        return None
    good = True
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        shutil.copytree(HERE / "tests" / name, work, dirs_exist_ok=True)
        for file in prices:
            shutil.copy(HERE / "prices" / file, work)
        for file in results:
            (work / file).unlink()
        commands = [[sys.executable, file] for file in python]
        if shutil.which("node"):
            commands += [["node", file] for file in node]
        if name in NODE_FIRST:
            commands.reverse()
        for command in commands:
            start = time.time()
            done = subprocess.run(command, cwd=work, capture_output=True, text=True)
            print(f"  {command[1]}: {'done' if done.returncode == 0 else 'FAILED'} in {time.time() - start:.0f} seconds", flush=True)
            if done.returncode:
                print(done.stderr[-2000:])
                return False
            if len(sys.argv) > 2 and sys.argv[2] == "--show":
                print(done.stdout)
            if command[1] == "check.py":
                print(f"  {done.stdout.strip().splitlines()[-1]}", flush=True)
                good &= done.stdout.strip().endswith(", 0 different")
        for file in results:
            verdict = compare(work / file, HERE / "tests" / name / file)
            good &= verdict.startswith("same")
            print(f"  {file}: {verdict}", flush=True)
    return good


if __name__ == "__main__":
    wanted = sys.argv[1] if len(sys.argv) > 1 else ""
    if wanted != "all" and wanted not in TESTS:
        print(__doc__)
        for name, (question, *_) in TESTS.items():
            print(f"  {name:<20} {question}")
        sys.exit(1 if wanted else 0)
    outcomes = [run(name) for name in (TESTS if wanted == "all" else [wanted])]
    if False in outcomes:
        print("\nSomething differs. Please open an issue and paste the lines above.")
    elif None in outcomes:
        print("\nNot everything was run, see above." + (" The rest matches." if True in outcomes else ""))
    else:
        print("\nEverything matches.")
    sys.exit(0 if all(outcomes) else 1)
