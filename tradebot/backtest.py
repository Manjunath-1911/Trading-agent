"""Bar-by-bar backtester that runs the SAME strategy objects as the live engine.

A strategy's `arm(bars, day)` is called with the history cut at its signal time (bars that have closed by then), so the
backtest cannot see one bar ahead. The Plan is then filled and exited with the simulated broker's rules
(`broker.SimBroker`): a resting stop fills at its level or at the gap open; a stop and a target touched by the same bar
count as the STOP; the stop is fixed from the level, so a gap fill costs R; a level already traded through when the
order would be placed is a miss, never a chase; breakeven and the one-shot abort are judged on closed bars; anything
still open is flat at the deadline bar's close. `tests/test_backtest.py` checks one day against the full engine replay.

Run:  python -m tradebot.backtest --csv data/US100_1m.csv --start 2019-01-01 --cost 1.0 --out reports/orb
      (CSV columns: ts (epoch seconds, bar open, UTC) or time (ISO), open, high, low, close[, volume])
"""
from __future__ import annotations

import argparse
import csv
import logging
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from tradebot.bars import Bars
from tradebot.strategies.base import MARKET, Plan

log = logging.getLogger("tradebot.backtest")


@dataclass
class Trade:
    strategy: str
    symbol: str
    day: int
    side: int
    entry_ts: int
    entry: float
    exit_ts: int
    exit: float
    risk: float
    r: float                    # net of costs
    reason: str                 # stop | target | breakeven | abort | time


def _fill(p: Plan, ts, o, h, l, c, prev_close: float):
    """-> (bar index, side, fill price) of the entry, or None."""
    if p.entry == MARKET:
        return (0, p.side, float(o[0])) if len(ts) else None
    legs = [(1, p.level_up), (-1, p.level_dn)] if p.side == 0 else [(p.side, p.level_up if p.side > 0 else p.level_dn)]
    legs = [(s, lv) for s, lv in legs if not (s * (prev_close - lv) >= 0)]       # already through: missed
    for k in range(len(ts)):
        if ts[k] >= p.expiry_ts:
            return None
        hit = [(s, lv) for s, lv in legs if (h[k] >= lv if s > 0 else l[k] <= lv)]
        if hit:
            if len(hit) == 2:       # both legs in one bar: take the one nearer the open (the order it reached first)
                hit.sort(key=lambda x: abs(o[k] - x[1]))
            s, lv = hit[0]
            return k, s, (max(o[k], lv) if s > 0 else min(o[k], lv))
    return None


def simulate(p: Plan, bars: Bars, cost: float = 0.0) -> Trade | None:
    """Fill and exit one Plan on the bars from its signal time to its deadline. `cost` = round-trip cost in price."""
    w = bars.window(p.signal_ts, p.deadline_ts)
    ts, o, h, l, c = (x[w] for x in (bars.ts, bars.o, bars.h, bars.l, bars.c))
    prev = float(bars.c[w.start - 1]) if w.start > 0 else float("nan")
    f = _fill(p, ts, o, h, l, c, prev)
    if f is None:
        return None
    k0, side, entry = f
    level = entry if p.entry == MARKET else (p.level_up if side > 0 else p.level_dn)
    stop = level - side * p.risk
    tp = level + side * p.rr * p.risk if p.rr else 0.0
    be_done, abort_done = False, False
    exit_px, exit_ts, why = float(c[-1]), int(ts[-1]), "time"
    for k in range(k0, len(ts)):
        if (side > 0 and l[k] <= stop) or (side < 0 and h[k] >= stop):          # stops first, as the broker does
            exit_px, exit_ts, why = stop, int(ts[k]), ("breakeven" if be_done else "stop")
            break
        if tp and ((side > 0 and h[k] >= tp) or (side < 0 and l[k] <= tp)):
            exit_px, exit_ts, why = tp, int(ts[k]), "target"
            break
        mark = side * (c[k] - entry) / p.risk                                    # closed-bar decisions
        if p.abort_ts and not abort_done and np.isfinite(p.abort_r) and ts[k] >= p.abort_ts:
            abort_done = True
            if mark <= p.abort_r:
                exit_px, exit_ts, why = float(c[k]), int(ts[k]), "abort"
                break
        if p.be_r > 0 and not be_done and mark >= p.be_r:
            be_done, stop = True, entry
    r = side * (exit_px - entry) / p.risk - cost / p.risk
    return Trade(p.strategy, p.symbol, p.day, side, int(ts[k0]), entry, exit_ts, float(exit_px), p.risk, float(r), why)


