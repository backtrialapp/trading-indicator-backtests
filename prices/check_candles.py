"""Checks our Bitcoin and Ether candles against the Ethereum blockchain they were read from.

Needs Python and nothing else. Put these three files from https://backtrial.com/tests/prices/ in the same folder:
bitcoin-5-minute.csv, ether-5-minute.csv and eth-btc-5-minutes.csv (it says which blocks belong to which 5 minutes). Then run:

    python3 check_candles.py         20 random candles
    python3 check_candles.py 100     as many as you like

Both prices come from Uniswap pools, where every trade is on record:
  ether     the USDC/WETH 0.05% pool, 0x88e6A0c2dDD26FEEb64F039a2c41296FcB3f5640
  bitcoin   the WBTC/WETH 0.05% pool, 0x4585FE77225b41b697C938B018E2Ac67Ac5a20c0, times the ether price
A candle opens at the price in force when it starts. Its high and low are the highest and lowest price at the end of
any block in it, so a jump that is undone within the same block doesn't count. Neither does a price that lasted one
block, 12 seconds, and was more than half a percent away from the price before it and the price after it: that is one
large trade pushing the pool until the next one puts it right. If the candle happens to end on it, it stays.
"""
import csv
import json
import random
import sys
import time
import urllib.request

# Free public nodes that remember old trades. Any other archive node works too.
NODES = ["https://ethereum-public.nodies.app", "https://mainnet.gateway.tenderly.co", "https://eth.drpc.org"]
ETHER = "0x88e6a0c2ddd26feeb64f039a2c41296fcb3f5640"
BITCOIN = "0x4585fe77225b41b697c938b018e2ac67ac5a20c0"
SLOT0 = "0x3850c7bd"  # the pools' question slot0(). The first number of the answer is the square root of the price
SWAP = "0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67"  # the record of a trade


def ask(*questions):
    """Several questions in one go. Free nodes are often busy, so try the next one after a short wait."""
    body = json.dumps([{"jsonrpc": "2.0", "id": i, "method": method, "params": params} for i, (method, params) in enumerate(questions)])
    for attempt in range(12):
        node = NODES[attempt % len(NODES)]
        request = urllib.request.Request(node, body.encode(), {"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(request, timeout=20) as reply:
                answers = {one["id"]: one["result"] for one in json.load(reply)}
            return [answers[i] for i in range(len(questions))]
        except (OSError, ValueError, KeyError, TypeError):
            time.sleep(attempt / 2)
    sys.exit("The free nodes didn't answer. Try again later, or put another node in NODES.")


def candle(first, last):
    """Open, high, low and close of both coins, from the end of block `first` to the end of block `last`."""
    ether, bitcoin, trades = ask(
        ("eth_call", [{"to": ETHER, "data": SLOT0}, hex(first)]),
        ("eth_call", [{"to": BITCOIN, "data": SLOT0}, hex(first)]),
        ("eth_getLogs", [{"address": [ETHER, BITCOIN], "topics": [SWAP], "fromBlock": hex(first + 1), "toBlock": hex(last)}]),
    )
    root = {ETHER: int(ether[2:66], 16) / 2**96, BITCOIN: int(bitcoin[2:66], 16) / 2**96}
    ends = {first: dict(root)}
    for trade in sorted(trades, key=lambda one: (int(one["blockNumber"], 16), int(one["logIndex"], 16))):
        root[trade["address"].lower()] = int(trade["data"][130:194], 16) / 2**96  # the third number in the record: the root of the price after it
        ends[int(trade["blockNumber"], 16)] = dict(root)
    blocks = list(ends)
    eth = [10**12 / one[ETHER] ** 2 for one in ends.values()]  # USDC has 6 decimals and WETH 18
    btc = [one[BITCOIN] ** 2 / 10**10 * price for one, price in zip(ends.values(), eth)]  # WBTC has 8
    found = []
    for line in (btc, eth):
        counts = [line[0], line[-1]]
        for i in range(1, len(line) - 1):
            around = line[i - 1], line[i + 1]
            jump = blocks[i + 1] - blocks[i] == 1 and (line[i] > max(around) * 1.005 or line[i] < min(around) * 0.995)
            if not jump:
                counts.append(line[i])
        found.append([f"{price:.2f}" for price in (line[0], max(counts), min(counts), line[-1])])
    return found


def read(name):
    with open(name, newline="") as file:
        return list(csv.DictReader(file))


if __name__ == "__main__":
    marks, coins = read("eth-btc-5-minutes.csv"), [read("bitcoin-5-minute.csv"), read("ether-5-minute.csv")]
    picked = sorted(random.sample(range(len(coins[0])), int(sys.argv[1]) if len(sys.argv) > 1 else 20))
    wrong = 0
    for i in picked:
        found = candle(int(marks[i]["block"]), int(marks[i + 1]["block"]))
        ours = [[coin[i][key] for key in ("open", "high", "low", "close")] for coin in coins]
        same = found == ours and all(coin[i]["time"] == marks[i]["time"] for coin in coins)
        wrong += not same
        print(marks[i]["time"], *found[0], " ", *found[1], "same" if same else f"DIFFERENT, the files say {ours}")
    print(f"\n{len(picked) - wrong} of {len(picked)} candles match the blockchain")
