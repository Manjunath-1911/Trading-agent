# Backtesting methodology

A backtest is only useful if it answers one question honestly: *what would the live engine have done?* Every choice
below is made to keep the backtest from looking better than live trading can be.

## 1. One code path

Strategies are pure functions of closed bars (`arm(bars, day) -> Plan`). The backtester (`tradebot/backtest.py`), the
replay tests and the live engine call **the same strategy object**. There is no second "research version" of a rule to
drift out of sync.

`tests/test_backtest.py::test_backtest_matches_the_engine_replay_on_the_same_day` runs one day through the full live
engine (simulated broker, minute-by-minute clock) and through the backtester, and requires the same trade and the
same R.

## 2. No look-ahead

* At each day's signal time the strategy receives only bars that have **closed** by then (bar open + 60 s ≤ signal).
  `test_the_signal_cannot_see_the_future` checks this.
* Exits that the broker cannot hold (breakeven, one-shot abort) are decided on closed bars and take effect from the
  next bar, as they do live.
* Parameters are chosen by walk-forward (section 5), never on the period they are scored on.

## 3. Fill model

Copied from the simulated broker (`broker.SimBroker`), so paper trading, tests and backtests agree:

| Situation | Assumption | Why |
|---|---|---|
| Resting stop entry touched | Fill at the level, or at the bar's open if it gapped through | A gap costs; it is never assumed away |
| Level already through when the order would be placed | **No trade** (missed) | Chasing a late breakout selects the losers |
| Both entry legs touched in one bar | The leg nearer the bar's open fills first | Best available guess without tick data |
| Stop and target touched in one bar | **Stop** | Conservative: the worse outcome |
| Stop after a gap fill | Stays where it was planned (from the level) | Matches the live order, so a gap fill loses more than 1R |
| Nothing hit by the deadline | Flat at the last bar's close | The engine's hard flat |
| Costs | Fixed round-trip cost in price units, subtracted from every trade | Spread + commission; see sensitivity in PERFORMANCE.md |

Not modelled: partial fills, requotes, slippage beyond the fixed cost, swap/overnight financing (all trades are
intraday), latency between bar close and order. The cost sensitivity test is the guard against these.

## 4. Data handling

* All timestamps are **true UTC, bar open time**. Broker server time (which shifts with US daylight saving) is converted
  per bar (`mt5_clock.py`), never with one fixed offset.
* Session times are stated in New York time and converted with the time-zone database, so DST changes are exact.
* Repeated bars are dropped on load (`Bars.from_arrays`); a day missing half its opening range is skipped as a holiday or
  a feed gap.
* The study window starts in **2019**. Market behaviour before 2019 differed enough that mixing it into selection was
  judged to do more harm than good; older data is used only as a separate stress test, never to pick parameters.

## 5. From a grid to a decision

1. **Grid.** Every parameter combination is backtested (20 cells for the example).
2. **Walk-forward.** Each year is traded with the cell that scored best on *earlier years only*
   (`research_method/stats.walk_forward`). The stitched result is out-of-sample by construction, and it is the number
   that sizes a strategy.
3. **Deflated Sharpe ratio** (Bailey and López de Prado, 2014). The probability that the edge is real *given how many
   cells were tried*, with skew and fat tails accounted for. The best in-sample cell is the most suspect one.
4. **Placebos.** In the private research, a filter or rule must also beat the same rule applied on shifted dates and on
   random trade orders before it is used.
5. **Fresh data.** Rules found before a data refresh are re-checked on the new months only before they go live.

`python -m research_method.demo_overfitting` shows why steps 2 and 3 matter: with 520 variants of pure noise and a small
real edge, the in-sample winner is a noise strategy.

## 6. Live versus backtest

Every live decision (armed plan, order, fill, refusal, exit) is one line in `events.jsonl`, and closed trades go to
SQLite (`trades.db`). The same `report.py` metrics run on the backtest and on the live log, so the two can be compared
trade by trade and in aggregate.

## Reproduce

```bash
python -m tradebot.backtest --csv data/US100_1m.csv --start 2019-01-01 --cost 1.5 --out reports/orb
python -m research_method.orb_study --csv data/US100_1m.csv --start 2019-01-01 --cost 1.5 --out reports/orb_study
python -m tradebot.report --db logs/trades.db --out reports/live      # the same metrics on live trades
```

CSV columns: `ts` (epoch seconds, bar open, UTC) or `time` (ISO), `open`, `high`, `low`, `close`, optional `volume`.
Market data is not included in the repository (vendor licence).
