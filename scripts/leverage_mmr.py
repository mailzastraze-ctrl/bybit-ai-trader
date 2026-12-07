"""Tier-1 maintenance margin and max leverage of the demo's symbols from Bybit's risk-limit table, through the live
server's EU relay (as the universe screen's instrument list). One request per symbol; on any failure the symbol is
left out and screener/leverage.js uses 2 %.

    python scripts/leverage_mmr.py APPROVALS OUT_JSON SERVER RUN_ID
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def main() -> None:
    appr = json.loads(Path(sys.argv[1]).read_text())
    out, info = {}, {}
    try:
        from aitrader.research.universe import Relay
        relay = Relay(sys.argv[3], sys.argv[4])
    except Exception as e:  # noqa: BLE001 – no relay: the simulation uses 2 %
        print(f"relay unavailable: {e}")
        Path(sys.argv[2]).write_text("{}")
        return
    for pair in appr.get("approved") or {}:
        sym = pair.split("/")[0] + "USDT"
        try:
            rows = (relay.get("/v5/market/risk-limit", {"category": "linear", "symbol": sym}).get("list") or [])
            rows = [r for r in rows if r.get("symbol") == sym]
            tier1 = min(rows, key=lambda r: float(r.get("riskLimitValue") or 0))
            out[pair] = round(float(tier1["maintenanceMargin"]) * 100, 4)
            info[pair] = {"mmr_pct": out[pair], "max_leverage": float(tier1.get("maxLeverage") or 0),
                          "tier1_notional": float(tier1.get("riskLimitValue") or 0),
                          # every tier: the largest position, its maintenance margin and the highest leverage allowed
                          "tiers": sorted(([float(r.get("riskLimitValue") or 0), float(r.get("maintenanceMargin") or 0) * 100,
                                            float(r.get("maxLeverage") or 0)] for r in rows), key=lambda x: x[0])}
        except Exception as e:  # noqa: BLE001
            print(f"{sym}: {e}")
    Path(sys.argv[2]).write_text(json.dumps(out))
    Path(sys.argv[2]).with_name("risk_limits.json").write_text(json.dumps(info))
    print(json.dumps(info, indent=1))


if __name__ == "__main__":
    main()
