"""Swing-trade experiment on DAILY bars. A separate TEST: it never touches config.json, log.db, picks, the models, data/ or the v3 rules.
Its only file output is swing_cache/ (downloaded daily bars, so reruns are fast).

Rule (fixed in advance, not tuned):
  signal  : close above the highest close of the previous 50 days AND above the 200-day average
  entry   : next day's open (+ slippage)
  exit    : trailing stop = highest (close - 3 x ATR14) so far; hit intraday, gap-through fills at the open
  sizing  : equal weight, at most 5 positions at once, ranked by 60-day momentum when more signals than slots
  costs   : delivery-style charges (STT on both sides, exchange, stamp, GST, DP fee on sells) + slippage. Approximate: check your broker.

    python swing_test.py                  default rule
    python swing_test.py slip=0.002       double slippage (stress)
    python swing_test.py breakout=100 sma=200 atr_mult=3 maxpos=5 capital=100000 period=5y

Judge it against the benchmarks it prints (Nifty buy and hold, equal-weight buy and hold of the same stocks). Older 60% vs newer 40%.
"""
import json
import os
import sys

import numpy as np
import pandas as pd

P = dict(breakout=50, sma=200, atr_mult=3.0, maxpos=5, capital=100000.0, slip=0.001)
PERIOD = "5y"


def buy_cost(v):
    txn, sebi = 0.0000297 * v, 0.000001 * v
    return 0.001 * v + txn + sebi + 0.18 * (txn + sebi) + 0.00015 * v          # STT + exchange + SEBI + GST + stamp (buy only)


def sell_cost(v):
    txn, sebi = 0.0000297 * v, 0.000001 * v
    return 0.001 * v + txn + sebi + 0.18 * (txn + sebi) + 15.93                # STT + exchange + SEBI + GST + DP fee


def prep(df, p):
    df = df.copy()
    c = df.close
    pc = c.shift()
    tr = pd.concat([df.high - df.low, (df.high - pc).abs(), (df.low - pc).abs()], axis=1).max(axis=1)
    df["sma"] = c.rolling(int(p["sma"])).mean()
    df["hh"] = c.shift(1).rolling(int(p["breakout"])).max()
    df["atr"] = tr.rolling(14).mean()
    df["mom"] = c / c.shift(60) - 1
    return df


def simulate(frames, p):
    keys = ("open", "high", "low", "close", "sma", "hh", "atr", "mom")
    arr = {s: {k: df[k].to_numpy() for k in keys} for s, df in frames.items()}
    ix = {s: {d: i for i, d in enumerate(df.index)} for s, df in frames.items()}
    dates = sorted(set().union(*[set(df.index) for df in frames.values()]))
    cash, held, queue, eq, trades = p["capital"], {}, [], {}, []
    prev_eq = cash
    for d in dates:
        for s in list(held):                                                    # 1. exits (stop set at yesterday's close)
            i = ix[s].get(d)
            if i is None:
                continue
            h, a = held[s], arr[s]
            if a["open"][i] <= h["stop"]:
                px = a["open"][i]
            elif a["low"][i] <= h["stop"]:
                px = h["stop"]
            else:
                continue
            v = h["shares"] * px * (1 - p["slip"])
            proceeds = v - sell_cost(v)
            cash += proceeds
            trades.append(dict(sym=s, entry=h["date"], exit=d, ret=proceeds / h["paid"] - 1, days=(d - h["date"]).days))
            del held[s]
        for s, atr in queue:                                                    # 2. entries at today's open
            i = ix[s].get(d)
            if i is None or s in held or len(held) >= p["maxpos"]:
                continue
            px = arr[s]["open"][i] * (1 + p["slip"])
            shares = int(min(cash, prev_eq / p["maxpos"]) / (px * 1.002))
            if shares < 1:
                continue
            v = shares * px
            paid = v + buy_cost(v)
            cash -= paid
            held[s] = dict(shares=shares, paid=paid, stop=px - p["atr_mult"] * atr, date=d, last=px)
        queue = []
        val = cash                                                              # 3. mark to market, ratchet stops
        for s, h in held.items():
            i = ix[s].get(d)
            if i is not None:
                c, atr = arr[s]["close"][i], arr[s]["atr"][i]
                h["last"] = c
                if not np.isnan(atr):
                    h["stop"] = max(h["stop"], c - p["atr_mult"] * atr)
            val += h["shares"] * h["last"]
        eq[d] = prev_eq = val
        cands = []                                                              # 4. new signals, acted on at tomorrow's open
        for s in frames:
            i = ix[s].get(d)
            if i is None or s in held:
                continue
            a = arr[s]
            if np.isnan([a["sma"][i], a["hh"][i], a["atr"][i], a["mom"][i]]).any():
                continue
            if a["close"][i] > a["hh"][i] and a["close"][i] > a["sma"][i]:
                cands.append((a["mom"][i], s, a["atr"][i]))
        queue = [(s, atr) for _, s, atr in sorted(cands, reverse=True)]
    return pd.Series(eq), pd.DataFrame(trades), len(held)


