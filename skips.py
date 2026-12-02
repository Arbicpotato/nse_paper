"""Read-only: every skipped trigger for a day's picks.  python skips.py [YYYY-MM-DD]"""
import json
import sys
from datetime import date

import data
import db
import engine
import main


def run(day, now):
    with open("config.json") as f:
        cfg = json.load(f)
    c = db.connect()
    picks, dcfg = db.picks_for(c, day), main.day_cfg(c, day, cfg)
    nifty, real, found = data.fetch("NIFTY", "5m", "5d"), engine._trade, []
    for sym in picks:
        def spy(t, i, side, r, *a, sym=sym):
            res = real(t, i, side, r, *a)
            if res[1].startswith("skipped"):
                found.append((r.name, sym, "LONG" if side > 0 else "SHORT", res[1]))
            return res
        engine._trade = spy
        try:
            df = data.fetch(sym, "5m", "5d")
            if not df.empty:
                engine.simulate_day(df, day, dcfg, nifty, None, now)
        finally:
            engine._trade = real
    for ts, sym, side, why in sorted(found):
        print(f"{ts:%H:%M}  {sym:<12} {side:<5} {why}")
    print(f"{len(found)} skipped triggers on {day} ({len(picks)} picks)")


if __name__ == "__main__":
    day = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else main.now_ist().date()
    run(day, main.now_ist() if day == main.now_ist().date() else None)
