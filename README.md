# NSE Intraday Paper Trader

A self-running system that tests intraday trading rules on NSE stocks without risking money.

**Flow:** Yahoo prices → rule-based signals → paper trade → optional Upstox sandbox order

## Features
- Cost-aware rules: charges and slippage are included
- Position sizing and daily loss limits
- Evening stock picker and trade settlement
- Local dashboard and desktop widget
- Readiness report before any rule is trusted
- ML models that only report and never place or filter trades
- Upstox sandbox order mirroring

## Status
Paper and sandbox only. No real money, and no proven edge yet.

## Setup and commands
