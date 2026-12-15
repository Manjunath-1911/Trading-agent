# Performance metrics

Two sets of numbers are reported here:

1. **The example strategy in this repository** (a textbook opening-range breakout), fully reproducible with
   `research_method/orb_study.py`.
2. **The private trading system**, summarised as walk-forward retention only. Its rules are not published.

## 1. Example: opening-range breakout on the NASDAQ 100

**Setup.** NASDAQ 100 CFD, 1-minute bars, 2 Jan 2019 – 9 Dec 2026 (vendor data, not redistributed). Opening range = the
first 30 minutes after the 09:30 New York open; buy-stop at its high, sell-stop at its low; stop at the other side;
target 2R; entries until 12:00; flat at 15:55. Cost 1.5 index points per round trip. Stake 0.5 % of balance per trade,
compounded.

![equity curve](results/orb_us100/equity.svg)

| Metric | Value |
|---|---:|
| Trades | 1,965 |
| Win rate | 47.5 % |
| Average trade | +0.056 R |
| Net result | +109.1 R |
| Profit factor | 1.13 |
| Max drawdown | 25.8 R / 12.2 % |
| Longest losing streak | 10 |
| CAGR at 0.5 % stake | 6.7 % |
| Sharpe (monthly, annualised) | 0.88 |

| Year | Trades | Net R | Return |
|---|---:|---:|---:|
| 2019 | 237 | +3.8 | +1.6 % |
| 2020 | 246 | −2.1 | −1.4 % |
| 2021 | 248 | +23.4 | +12.1 % |
| 2022 | 245 | +12.1 | +5.8 % |
| 2023 | 250 | +28.4 | +14.8 % |
| 2024 | 255 | +35.3 | +18.8 % |
| 2025 | 253 | +14.2 | +7.0 % |
| 2026 | 231 | −6.0 | −3.2 % |

### Parameter grid (average R per trade, net R in brackets)

| Range \ target | none | 1R | 1.5R | 2R | 3R |
|---|---:|---:|---:|---:|---:|
| 5 min | +0.073 (+148) | −0.033 (−67) | −0.013 (−25) | −0.016 (−33) | +0.028 (+56) |
| 15 min | +0.052 (+105) | +0.013 (+26) | +0.029 (+58) | +0.051 (+102) | +0.061 (+123) |
| **30 min** | +0.059 (+116) | +0.042 (+82) | +0.046 (+90) | **+0.056 (+109)** | +0.059 (+116) |
| 60 min | +0.030 (+50) | +0.029 (+48) | +0.044 (+75) | +0.035 (+59) | +0.032 (+54) |

The 30-minute row is positive in every cell, and so is most of the 15- and 60-minute rows. The 5-minute row flips
sign between neighbouring cells, which is what noise looks like.

### Is the edge real?

| Test | Result | Reading |
|---|---|---|
| Walk-forward 2021–2026 (each year picks the best cell on earlier years only) | 1,503 trades, +71.3 R, +0.047 R/trade | Positive out of sample, but well below the default cell's +107.4 R over the same years: re-picking each year cost a third of the result |
| Best in-sample cell (5 min, no target) | +0.073 R/trade, deflated Sharpe **0.42** | The top backtest is the least trustworthy: probably luck |
| Default cell (30 min, 2R) | +0.056 R/trade, deflated Sharpe **0.67** | Likely positive, but below the 0.95 a live decision would require |
| Cost 0 / 1.5 / 3.0 points | +0.077 / +0.056 / +0.034 R/trade | The edge survives doubled costs, but thinly |

**Conclusion.** The textbook ORB has a small, probably real edge on the NASDAQ 100 since 2019, but not one strong
enough to trade alone: 2026 is negative and the deflated Sharpe is below the bar. That is the expected outcome for a
public rule, and it is why it is the example here and not a live strategy.

## 2. The private system (walk-forward retention)

Every per-strategy parameter grid (hundreds of cells each) was re-run as a walk-forward, and the whole account
(position limits, loss breaker, prop-firm payout rules) re-simulated on 2023–2026 with every decision taken from
earlier years only:

| Strategy family | Walk-forward keeps (of the hindsight result) |
|---|---:|
| Gold session breakout | 93 % |
| Crypto intraday (short side) | 93 % |
| S&P breakout | 87 % |
| US index momentum | 78 % |
| S&P trend continuation | 56 % (real but over-tuned; flagged for live review) |
| Crypto intraday (exits) | ≥ 100 % |
| **Whole account, 2023–2026** | **≈ 86 %** |

Position sizes are set on the walk-forward numbers, not on the backtest.

## Metric definitions (`tradebot/report.py`)

| Metric | Definition |
|---|---|
| R | Trade result divided by its planned risk (entry-to-stop distance), net of costs |
| Profit factor | Sum of winning R ÷ sum of losing R |
| Max drawdown (R) | Largest peak-to-trough fall of cumulative R |
| Max drawdown (%) | Largest peak-to-trough fall of the balance, compounding each trade at the stake |
| CAGR | Compounded annual growth of the balance between the first and last trade |
| Sharpe | Mean ÷ standard deviation of monthly returns × √12 (months without trades count as 0 %) |
| Deflated Sharpe | Probability that the true Sharpe is above 0 after allowing for the number of variants tried |
