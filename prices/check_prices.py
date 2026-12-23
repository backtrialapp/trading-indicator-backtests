"""Checks our Bitcoin and Ether price file against the Ethereum blockchain it was read from.

Needs Python and nothing else. Put eth-btc-5-minutes.csv in the same folder and run:

    python3 check_prices.py         20 random rows
    python3 check_prices.py 100     as many as you like

Each row is what two Uniswap pools said their price was after the last block before that time (UTC):
  eth   the USDC/WETH 0.05% pool, 0x88e6A0c2dDD26FEEb64F039a2c41296FcB3f5640
  btc   the WBTC/WETH 0.05% pool, 0x4585FE77225b41b697C938B018E2Ac67Ac5a20c0, times the ether price
USDC is a digital dollar and WBTC is Bitcoin held on Ethereum. Both stay close to the real thing, not exactly on it.
"""
import csv
import json
import random
import sys
import time
import urllib.request
from datetime import datetime, timezone

# Free public nodes that remember old blocks. Any other archive node works too.
NODES = ["https://eth-mainnet.public.blastapi.io", "https://ethereum-public.nodies.app", "https://mainnet.gateway.tenderly.co"]
ETHER = "0x88e6A0c2dDD26FEEb64F039a2c41296FcB3f5640"
BITCOIN = "0x4585FE77225b41b697C938B018E2Ac67Ac5a20c0"
SLOT0 = "0x3850c7bd"  # the pools' question slot0(). The first number of the answer is the square root of the price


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


def read(block):
    """When this block and the next one were made, and the two prices in between."""
    at, after = hex(block), hex(block + 1)
    this, following, ether, bitcoin = ask(
        ("eth_getBlockByNumber", [at, False]),
        ("eth_getBlockByNumber", [after, False]),
        ("eth_call", [{"to": ETHER, "data": SLOT0}, at]),
        ("eth_call", [{"to": BITCOIN, "data": SLOT0}, at]),
    )
    eth = 10**12 / (int(ether[2:66], 16) / 2**96) ** 2  # USDC has 6 decimals and WETH 18
    btc = (int(bitcoin[2:66], 16) / 2**96) ** 2 / 10**10 * eth  # WBTC has 8
    return int(this["timestamp"], 16), int(following["timestamp"], 16), f"{eth:.2f}", f"{btc:.2f}"


if __name__ == "__main__":
    with open("eth-btc-5-minutes.csv", newline="") as file:
        rows = list(csv.DictReader(file))
    wrong = 0
    picked = random.sample(rows, int(sys.argv[1]) if len(sys.argv) > 1 else 20)
    for row in sorted(picked, key=lambda row: row["time"]):
        moment = datetime.fromisoformat(row["time"]).replace(tzinfo=timezone.utc).timestamp()
        made, following, eth, btc = read(int(row["block"]))
        same = made < moment <= following and (eth, btc) == (row["eth"], row["btc"])
        wrong += not same
        print(row["time"], row["block"], eth, btc, "same" if same else f"DIFFERENT, the file says {row['eth']} {row['btc']}")
    print(f"\n{len(picked) - wrong} of {len(picked)} rows match the blockchain")
