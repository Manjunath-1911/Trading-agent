"""The study behind docs/PERFORMANCE.md: the example ORB on real 1-minute index data, end to end.

  1. a 4 x 5 grid (opening range 5/15/30/60 min x target 0/1/1.5/2/3 R), every cell through `tradebot.backtest`
  2. walk-forward: each year from the third on is traded with the cell that scored best on EARLIER years only
  3. deflated Sharpe of the in-sample best and of the default cell, allowing for the 20 cells tried
  4. cost sensitivity of the default cell (30 min, 2R)

Run:  python -m research_method.orb_study --csv data/US100_1m.csv --start 2019-01-01 --cost 1.5 --out docs/results/orb_us100
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from research_method.stats import deflated_sharpe, walk_forward
from tradebot.backtest import load_csv, run
from tradebot.report import metrics, write_report
from tradebot.strategies import OpeningRangeBreakout

RANGES, TARGETS = (5, 15, 30, 60), (0.0, 1.0, 1.5, 2.0, 3.0)
KEEP = ("trades", "win_rate_pct", "avg_r", "total_r", "profit_factor", "max_dd_r", "cagr_pct", "max_dd_pct",
        "sharpe_monthly_ann")


def study(bars, start_day: int, cost: float, out: Path) -> dict:
    year = lambda t: datetime.fromtimestamp(int(t), timezone.utc).year              # noqa: E731
    grid, table, base = {}, {}, None
    for rm in RANGES:
        for rr in TARGETS:
            tr = run(OpeningRangeBreakout(range_min=rm, rr=rr), bars, start_day, cost=cost)
            r, ys = np.array([t.r for t in tr]), np.array([year(t.exit_ts) for t in tr])
            table[(rm, rr)] = {y: r[ys == y] for y in sorted(set(ys))}
            m = metrics(r, [t.exit_ts for t in tr])
            grid["%dm_rr%g" % (rm, rr)] = {k: m[k] for k in KEEP}
            if (rm, rr) == (30, 2.0):
                base = tr
    years = sorted(set().union(*(t.keys() for t in table.values())))
    for t in table.values():
        for y in years:
            t.setdefault(y, np.zeros(0))
    wf, picks = walk_forward(table, years, first_test=2)
    best = max(table, key=lambda c: sum(x.sum() for x in table[c].values()))
    best_r = np.concatenate(list(table[best].values()))
    base_r = np.array([t.r for t in base])
    res = {
        "grid": grid,
        "walk_forward": {"picks": [[int(y), list(c)] for y, c in picks], "trades": len(wf),
                         "total_r": round(float(wf.sum()), 1), "avg_r": round(float(wf.mean()), 3)},
        "in_sample_best": {"cell": list(best), "avg_r": round(float(best_r.mean()), 3),
                           "deflated_sharpe": round(deflated_sharpe(best_r, len(table)), 3)},
        "default_30m_2r": {"avg_r": round(float(base_r.mean()), 3),
                           "deflated_sharpe": round(deflated_sharpe(base_r, len(table)), 3)},
        "cost_sensitivity_30m_2r": {},
    }
    for c in (0.0, cost, 2 * cost):
        r = [t.r for t in run(OpeningRangeBreakout(range_min=30, rr=2.0), bars, start_day, cost=c)]
        res["cost_sensitivity_30m_2r"]["%g" % c] = {"total_r": round(sum(r), 1), "avg_r": round(float(np.mean(r)), 3)}
    m = metrics(base_r, [t.exit_ts for t in base])
    write_report(m, out, title="ORB 30 min, 2R target, %s, cost %g" % (bars.symbol, cost))
    (out / "study.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description="ORB grid, walk-forward and deflated Sharpe on 1-minute data")
    ap.add_argument("--csv", required=True, type=Path)
    ap.add_argument("--symbol", default="US100")
    ap.add_argument("--start", default="2019-01-01")
    ap.add_argument("--cost", type=float, default=1.5)
    ap.add_argument("--out", type=Path, default=Path("reports/orb_study"))
    a = ap.parse_args()
    start = int(datetime.fromisoformat(a.start).replace(tzinfo=timezone.utc).timestamp()) // 86400
    print(json.dumps(study(load_csv(a.csv, a.symbol), start, a.cost, a.out), indent=1))


if __name__ == "__main__":
    main()
