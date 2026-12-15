"""The backtester must agree with the live engine, and the report must compute what it says."""
import json

import numpy as np

from conftest import DAY, breakout_up, day_bars
from test_runtime import replay
from tradebot.backtest import load_csv, run, simulate
from tradebot.bars import Bars
from tradebot.ops import TradeLog
from tradebot.report import from_trade_log, metrics, write_report
from tradebot.strategies import OpeningRangeBreakout
from tradebot.strategies.base import STOP, Plan, ny_ts


def test_backtest_matches_the_engine_replay_on_the_same_day(cfg):
    for rr in (2.0, 0.0):                                                 # target exit, then time exit
        orb = OpeningRangeBreakout(rr=rr)
        bars = day_bars("US100", breakout_up)
        (t,) = run(orb, bars)
        replay(cfg, [orb], {"US100": bars})
        live = [json.loads(x) for x in (cfg.log_dir / "events.jsonl").read_text().splitlines()]
        ex = [e for e in live if e["kind"] == "exit"][-1]
        assert abs(t.r - ex["r"]) < 1e-9 and t.reason == ("target" if rr else "time") and t.side == 1


def test_the_signal_cannot_see_the_future():
    seen = []

    class Spy(OpeningRangeBreakout):
        def arm(self, bars, day):
            seen.append(int(bars.ts[-1]))
            return super().arm(bars, day)

    s = Spy()
    run(s, day_bars("US100", breakout_up))
    assert seen and seen[0] + 60 <= s.signal_time(DAY)                     # last bar handed over has CLOSED


def _bars(rows, t0):
    ts = t0 + 60 * np.arange(len(rows))
    a = np.array(rows, float)
    return Bars("X", ts, a[:, 0], a[:, 1], a[:, 2], a[:, 3], np.ones(len(ts)))


def _plan(t0, **kw):
    base = dict(strategy="T", symbol="X", day=DAY, side=1, entry=STOP, level_up=101.0, level_dn=np.nan, risk=2.0,
                rr=2.0, be_r=0.0, signal_ts=t0 + 60, expiry_ts=t0 + 3600, deadline_ts=t0 + 7200)
    base.update(kw)
    return Plan(**base)


def test_stop_wins_when_one_bar_touches_stop_and_target_and_costs_come_off():
    t0 = ny_ts(DAY, 10, 0)
    b = _bars([(100, 100, 100, 100), (100, 101.5, 100, 101), (101, 106, 98, 100)], t0)
    t = simulate(_plan(t0), b, cost=0.5)
    assert t.reason == "stop" and abs(t.r - (-1.0 - 0.25)) < 1e-9


def test_a_gap_through_the_level_fills_at_the_open_and_a_level_already_through_is_missed():
    t0 = ny_ts(DAY, 10, 0)
    gap = simulate(_plan(t0), _bars([(100, 100, 100, 100), (103, 106, 103, 105), (105, 105.5, 104, 105)], t0))
    assert gap.entry == 103.0 and gap.reason == "target" and abs(gap.r - 1.0) < 1e-9   # stop/target stay off the level
    assert simulate(_plan(t0), _bars([(101, 102, 101, 102), (102, 110, 102, 109)], t0)) is None


def test_breakeven_moves_the_stop_after_a_closed_bar():
    t0 = ny_ts(DAY, 10, 0)
    b = _bars([(100, 100, 100, 100), (100, 101.5, 100, 101), (101, 103.5, 101, 103), (103, 103, 100, 100)], t0)
    t = simulate(_plan(t0, be_r=1.0), b)
    assert t.reason == "breakeven" and t.r == 0.0


def test_metrics_and_report(tmp_path):
    year = 365 * 86400
    r = [1.0, -1.0, 2.0, -1.0, -1.0, 0.5]
    ts = [1_600_000_000 + i * year // 6 for i in range(6)]
    m = metrics(r, ts, stake=0.01)
    assert m["trades"] == 6 and m["total_r"] == 0.5 and m["max_dd_r"] == 2.0 and m["max_losing_streak"] == 2
    assert m["profit_factor"] == round(3.5 / 3.0, 2) and m["win_rate_pct"] == 50.0
    assert abs(m["equity"][-1] - np.prod([1 + 0.01 * x for x in r])) < 1e-12
    p = write_report(m, tmp_path)
    assert "| total_r | 0.5 |" in p.read_text() and (tmp_path / "equity.svg").read_text().startswith("<svg")


def test_csv_loader_reads_epoch_or_iso_times(tmp_path):
    p = tmp_path / "a.csv"
    p.write_text("time,open,high,low,close\n2025-10-14 13:31:00,2,3,1,2\n2025-10-14 13:30:00,1,2,0,1\n")
    b = load_csv(p, "X")
    assert list(b.ts) == [1760448600, 1760448660] and list(b.o) == [1.0, 2.0]       # sorted, UTC
    q = tmp_path / "b.csv"
    q.write_text("ts,Open,High,Low,Close,Volume\n1760448600,1,2,0,1,5\n")
    assert load_csv(q, "X").v[0] == 5.0


def test_report_reads_the_live_sqlite_trade_log(tmp_path):
    log = TradeLog(tmp_path)
    log.log(ts="2025-10-14T15:00:00+00:00", strategy="ORB", r=2.0)
    log.log(ts="2025-10-15T15:00:00+00:00", strategy="ORB", r=float("nan"))   # unpriced exit: left out
    log.log(ts="2025-10-16T15:00:00+00:00", strategy="ORB", r=-1.0)
    r, ts = from_trade_log(tmp_path / "trades.db")
    assert r == [2.0, -1.0] and ts[0] < ts[1]
