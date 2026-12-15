# Risk and failure analysis

The account is a prop-firm account: it is closed the moment equity breaks a daily or overall loss limit. So the design
question is not only "is the strategy profitable?" but "what can turn a normal loss into a breach?"

## Risk layers

| Layer | Control | Default | Code |
|---|---|---|---|
| Trade | Stop loss and target placed **at the broker** with the order | every trade | `runtime.place` |
| Trade | Position sized from risk in $ (stake × balance ÷ stop distance) | 0.5 % per trade | `broker.lots_for_risk` |
| Trade | Refuse a trade whose minimum lot already risks > 1.5 × its stake | 1.5 × | `runtime.granularity_ok` |
| Trade | Skip a market entry more than 2 min late; never chase a level already traded through | 120 s | `runtime.place` |
| Strategy | One trade per strategy per day, even across restarts | — | `runtime.traded_today` |
| Book | At most N open positions, ranked displacement | 3 | `ledger.py` |
| Book | Total open risk capped; a new trade gets only the room left | 3 % | `risk.governor` |
| Account | Drawdown cascade: stakes × 0.5 below −4 %, × 0.3 below −6 % | 4:0.5, 6:0.3 | `risk.cascade_factor` |
| Account | Daily equity breaker (floating P&L included): flatten, halt to next day | 3.75 % | `safety.py` |
| Account | Overall equity breaker: flatten, halt until an operator resets | 9.5 % | `safety.py` |
| Calendar | No exposure from 15 min before to 15 min after high-impact releases (optional) | off | `news_gate.py` |

The breaker limits sit inside the firm's own limits (for example 5 % daily, 10 % overall), so slippage on the flatten
itself still lands inside them.

## Failure modes

| Failure | How it is detected | What the engine does | Tested by |
|---|---|---|---|
| Process crash or kill | Supervisor sees the exit | Restarts in 15 s; adopts open positions from the broker; deal history prevents a second entry the same day | `test_a_restart_never_gives_the_day_a_second_bite` |
| Two copies started | OS file lock held | The second copy exits with code 3 (no restart loop) | `ops.acquire_singleton` |
| Terminal restarts / auto-update | Position query returns `None` | Treated as an **error**, not "no positions"; reconnect every cycle | `broker.ensure_connected` |
| Broker rejects a close | Order result not filled | Position stays tracked, close retried every cycle | `runtime` close_due path |
| Stale or missing bars | Newest bar older than 5 min | No arming; retried, given up after 1 h with a `no_data` event | `runtime.run_once` |
| Broker clock drift / DST | Offset measured from fresh crypto ticks every 10 min | Each bar converted with the offset in force at that bar | `test_offset_measured_from_a_fresh_tick_and_history_converted_per_bar` |
| Equity unknown | Account query fails | Fail **closed** for new entries, but never liquidate at an unknown price | `test_missing_equity_pauses_entries_but_never_liquidates` |
| Restart after a loss | Breaker state on disk, bound to the broker login | The day's used budget is kept; a new login gets a fresh budget | `test_overall_breaker_is_permanent_and_survives_a_restart`, `test_a_new_account_gets_a_fresh_budget` |
| Breaker state file corrupt | Parse error on load | Fail closed: no new entries until checked | `test_corrupt_state_fails_closed` |
| Book full when a market order fills | Fill checked against the ledger | Fill refused and closed back; the book never shows N+1 | `test_a_market_fill_is_refused_and_closed_back_when_the_book_is_full` |
| Daily loss limit reached elsewhere | Equity check each cycle | Cancel all entries, flatten every broker-visible position | `test_the_daily_breaker_flattens_everything` |
| News calendar stale | Cache does not cover `now` | Block new entries (fail closed) | `news_gate.blocked` |
| Alerting endpoint down | Exception in sender thread | Logged and ignored; never delays a trading cycle | `ops.Notifier` |
| Machine sleeps | — | Process holds the system awake (Windows `SetThreadExecutionState`) | `ops.keep_awake` |
| Tests touching live logs | — | Every test runs with its own temporary log folder | `tests/conftest.py` |

## Incidents from production and what changed

| Incident | Cause | Fix |
|---|---|---|
| Open trades "forgotten" after a terminal update | API returned `None`, read as "flat" | A failed query is an error; reconnect |
| A fourth position on a max-3 book | Market fills skipped the book rule (only resting orders were checked) | Admit every fill; found with a replay test |
| Session windows one hour off | Clock offset measured once at start-up, then a DST switch | Per-bar offset, re-measured every 10 min |
| Agent frozen for two hours | Windows Modern Standby | Keep-awake while running |
| Launcher quarantined on first run | Antivirus heuristics | Deployment checklist covers the machine, not only the code |
| 96 fake rows in the forward-test log | Tests wrote into the live audit log | Global test fixture isolates every log |

## Risks that remain

* **Gaps through the stop.** A stop is filled at the next price, not at the stop. Weekend and news gaps can cost more than
  1R. The news gate and the hard flat before the close reduce, but do not remove, this.
* **Strategy decay.** Backtests show what worked; markets change. Every strategy is sized on walk-forward results, not on
  the backtest, and live trades are compared with the backtest trade by trade (`events.jsonl`).
* **One machine, one broker.** A power or internet outage leaves positions protected only by their broker-side stops.
  A VPS removes most of this risk.
* **Manual trading on the same account.** Trades placed by hand are invisible to the engine's book and risk cap, while
  the account's loss limit counts them. The breaker uses account equity, so it still halts trading, but it cannot
  prevent the loss. The safe rule is: no manual trades on an account the engine runs.
* **Model risk in the simulator.** Fills are assumed at the level or the gap open, with a fixed cost. Partial fills,
  requotes and fast-market slippage are not modelled (see [BACKTESTING.md](BACKTESTING.md)).
