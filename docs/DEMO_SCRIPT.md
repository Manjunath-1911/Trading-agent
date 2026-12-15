# Demo video script (about 4 minutes)

Record the screen at 1080p with a terminal, an editor and the GitHub page side by side. Nothing in the demo needs a
broker account: every step runs on replayed or stored data.

| # | Time | Show | Say |
|---|---|---|---|
| 1 | 0:00–0:20 | README on GitHub, the architecture diagram | "An automated intraday trading engine for prop-firm accounts. The design goal is that the plumbing can never turn a normal loss into a breached account." |
| 2 | 0:20–0:50 | `docs/ARCHITECTURE.md`: components, then the one-minute cycle | "Strategies are pure functions that return a plan. The engine handles sizing, orders, exits and the account limits. The same strategy code runs live, in tests and in the backtester." |
| 3 | 0:50–1:20 | `tradebot/strategies/opening_range.py`, then `base.py` (`Plan`) | "This is the whole strategy contract: a signal time and an arm function. The example is a textbook opening-range breakout; the live strategies stay private." |
| 4 | 1:20–2:00 | Terminal: `pytest -q` (32 pass), then open `tests/test_runtime.py::test_a_restart_never_gives_the_day_a_second_bite` | "These are full-day replays of the live engine. This one kills the process mid-trade and restarts it: the engine adopts the open position from the broker and does not enter twice." |
| 5 | 2:00–2:40 | Terminal: `python -m tradebot.backtest --csv data/US100_1m.csv --cost 1.5 --out reports/orb`, then open `reports/orb/report.md` and `equity.svg` | "The backtester uses the same fill rules as the simulated broker. A test checks it against a full engine replay. This is eight years of one-minute NASDAQ data." |
| 6 | 2:40–3:20 | `docs/PERFORMANCE.md`: grid table and the "Is the edge real?" table; then `python -m research_method.demo_overfitting` | "The best backtest cell has a deflated Sharpe of 0.42: probably luck. Walk-forward picks parameters from earlier years only, and that is the number positions are sized on." |
| 7 | 3:20–3:50 | `docs/RISK_AND_FAILURES.md`: risk layers and the incidents table | "Every incident from production became a test: a terminal update that looked like an empty account, a fourth position on a max-three book, a DST switch, Windows sleep." |
| 8 | 3:50–4:10 | GitHub Actions tab, green run | "Tests and the overfitting demo run on every push. Thanks for watching." |

## Before recording

```bash
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt   # Windows; use .venv/bin/pip on Linux/macOS
pytest -q
python -m research_method.demo_overfitting
```

Put a 1-minute CSV at `data/US100_1m.csv` for step 5 (any vendor; columns in BACKTESTING.md). `data/` is git-ignored.

## Optional extra clip: the live engine in paper mode

On Windows with a running MetaTrader 5 terminal: `python -m tradebot.runtime --paper`, then
`Get-Content logs/events.jsonl -Wait` to show decisions arriving once a minute.
