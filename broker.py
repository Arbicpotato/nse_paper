"""Mirror paper trades to the Upstox SANDBOX. config "broker": "paper" (default, sends nothing) or "sandbox".
There is deliberately no real-money mode: sandbox=True is hard-coded and only the sandbox token is read.
python broker.py test [SYMBOL]   send one 1-share sandbox BUY and print the reply"""
import gzip
import json
import os
import sys
import time
import urllib.request

import db

INSTRUMENTS = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
CACHE = "data/upstox_nse.json.gz"
TOKEN = "UPSTOX_SANDBOX_ACCESS_TOKEN"


def instrument_key(sym):
    """Upstox's key for an NSE stock, from their instrument file (downloaded at most once a day)."""
    if not os.path.exists(CACHE) or time.time() - os.path.getmtime(CACHE) > 86400:
        try:
            with urllib.request.urlopen(INSTRUMENTS, timeout=20) as r:
                raw = r.read()
            json.loads(gzip.decompress(raw))               # never cache a broken download
            os.makedirs("data", exist_ok=True)
            with open(CACHE, "wb") as f:
                f.write(raw)
        except Exception:
            if not os.path.exists(CACHE):
                raise                                      # an older copy is good enough otherwise
    with open(CACHE, "rb") as f:
        rows = json.loads(gzip.decompress(f.read()))
    for x in rows:
        if x.get("segment") == "NSE_EQ" and x.get("trading_symbol") == sym:
            return x["instrument_key"]
    raise ValueError(f"{sym} not found in the Upstox instrument list")


def place(sym, side, qty):
    """One intraday MARKET order in the sandbox. Returns the order ids; raises on any failure."""
    token = os.getenv(TOKEN)
    if not token:
        raise RuntimeError(f"{TOKEN} is not set")
    import upstox_client                                   # only needed in sandbox mode
    conf = upstox_client.Configuration(sandbox=True)
    conf.access_token = token
    body = upstox_client.PlaceOrderV3Request(
        quantity=int(qty), product="I", validity="DAY", price=0, tag="nsepaper",
        instrument_token=instrument_key(sym), order_type="MARKET", transaction_type=side,
        disclosed_quantity=0, trigger_price=0, is_amo=False, slice=False)
    api = upstox_client.OrderApiV3(upstox_client.ApiClient(conf))
    return api.place_order(body, _request_timeout=10).data.order_ids


def _why(e):
    if getattr(e, "status", None) == 401:
        return "sandbox token expired or rejected: generate a new one"
    return f"{type(e).__name__}: {getattr(e, 'body', None) or e}"[:300]


def mirror(c, trades, cfg, alert, send=place):
    """Send each trade's entry, then its exit, once. Never raises and never retries (a retry could duplicate)."""
    mode = cfg.get("broker", "paper")
    if mode == "paper":
        return
    try:
        if mode != "sandbox":
            return alert(f'ALERT unknown broker mode "{mode}": nothing sent (use "paper" or "sandbox")')
        for t in trades:
            entry, exit_ = ("BUY", "SELL") if t["side"] == "LONG" else ("SELL", "BUY")
            legs = [("entry", entry)] + ([("exit", exit_)] if t["status"] == "closed" else [])
            for leg, side in legs:
                if db.order_status(c, t["date"], t["symbol"], leg):
                    continue
                if leg == "exit" and db.order_status(c, t["date"], t["symbol"], "entry") != "sent":
                    status, info = "skipped", "entry was not sent, so no exit"
                else:
                    # logged before sending: a crash mid-call must not cause a second send
                    db.log_order(c, t["date"], t["symbol"], leg, side, t["qty"], "sending", "")
                    try:
                        status, info = "sent", ",".join(send(t["symbol"], side, t["qty"]))
                    except Exception as e:
                        status, info = "failed", _why(e)
                db.log_order(c, t["date"], t["symbol"], leg, side, t["qty"], status, info)
                alert(f"SANDBOX {leg} {side} {t['qty']} {t['symbol']}: {status} {info}")
    except Exception as e:                                 # the broker must never break paper trading
        print("broker error:", e)


if __name__ == "__main__":
    if sys.argv[1:2] != ["test"]:
        sys.exit(__doc__)
    sym = (sys.argv[2:] or ["SBIN"])[0].upper()
    try:
        print(f"sandbox BUY 1 {sym} accepted, order ids: {place(sym, 'BUY', 1)}")
    except Exception as e:
        sys.exit(f"sandbox test failed: {_why(e)}")
