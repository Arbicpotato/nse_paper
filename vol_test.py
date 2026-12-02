"""Read-only: do more volatile stocks do better? python vol_test.py   (needs rsi_test.py next to it)
Each day, stocks are split into thirds by average daily range over the PREVIOUS 20 saved days.
Every stock, every saved day, no picker, no daily limits."""
import json

import pandas as pd

import data
import engine
from rsi_test import line


def groups(ranges):
    """ranges: day x symbol table of daily range. Returns low/mid/high per cell, using earlier days only."""
    past = ranges.shift().rolling(20, min_periods=3).mean()
    pct = past.rank(axis=1, pct=True)
    return pct.apply(lambda col: pd.cut(col, [0, 1 / 3, 2 / 3, 1], labels=["low", "mid", "high"]).astype(object))


def main():
    with open("config.json") as f:
        cfg = json.load(f)
    cfg["trade_capital"] = cfg["capital"] / cfg["max_trades_per_day"]       # size trades like live does
    cfg["risk_per_trade"] = cfg["capital"] * cfg.get("risk_pct", 0.015)
    nifty = data.load("NIFTY", "5m")
    bars, ranges = {}, {}
    for sym in cfg["universe"]:
        df5 = data.load(sym, "5m")
        if df5.empty:
            continue
        bars[sym] = (engine.prep(df5), data.load(sym, "1m"))
        d = df5.groupby(df5.index.date).agg({"high": "max", "low": "min", "close": "last"})
        ranges[sym] = (d.high - d.low) / d.close
    if not bars:
        return print("No saved bars.")
    ranges = pd.DataFrame(ranges).sort_index()
    grp, days = groups(ranges), list(ranges.index)[3:]
    if not days:
        return print("Not enough saved days.")
    mid = days[len(days) // 2]
    trades = []
    for sym, (df, df1) in bars.items():
        for day in sorted(set(df["day"]) & set(days)):
            tr, _ = engine.simulate_day(df, day, cfg, nifty, df1, prepped=True)
            if tr and tr["status"] == "closed":
                trades.append({**tr, "symbol": sym, "group": grp.at[day, sym]})
    past = ranges.shift().rolling(20, min_periods=3).mean()
    print(f"{len(bars)} stocks, {len(days)} days ({days[0]} to {days[-1]}); older half is before {mid}")
    for g in ("low", "mid", "high"):
        sub = [t for t in trades if t["group"] == g]
        avg = past.where(grp == g).stack().mean()
        print(f"\n{g} volatility third (average daily range {avg:.2%})")
        line("all", sub, cfg)
        line("older", [t for t in sub if t["date"] < str(mid)], cfg)
        line("newer", [t for t in sub if t["date"] >= str(mid)], cfg)


if __name__ == "__main__":
    main()
