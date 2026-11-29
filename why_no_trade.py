"""Why no trade today? For each of today's picks, print the first failing rule on every bar from first_trigger_bar on.
Uses engine.prep, so the indicators match the engine. Nifty filter is skipped (shown only as a reminder). Run: python why_no_trade.py"""
import json
import sqlite3
from datetime import date

import data
import engine

cfg = json.load(open("config.json"))
day = date.today()
db = sqlite3.connect("data/log.db")
syms = [r[0] for r in db.execute("select symbol from picks where day=? order by rank", (str(day),))]

for sym in syms:
    df = data.fetch(sym, "5m", "5d")
    if df is None or not len(df):
        print(f"\n{sym}: no data")
        continue
    df = engine.prep(df)
    t, prev = df[df["day"] == day], df[df["day"] < day]
    if len(t) < 4:
        print(f"\n{sym}: only {len(t)} bars today")
        continue
    gap = t.open.iloc[0] / prev.close.iloc[-1] - 1 if len(prev) else 0.0
    orb = t.between_time("09:15", "09:25")
    orh, orl = orb.high.max(), orb.low.min()
    print(f"\n{sym}: gap {gap:+.2%} (max {cfg['max_gap']:.0%}){'  <-- DROPPED' if abs(gap) > cfg['max_gap'] else ''}  opening range {orl:.2f}-{orh:.2f}")
    for ts, r in t.between_time(cfg["first_trigger_bar"], cfg["last_trigger_bar"]).iterrows():
        if r[["atr", "rsi", "relvol", "vwap"]].isna().any():
            why = "indicator warm-up"
        elif r.atr / r.close < cfg["min_atr_pct"]:
            why = f"ATR {r.atr / r.close:.2%} below {cfg['min_atr_pct']:.2%}"
        elif r.relvol < cfg["min_relvol"]:
            why = f"relative volume {r.relvol:.2f} below {cfg['min_relvol']}"
        elif r.close > orh:
            why = "SETUP (long)" if r.close > r.vwap and 55 <= r.rsi <= 72 else f"above range but VWAP ok={r.close > r.vwap}, RSI {r.rsi:.0f} (need 55-72)"
        elif r.close < orl:
            why = "SETUP (short)" if r.close < r.vwap and 28 <= r.rsi <= 45 else f"below range but VWAP ok={r.close < r.vwap}, RSI {r.rsi:.0f} (need 28-45)"
        else:
            why = f"inside opening range (close {r.close:.2f})"
        print(f"  {ts:%H:%M}  {why}")
    c2 = dict(cfg, trade_capital=cfg["capital"] / cfg["max_trades_per_day"])    # approximates the live per-trade capital cap
    tr, note = engine.simulate_day(df, day, c2, None, None, None, prepped=True)
    print(f"  ENGINE VERDICT: {note}" + (f" -> {tr['side']} {tr['qty']} @ {tr['entry_price']}, stop {tr['stop']}, target {tr['target']}" if tr else ""))

print("\n(Nifty filter not checked: long needs Nifty move > -0.5%, short needs < +0.5%. SETUP can still be skipped by the cost gate or daily limit.)")