def run(strategy, bars: Bars, start_day: int = 0, end_day: int = 1 << 30, cost: float = 0.0) -> list[Trade]:
    """Every session day in the data: arm on the bars closed by the signal time, then simulate the Plan."""
    days = np.unique(bars.ts // 86400)
    out = []
    for day in days[(days >= start_day) & (days <= end_day)]:
        t_sig = strategy.signal_time(int(day))
        a, b = np.searchsorted(bars.ts, [(int(day) - strategy.history_days) * 86400, t_sig - 59], "left")
        hist = Bars(bars.symbol, *(x[a:b] for x in (bars.ts, bars.o, bars.h, bars.l, bars.c, bars.v)))
        plan = strategy.arm(hist, int(day)) if len(hist) else None
        if plan is not None:
            t = simulate(plan, bars, cost)
            if t is not None:
                out.append(t)
    return out


def load_csv(path: Path, symbol: str) -> Bars:
    import pandas as pd
    df = pd.read_csv(path)
    df.columns = [c.lower() for c in df.columns]
    if "ts" in df:
        ts = df["ts"].to_numpy(np.int64)
    else:                                                                          # ISO times, naive = UTC
        t = pd.to_datetime(df["time"], utc=True)
        ts = ((t - pd.Timestamp(0, tz="UTC")) // pd.Timedelta(seconds=1)).to_numpy(np.int64)   # any resolution
    df = df.iloc[np.argsort(ts, kind="stable")]
    ts = np.sort(ts)
    v = df["volume"].to_numpy(float) if "volume" in df else None
    return Bars.from_arrays(symbol, ts, *(df[c].to_numpy(float) for c in ("open", "high", "low", "close")), v)


def save_trades(trades: list[Trade], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(Trade.__dataclass_fields__))
        w.writeheader()
        w.writerows(asdict(t) for t in trades)


def main() -> None:
    from tradebot.report import metrics, write_report
    from tradebot.strategies import OpeningRangeBreakout

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--csv", required=True, type=Path)
    ap.add_argument("--symbol", default="US100")
    ap.add_argument("--start", default="2019-01-01")
    ap.add_argument("--end", default="2100-01-01")
    ap.add_argument("--cost", type=float, default=0.0, help="round-trip spread + commission, price units")
    ap.add_argument("--rr", type=float, default=2.0)
    ap.add_argument("--range-min", type=int, default=30)
    ap.add_argument("--out", type=Path, default=Path("reports/backtest"))
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    day = lambda s: int(datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp()) // 86400   # noqa: E731
    strat = OpeningRangeBreakout(symbol=a.symbol, rr=a.rr, range_min=a.range_min)
    trades = run(strat, load_csv(a.csv, a.symbol), day(a.start), day(a.end), a.cost)
    save_trades(trades, a.out / "trades.csv")
    m = metrics([t.r for t in trades], [t.exit_ts for t in trades], stake=strat.stake)
    write_report(m, a.out, title="%s %s backtest" % (strat.name, a.symbol))
    log.info("%d trades -> %s", len(trades), a.out)
    for key, val in m.items():
        if not isinstance(val, (list, dict)):
            print("%-16s %s" % (key, val))


if __name__ == "__main__":
    main()
