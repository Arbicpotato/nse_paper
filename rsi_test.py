"""Read-only: replay saved 5-min bars with and without the outer RSI limits. python rsi_test.py
Every stock, every saved day, no picker, no daily limits (same scope as main.py backtest)."""
import json
import types

import data
import engine
import report

NOW = ("55 <= r.rsi <= 72", "28 <= r.rsi <= 45")
VARIANTS = {"current (55-72 / 28-45)": NOW, "no outer limit (55+ / 45-)": ("55 <= r.rsi", "r.rsi <= 45")}


def variant(rules):
    """A private copy of engine.py with the two RSI conditions swapped; the real file is untouched."""
    with open(engine.__file__, encoding="utf-8") as f:
        src = f.read()
    for old, new in zip(NOW, rules):
        assert src.count(old) == 1, f"engine.py no longer contains: {old}"
        src = src.replace(old, new)
    mod = types.ModuleType("engine_variant")
    exec(compile(src, "engine_variant", "exec"), mod.__dict__)
    return mod


def line(label, trades, cfg):
    s = report.stats(trades, cfg)
    if s is None:
        return print(f"  {label:<7} no trades")
    print(f"  {label:<7} trades {s['n']:>4}  win {s['win_rate']:.0%}  net Rs {s['total']:>9.2f}  per trade {s['expectancy']:>7.2f}"
          f"  at 2x slippage {s['stress']:>7.2f}  profit factor {s['pf']:.2f}")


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
        return print("Not enough saved bars. Run: python main.py fetch (outside market hours)")
    mid = days[len(days) // 2]
    print(f"{len(bars)} stocks, {len(days)} days ({days[0]} to {days[-1]}); older half is before {mid}")
    for name, rules in VARIANTS.items():
        eng, trades = variant(rules), []
        for sym, (df, df1) in bars.items():
            for day in sorted(set(df["day"]) & set(days)):
                tr, _ = eng.simulate_day(df, day, cfg, nifty, df1, prepped=True)
                if tr and tr["status"] == "closed":
                    trades.append({**tr, "symbol": sym})
        print(f"\n{name}")
        line("all", trades, cfg)
        line("older", [t for t in trades if t["date"] < str(mid)], cfg)
        line("newer", [t for t in trades if t["date"] >= str(mid)], cfg)


if __name__ == "__main__":
    main()
