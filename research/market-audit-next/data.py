"""Download closed Bybit candles and funding through existing authorized relay; research only."""
import json, os, sys, time
from pathlib import Path
from aitrader.research import universe as u

coin, output = sys.argv[1:]
root = Path(output)
root.mkdir(parents=True, exist_ok=True)
doc = json.loads(Path("research/market-audit-next/candidates.json").read_text())
pair = coin + "/USDT:USDT"
inst = {c["pair"]: c for c in json.loads(Path("research/universe/instruments.json").read_text())["crypto"]}
if pair not in inst:
    raise SystemExit(f"{pair}: not in company instrument list")
relay = u.Relay(os.environ["LAB_SERVER"], os.environ["GITHUB_RUN_ID"])
now = int(time.time()*1000)
u.TIMEFRAMES["1h"] = 60
tfs = {x["timeframe"] for x in doc["candidates"] if x["coin"] == coin}
# Use actual 1h candles for 1h, native 2h candles aggregated for 4h.
for tf in sorted({"1h" if x=="1h" else "2h" for x in tfs}):
    print(tf, u.download(relay, inst[pair], tf, root, now), flush=True)
print("funding", u.download_funding(relay, inst[pair], root, now), flush=True)
