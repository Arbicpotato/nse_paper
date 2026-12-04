# TradeLab

*Automated NSE intraday trading engine: paper trading with optional Upstox sandbox orders.*

A self-running system that tests intraday trading rules on NSE stocks without risking money.

**Flow:** Yahoo prices → rule-based signals → paper trade → optional Upstox sandbox order

## Why this exists
Retail intraday traders lose money mostly to costs, slippage and broken discipline, not to a lack of ideas.
This project tests a simple opening-range-breakout strategy the honest way: every trade pays real charges and
slippage, size is capped by risk, daily limits are enforced, and a readiness report says whether a rule has
earned any trust. Nothing here trades real money.

## Features
- Cost-aware rules: charges and slippage are included, and a cost gate skips trades where costs eat too much of the risk
- Position sizing from account balance and daily loss limits
- Evening stock picker and trade settlement
- Local dashboard (with a live cost/risk chart panel) and desktop widget
- Account ledger: deposits, withdrawals, trade-by-trade daily statements
- Readiness report before any rule is trusted
- ML models that only report and never place or filter trades
- Upstox sandbox order mirroring
- Telegram alerts (optional)

## Status
Paper and sandbox only. No real money, and no proven edge yet.

## Architecture
```
data.py        Yahoo (yfinance) 5-min and 1-min bars, saved under data/
picker.py      evening scoring of the stock list on daily bars -> tomorrow's picks
engine.py      one code path for live, evening settle and backtest:
               opening-range breakout + VWAP + RSI + relative volume + Nifty filter,
               stop / target / time exit, cost gate, 1-min resolution of same-bar stop and target
costs.py       Zerodha-style intraday charges
db.py          SQLite log: trades, picks, ledger, shadow trades, orders
main.py        command line: fetch, evening, live, report, backtest, train, dash, widget, fund, ...
report.py      readiness report: win rate vs break-even, expectancy, 2x slippage stress, drawdown
ml.py          shadow models (report only)
broker.py      optional Upstox sandbox order mirroring
dashboard.py   local web dashboard and desktop widget
notify.py      Telegram alerts
```

## Setup (Windows, PowerShell)

