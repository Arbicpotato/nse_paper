"""Test ONE rule change against the current rules on your saved bars. READ-ONLY: never touches config.json, picks, log.db or models.

    python test_change.py max_cost_to_risk=0.25
    python test_change.py rsi_long_hi=80 rsi_short_lo=20
    python test_change.py retry=1                 # if a trigger is skipped (cost/qty), try the next trigger that day
    python test_change.py relvol_tod=1            # relative volume vs the SAME clock time on earlier days (10-day mean)
    python test_change.py rsi_long_hi=80 retry=1  # changes can be combined

Any key in config.json can be overridden (e.g. min_relvol=0.8). Older 60% of days vs newer 40%, same split as sweep.py.
Same simplifications as sweep.py: whole universe (not just nightly picks), no daily limits, per-trade capital = config capital.
"""
import json
import sys

import numpy as np
import pandas as pd

import data
import engine

cfg0 = json.load(open("config.json"))
OPT_KEYS = {"rsi_long_lo": 55, "rsi_long_hi": 72, "rsi_short_lo": 28, "rsi_short_hi": 45, "retry": 0, "relvol_tod": 0}

o_var, cfg_var = dict(OPT_KEYS), {}
for a in sys.argv[1:]:
    k, _, v = a.partition("=")
    if not v:
        sys.exit(f"bad argument '{a}' (use key=value)")
    (o_var if k in OPT_KEYS else cfg_var)[k] = float(v)
if not cfg_var and o_var == OPT_KEYS:
    sys.exit(__doc__)

NIFTY = data.load("NIFTY", "5m")
RAW = {s: (data.load(s, "5m"), data.load(s, "1m")) for s in cfg0["universe"]}
RAW = {s: b for s, b in RAW.items() if not b[0].empty}
PREP = {s: engine.prep(b[0]) for s, b in RAW.items()}
print(f"{len(RAW)} stocks with saved 5-min bars")


def tod_relvol(df):
    """Bar volume / mean volume of the same clock time on the previous 10 days."""
    g = df.volume.groupby(df.index.strftime("%H:%M"))
    return df.volume / g.transform(lambda s: s.shift().rolling(10, min_periods=3).mean())


def sim_day(df, day, cfg, o, df1):
    """Copy of engine.simulate_day's trigger loop with switchable RSI bands and retry-after-skip. Returns a trade or None."""
    t = df[df["day"] == day]
    if len(t) < 4:
        return None
    prev = df[df["day"] < day]
    gap = t.open.iloc[0] / prev.close.iloc[-1] - 1 if len(prev) else 0.0
    if abs(gap) > cfg["max_gap"]:
        return None
    orb = t.between_time("09:15", "09:25")
    if len(orb) < 3:
        return None
    orh, orl = orb.high.max(), orb.low.min()
    mid = (orh + orl) / 2
    nret = engine._nifty_ret(NIFTY, day)
    pos = {ts: i for i, ts in enumerate(t.index)}
    for ts, r in t.between_time(cfg.get("first_trigger_bar", "09:30"), cfg["last_trigger_bar"]).iterrows():
        if r[["atr", "rsi", "relvol", "vwap"]].isna().any():
            continue
        if r.atr / r.close < cfg["min_atr_pct"] or r.relvol < cfg["min_relvol"]:
            continue
        n = nret(ts)
        if r.close > orh and r.close > r.vwap and o["rsi_long_lo"] <= r.rsi <= o["rsi_long_hi"] and n > -cfg["nifty_max_move"]:
            side = 1
        elif r.close < orl and r.close < r.vwap and o["rsi_short_lo"] <= r.rsi <= o["rsi_short_hi"] and n < cfg["nifty_max_move"]:
            side = -1
        else:
            continue
        i = pos[ts]
        if i + 1 >= len(t):
            return None
        tr, _ = engine._trade(t, i, side, r, orh, orl, mid, gap, n, cfg, df1, None, lambda x: True)
        if tr is not None or not o["retry"]:
            return tr
    return None


def simulate(cfg, o):
    rows = []
    for sym, (df5, df1) in RAW.items():
        df = PREP[sym]
        if o["relvol_tod"]:
            df = df.copy()
            df["relvol"] = tod_relvol(df)
        for day in sorted(set(df5.index.date))[3:]:
            tr = sim_day(df, day, cfg, o, df1)
            if tr and tr["status"] == "closed":
                rows.append({**tr, "symbol": sym})
    return pd.DataFrame(rows)


def stats(x):
    if x.empty:
        return dict(n=0, win=np.nan, net=np.nan, R=np.nan, pf=np.nan)
    w, l = x.net[x.net > 0].sum(), -x.net[x.net < 0].sum()
    return dict(n=len(x), win=(x.net > 0).mean(), net=x.net.mean(), R=x.r_mult.mean(), pf=w / l if l else np.inf)


# self-check: with no changes, my loop must give the same trades as engine.simulate_day on a few stocks
for sym in list(RAW)[:5]:
    a = sum(1 for d in sorted(set(RAW[sym][0].index.date))[3:]
            if (lambda r: r and r.get("status") == "closed")(engine.simulate_day(RAW[sym][0], d, cfg0, NIFTY, RAW[sym][1], prepped=False)[0]))
    b = sum(1 for d in sorted(set(RAW[sym][0].index.date))[3:]
            if (lambda r: r and r["status"] == "closed")(sim_day(PREP[sym], d, cfg0, OPT_KEYS, RAW[sym][1])))
    if a != b:
        sys.exit(f"self-check failed on {sym}: engine gives {a} trades, this script {b}. Do not trust the comparison.")
print("self-check ok: baseline matches engine.py")

base = simulate(cfg0, OPT_KEYS)
var = simulate({**cfg0, **cfg_var}, o_var)
if base.empty:
    sys.exit("No baseline trades. Is data/5m filled? Run: python main.py fetch")
dates = sorted(base.date.unique())
cut = dates[int(len(dates) * 0.6)]
print(f"older = before {cut}, newer = {cut} onward\n")
changes = {**{k: v for k, v in o_var.items() if v != OPT_KEYS[k]}, **cfg_var}
print("change:", changes)
out = []
for name, t in (("current (v3)", base), ("with change", var)):
    for part, x in (("older", t[t.date < cut] if len(t) else t), ("newer", t[t.date >= cut] if len(t) else t), ("all", t)):
        out.append(dict(rules=name, days=part, **stats(x)))
pd.set_option("display.width", 160)
print(pd.DataFrame(out).round(3).to_string(index=False))
print("\nnet = Rs per trade, R = average R per trade, pf = profit factor. Judge on the NEWER rows; small n means luck is possible.")