def window(eq, trades, lo, hi):
    e = eq[(eq.index >= lo) & (eq.index < hi)]
    t = trades[(trades.exit >= lo) & (trades.exit < hi)] if len(trades) else trades
    w = t.ret[t.ret > 0].sum() if len(t) else 0
    l = -t.ret[t.ret < 0].sum() if len(t) else 0
    return dict(ret=e.iloc[-1] / e.iloc[0] - 1, maxdd=(e / e.cummax() - 1).min(), trades=len(t),
                win=(t.ret > 0).mean() if len(t) else np.nan, avg_ret=t.ret.mean() if len(t) else np.nan,
                pf=w / l if l else np.inf if w else np.nan, avg_days=t.days.mean() if len(t) else np.nan)


def selfcheck():
    assert 100 < buy_cost(100000) < 400 and 100 < sell_cost(100000) < 400, "cost model looks wrong"
    n = 450
    idx = pd.bdate_range("2020-01-01", periods=n)
    c = 100 * 1.002 ** np.arange(n) * (1 + 0.003 * np.sin(np.arange(n)))
    df = pd.DataFrame(dict(open=np.r_[c[0], c[:-1]], high=c * 1.005, low=c * 0.995, close=c, volume=1e6), index=idx)
    eq, tr, nopen = simulate({"A": prep(df, P)}, dict(P, atr_mult=3.0))
    assert len(eq) == n and (len(tr) + nopen) >= 1 and eq.iloc[-1] > P["capital"], "synthetic uptrend should make money"


if __name__ == "__main__":
    for a in sys.argv[1:]:
        k, _, v = a.partition("=")
        if k == "period":
            PERIOD = v
        elif k in P:
            P[k] = float(v)
        else:
            sys.exit(f"unknown argument '{a}'")
    selfcheck()
    print("self-check ok")
    import data                                                                  # only used to download; nothing is saved into data/
    os.makedirs("swing_cache", exist_ok=True)
    universe = json.load(open("config.json"))["universe"]
    raw = {}
    for s in universe + ["NIFTY"]:
        f = f"swing_cache/{s}_{PERIOD}.csv"
        if os.path.exists(f):
            df = pd.read_csv(f, index_col=0, parse_dates=True)
        else:
            df = data.fetch(s, "1d", PERIOD)
            if df.empty:
                continue
            idx = pd.DatetimeIndex(df.index)
            df.index = (idx.tz_localize(None) if idx.tz is not None else idx).normalize()
            df.to_csv(f)
        raw[s] = df
    nifty = raw.pop("NIFTY", None)
    frames = {s: prep(df, P) for s, df in raw.items() if len(df) > P["sma"] + 100}
    print(f"{len(frames)} stocks with daily history")
    eq, trades, nopen = simulate(frames, P)
    eq = eq.iloc[int(P["sma"]):]                                                 # skip the warm-up where no signal is possible
    dates = list(eq.index)
    cut = dates[int(len(dates) * 0.6)]
    spans = {"older": (dates[0], cut), "newer": (cut, dates[-1] + pd.Timedelta(days=1)), "all": (dates[0], dates[-1] + pd.Timedelta(days=1))}
    print(f"older = {dates[0].date()} to {cut.date()}, newer = {cut.date()} onward. Rules: {P}")
    rows = []
    for name, (lo, hi) in spans.items():
        w = window(eq, trades, lo, hi)
        row = {"period": name, "strategy %": w["ret"] * 100, "max drawdown %": w["maxdd"] * 100}
        if nifty is not None:
            n = nifty.close[(nifty.index >= lo) & (nifty.index < hi)]
            row["Nifty hold %"] = (n.iloc[-1] / n.iloc[0] - 1) * 100
        r = [(df.close[(df.index >= lo) & (df.index < hi)]) for df in raw.values()]
        row["same stocks hold %"] = np.mean([(x.iloc[-1] / x.iloc[0] - 1) for x in r if len(x) > 1]) * 100
        row.update({"trades": w["trades"], "win %": w["win"] * 100, "avg trade %": w["avg_ret"] * 100, "profit factor": w["pf"], "avg days held": w["avg_days"]})
        rows.append(row)
    pd.set_option("display.width", 220)
    print(pd.DataFrame(rows).round(1).to_string(index=False))
    print(f"\n{nopen} position(s) still open at the end (marked to market, not counted as trades).")
    print("Judge the strategy against the two 'hold' columns, not against zero. A few dozen trades can be luck.")