### 1. Get the code and install
```powershell
git clone https://github.com/Arbicpotato/nse_paper.git
cd nse_paper
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
Developed and tested on Python 3.14 on Windows. If PowerShell blocks the activate script, run
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.

### 2. Configure
Everything below is optional. The project runs without any keys; you only lose Telegram alerts and Upstox sandbox orders.
The code reads these from **environment variables** (it does not load a `.env` file), so set them in PowerShell:

| Variable | Needed for |
|---|---|
| `TG_TOKEN`, `TG_CHAT` | Telegram alerts (bot token and chat id) |
| `UPSTOX_SANDBOX_ACCESS_TOKEN` | Upstox sandbox orders (only if `"broker": "sandbox"` in `config.json`) |

For the current terminal only:
```powershell
$env:TG_TOKEN = "your_telegram_bot_token"
$env:TG_CHAT  = "your_telegram_chat_id"
```
To keep them for future terminals and scheduled tasks (open a new terminal afterwards):
```powershell
setx TG_TOKEN "your_telegram_bot_token"
setx TG_CHAT  "your_telegram_chat_id"
```
`.env.example` lists the variable names. Never commit real keys; `.env` files are git-ignored.

Review `config.json`. The main settings are starting capital, `risk_pct`, `max_trades_per_day`,
`max_cost_to_risk`, `holidays`, the stock `universe`, and `"broker"` (`"paper"` sends nothing, `"sandbox"`
mirrors orders to the Upstox sandbox).

### 3. Check that everything works offline
```powershell
python selftest.py
```
This runs offline checks for costs, triggers, exits, live look-ahead and daily limits.

### 4. First run
```powershell
python main.py fetch        # download and save 5-min (60 days) and 1-min (7 days) bars
python main.py backtest     # raw trigger test on the saved bars
python main.py report       # readiness report from closed trades
python main.py evening      # settle today, pick tomorrow's stocks
python main.py dash         # dashboard at http://127.0.0.1:8765
```
`live` needs picks from an earlier `evening` run, so run `evening` the day before.

### 5. Daily use
```powershell
python main.py evening      # about 19:00 on trading days: save bars, settle, statement, pick tomorrow
python main.py live         # start before 09:25 on trading days (runs until 15:20)
```
`live` records trades only if it started by 09:25; a later start would be hindsight, so the evening run writes no trades for that day.

To run these automatically with Windows Task Scheduler (weekdays):
```powershell
schtasks /Create /SC WEEKLY /D MON,TUE,WED,THU,FRI /TN "NSE-Live"    /TR "C:\nse_paper\run_live.bat"    /ST 08:45
schtasks /Create /SC WEEKLY /D MON,TUE,WED,THU,FRI /TN "NSE-Evening" /TR "C:\nse_paper\run_evening.bat" /ST 19:00
```
Adjust the path to where you cloned the repo.

## Commands
| Command | What it does |
|---|---|
| `python main.py fetch` | Download and save bars for the universe and Nifty |
| `python main.py evening` | Save bars, settle the day, write the statement, pick tomorrow's list |
| `python main.py live` | Watch today's picks and paper-trade them during market hours |
| `python main.py report` | Readiness report |
| `python main.py backtest` | Raw trigger test on all saved bars (no picker, no daily limits) |
| `python main.py train` | Weekly: rebuild shadow trades and retrain the report-only ML models |
| `python main.py dash` | Local dashboard (auto-refreshes every 30 s) |
| `python main.py widget` | Small desktop widget (optional: `pip install pywebview`) |
| `python main.py fund 5000 [note]` | Add money; a negative number withdraws |
| `python main.py balance` | Balance, deposits, P&L |
| `python main.py statement [YYYY-MM-DD]` | Trade-by-trade statement for a day |
| `python main.py maxtrades [N]` | Show or change the max trades per day |

## Evaluation and guardrails
- Offline self-tests (`selftest.py`, `selftest_ml.py`) for costs, triggers, exits, look-ahead and limits
- Readiness report: win rate against break-even (including slippage), expectancy, 2x slippage stress, profit factor, drawdown
- Cost gate and daily loss limit; max trades per day; no real orders in any mode
- No hindsight trades: if the live engine did not run from the open, the evening run records nothing
- Heartbeat file and failure alerts so a stalled live run is visible
- ML models are tested on held-out time and held-out stocks, and stay report-only unless a gate (several passing trains, enough test trades) is met

## Results so far (honest)
- The v1 trigger showed no edge on about 58 days of backtest data.
- The shadow ML trade scorer scored AUC 0.469 (no skill) and the picker model was no better than the naive list, so the ML gate is OFF and live trading uses the rules only.
- Costs are a large share of risk on small positions; the cost gate and the live cost/risk dashboard panel exist to make that visible.

## Limitations
- Yahoo data is delayed and limited (about 60 days of 5-min bars and 7 days of 1-min bars)
- Paper fills assume next-bar open plus slippage, which is not a real fill
- One trade per stock per day; the stock universe is a hand-made list

## Data
All data is public market data (NSE stock prices from Yahoo Finance via `yfinance`) or generated by the system itself
(paper trades, a paper account ledger, model outputs). No real people's personal data is used or stored. The trade
database, saved bars and `.env` stay on the local machine and are not in this repository.

## Built with (third-party)
Libraries, APIs and assets used (full list in `requirements.txt`):

| Item | Used for |
|---|---|
| pandas, numpy | bars, indicators (VWAP, ATR, RSI, relative volume), trade simulation |
| yfinance (Yahoo Finance, unofficial public API) | 5-min, 1-min and daily price bars |
| scikit-learn, joblib | report-only shadow models (gradient boosting, logistic, random forest, stack) |
| sqlite3 (Python standard library) | trade, picks, ledger and order log |
| Upstox sandbox API (Python SDK) | optional order mirroring, sandbox only, no real money |
| Telegram Bot API | optional alerts |
| pywebview (optional) | frameless desktop widget |

No pre-trained models are used; the ML models are trained locally on the system's own saved data. The dashboard is plain
HTML, CSS and JavaScript drawn on a canvas, with no charting library.

## AI assistance
AI coding assistance (Claude) was used while building and documenting this project. The author reviewed, ran and
tested the code, and can explain the design: the opening-range trigger and filters in `engine.py`, the cost gate, the
sizing and daily limits in `main.py`, and why the ML models stay report-only.

## Disclaimer
Educational project. Not investment advice. Paper trading only.
