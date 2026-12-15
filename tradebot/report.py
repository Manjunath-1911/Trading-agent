"""Performance reporting: one set of metrics for backtests and for the live trade log.

Inputs are per-trade results in R (1R = the trade's planned risk) and their close times. Account figures compound
each trade at a fixed `stake` (fraction of balance risked per trade), which is how the engine sizes positions.

Run on the live log:  python -m tradebot.report --db logs/trades.db --out reports/live
"""
from __future__ import annotations

import argparse
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import numpy as np


def _year_month(ts) -> tuple[np.ndarray, np.ndarray]:
    d = [datetime.fromtimestamp(int(t), timezone.utc) for t in ts]
    return np.array([x.year for x in d]), np.array([x.year * 12 + x.month - 1 for x in d])


def metrics(r, ts, stake: float = 0.005) -> dict:
    """Trade, R and account statistics. `ts` = each trade's close time (epoch seconds)."""
    r = np.asarray(r, float)
    ts = np.asarray(ts, np.int64)
    o = np.argsort(ts, kind="stable")
    r, ts = r[o], ts[o]
    n = len(r)
    if not n:
        return {"trades": 0}
    eq_r = np.r_[0.0, np.cumsum(r)]
    bal = np.r_[1.0, np.cumprod(1 + stake * r)]
    dd_pct = 1 - bal / np.maximum.accumulate(bal)
    years = max((ts[-1] - ts[0]) / (365.25 * 86400), 1 / 12)
    yr, mon = _year_month(ts)
    months = np.arange(mon.min(), mon.max() + 1)
    m_ret = np.array([np.prod(1 + stake * r[mon == m]) - 1 for m in months])     # flat months count as 0 %
    losses = r[r < 0]
    streak = run = 0
    for x in r:
        run = run + 1 if x < 0 else 0
        streak = max(streak, run)
    by_year = {int(y): {"trades": int((yr == y).sum()), "total_r": round(float(r[yr == y].sum()), 1),
                        "return_pct": round(100 * (np.prod(1 + stake * r[yr == y]) - 1), 1)} for y in np.unique(yr)}
    return {
        "trades": n,
        "win_rate_pct": round(100 * float((r > 0).mean()), 1),
        "avg_r": round(float(r.mean()), 3),
        "total_r": round(float(r.sum()), 1),
        "profit_factor": round(float(r[r > 0].sum() / -losses.sum()), 2) if len(losses) else float("inf"),
        "max_dd_r": round(float(np.max(np.maximum.accumulate(eq_r) - eq_r)), 1),
        "max_losing_streak": int(streak),
        "stake_pct": round(100 * stake, 2),
        "cagr_pct": round(100 * (float(bal[-1]) ** (1 / years) - 1), 1),
        "max_dd_pct": round(100 * float(dd_pct.max()), 1),
        "sharpe_monthly_ann": round(float(m_ret.mean() / m_ret.std(ddof=1) * np.sqrt(12)), 2) if len(m_ret) > 2
        and m_ret.std(ddof=1) > 0 else float("nan"),
        "first": datetime.fromtimestamp(int(ts[0]), timezone.utc).date().isoformat(),
        "last": datetime.fromtimestamp(int(ts[-1]), timezone.utc).date().isoformat(),
        "by_year": by_year,
        "equity": bal.tolist(),
    }


def equity_svg(equity, width: int = 720, height: int = 240, title: str = "") -> str:
    """A dependency-free SVG line chart of the balance curve (log scale, start = 1.0)."""
    y = np.log(np.maximum(np.asarray(equity, float), 1e-9))
    pad = 30
    lo, hi = float(y.min()), float(y.max())
    span = hi - lo or 1.0
    xs = pad + (width - 2 * pad) * np.arange(len(y)) / max(len(y) - 1, 1)
    ys = height - pad - (height - 2 * pad) * (y - lo) / span
    pts = " ".join("%.1f,%.1f" % p for p in zip(xs, ys))
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" font-family="sans-serif" font-size="12">'
            '<rect width="100%%" height="100%%" fill="white"/>'
            '<text x="%d" y="18">%s (x%.2f, log scale)</text>'
            '<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#bbb"/>'
            '<polyline fill="none" stroke="#2a6fdb" stroke-width="1.5" points="%s"/></svg>'
            % (width, height, pad, title, float(np.exp(y[-1])), pad, height - pad, width - pad, height - pad, pts))


def write_report(m: dict, out: Path, title: str = "Performance") -> Path:
    out.mkdir(parents=True, exist_ok=True)
    (out / "equity.svg").write_text(equity_svg(m.get("equity", [1.0]), title=title), encoding="utf-8")
    lines = ["# %s" % title, "", "| metric | value |", "|---|---:|"]
    lines += ["| %s | %s |" % (k, v) for k, v in m.items() if k not in ("by_year", "equity")]
    lines += ["", "| year | trades | net R | return % |", "|---|---:|---:|---:|"]
    lines += ["| %d | %d | %+.1f | %+.1f |" % (y, v["trades"], v["total_r"], v["return_pct"])
              for y, v in m.get("by_year", {}).items()]
    lines += ["", "![equity](equity.svg)", ""]
    path = out / "report.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def from_trade_log(db: Path) -> tuple[list, list]:
    """(R, close time) of every closed trade in the engine's SQLite trade log (`ops.TradeLog`)."""
    con = sqlite3.connect(str(db))
    rows = con.execute("SELECT ts, r FROM trades WHERE r NOT IN ('', 'nan')").fetchall()
    con.close()
    ts = [int(datetime.fromisoformat(t).timestamp()) for t, _ in rows]
    return [float(x) for _, x in rows], ts


def main() -> None:
    ap = argparse.ArgumentParser(description="Performance report from the live trade log")
    ap.add_argument("--db", type=Path, default=Path("logs/trades.db"))
    ap.add_argument("--stake", type=float, default=0.005)
    ap.add_argument("--out", type=Path, default=Path("reports/live"))
    a = ap.parse_args()
    r, ts = from_trade_log(a.db)
    m = metrics(r, ts, a.stake)
    print(write_report(m, a.out, title="Live trades"))


if __name__ == "__main__":
    main()
