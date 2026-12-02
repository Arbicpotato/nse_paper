"""Read-only: replay saved bars with the cost gate on (your config) and off. python cost_test.py
Every stock, every saved day, no picker, no daily limits. Needs rsi_test.py next to it."""
import json

import data
import engine
from rsi_test import line


def main():
    with open("config.json") as f:
        cfg = json.load(f)
    cfg["trade_capital"] = cfg["capital"] / cfg["max_trades_per_day"]       # size trades like live does
    cfg["risk_per_trade"] = cfg["capital"] * cfg.get("risk_pct", 0.015)
    nifty = data.load("NIFTY", "5m")
    bars = {}
    for sym in cfg["universe"]:
        df5 = data.load(sym, "5m")
        if not df5.empty:
            bars[sym] = (engine.prep(df5), data.load(sym, "1m"))
    days = sorted({d for df, _ in bars.values() for d in df["day"]})[3:]
    if not days:
        return print("Not enough saved bars.")
    mid = days[len(days) // 2]
    print(f"{len(bars)} stocks, {len(days)} days ({days[0]} to {days[-1]}); older half is before {mid}")
    for name, limit in ((f"cost gate ON ({cfg['max_cost_to_risk']:.0%})", cfg["max_cost_to_risk"]), ("cost gate OFF", 9e9)):
        c, trades = {**cfg, "max_cost_to_risk": limit}, []
        for sym, (df, df1) in bars.items():
            for day in sorted(set(df["day"]) & set(days)):
                tr, _ = engine.simulate_day(df, day, c, nifty, df1, prepped=True)
                if tr and tr["status"] == "closed":
                    trades.append({**tr, "symbol": sym})
        print(f"\n{name}")
        line("all", trades, c)
        line("older", [t for t in trades if t["date"] < str(mid)], c)
        line("newer", [t for t in trades if t["date"] >= str(mid)], c)


if __name__ == "__main__":
    main()
