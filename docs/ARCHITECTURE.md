# Architecture

`tradebot` is a single-purpose engine: it turns strategy decisions into broker orders without letting the plumbing turn
an ordinary loss into a breached account. Strategies are pure functions; everything with side effects lives in the
engine and around it.

## Components

```mermaid
flowchart LR
    subgraph Inputs
        MT5F[MT5 terminal<br/>bars + ticks]
        FF[ForexFactory<br/>calendar JSON]
        ENV[.env + LIVE_ARMED<br/>marker]
    end
    subgraph Engine process
        CFG[config.py<br/>typed Config]
        FEED[feed.py<br/>MT5Feed / ReplayFeed]
        CLK[mt5_clock.py<br/>server time → UTC]
        STRAT[strategies/<br/>arm bars → Plan]
        RT[runtime.py<br/>Engine, 1-minute cycle]
        SAFE[safety.py<br/>daily / overall breaker]
        RISK[risk.py<br/>cascade + governor]
        NEWS[news_gate.py<br/>release blackout]
        BRK[broker.py<br/>MT5Broker / SimBroker]
    end
    subgraph Storage
        LED[(ledger.json<br/>shared book + file lock)]
        DB[(trades.db SQLite<br/>+ trades.csv)]
        EV[(events.jsonl<br/>every decision)]
        ST[(safety_state.json)]
    end
    subgraph Offline
        BT[backtest.py]
        REP[report.py<br/>metrics + equity SVG]
        RM[research_method/<br/>walk-forward, deflated Sharpe]
    end
    ENV --> CFG --> RT
    MT5F --> FEED --> RT
    CLK --> FEED
    FF --> NEWS --> RT
    STRAT -->|Plan| RT
    RT --> RISK
    RT <--> SAFE <--> ST
    RT <-->|orders / fills / deals| BRK <--> MT5F
    RT <--> LED
    RT --> DB
    RT --> EV
    STRAT --> BT --> REP
    DB --> REP
    BT --> RM
    TG[Telegram] -.alerts.- RT
```

The same `Strategy` object is used by the live engine (`runtime.py`), the replay tests (`ReplayFeed` + `SimBroker`)
and the backtester (`backtest.py`). `tests/test_backtest.py` checks that the backtester and a full engine replay give
the same trade on the same day.

## One cycle (every minute, at :05)

```mermaid
sequenceDiagram
    participant E as Engine
    participant S as Safety breaker
    participant N as News gate
    participant L as Shared ledger
    participant St as Strategy
    participant B as Broker (MT5)
    E->>S: equity vs day anchor / start balance
    S-->>E: allow | pause | flatten
    E->>N: release within ±15 min?
    E->>L: honour close requests, sync my positions
    loop each strategy, highest rank first
        E->>St: at signal time: arm(closed bars)
        St-->>E: Plan or None
        E->>B: already traded today? adopt open position
        E->>B: size by risk $ → market or resting stop orders (SL/TP at broker)
        E->>B: fill seen → admit to book (or close if refused)
        E->>B: breakeven / abort / hard flat on closed bars
        E->>E: book exit → SQLite + CSV + events.jsonl
    end
```

## How each engineering concern is handled

| Concern | Where | What it does |
|---|---|---|
| Modular architecture | `tradebot/` | Strategy contract (`strategies/base.py`) separate from execution; broker and feed are swappable interfaces (MT5 or simulated) |
| Configuration | `config.py`, `.env.example` | Typed `Config` dataclass from the environment, safe defaults (PAPER, dry run); real orders need `MODE=LIVE`, `DRY_RUN=0` **and** a machine-local `LIVE_ARMED` file |
| Logging and errors | `logging` per module, `events.jsonl` | Every decision, including refusals, is one JSON line; a cycle error is logged and the next cycle runs; a failed broker query is an error, never "flat" |
| API integration | `broker.py`, `feed.py`, `news_gate.py`, `ops.py` | MetaTrader 5 Python API (orders, positions, deals, account), ForexFactory calendar feed, Telegram Bot API (non-blocking thread) |
| Database storage | `ops.TradeLog`, `ledger.py`, `safety.py` | SQLite trade log (queryable) + CSV; JSON ledger under a cross-process lock; persisted breaker state |
| Automated testing | `tests/`, `.github/workflows/tests.yml` | Full-day engine replays on synthetic tapes, backtest/engine parity, ledger, breaker, clock, research tools; CI on every push |
| Risk and recovery | `safety.py`, `risk.py`, `ledger.py`, `runtime.py` | See [RISK_AND_FAILURES.md](RISK_AND_FAILURES.md) |
| Performance reporting | `report.py`, `backtest.py` | Same metrics for a backtest and for the live SQLite log; Markdown report + SVG equity curve |

## Process model in production

```mermaid
flowchart TB
    SUP[Supervisor script<br/>restart 15 s after a crash] --> R1[Index runtime]
    SUP --> R2[Crypto runtime]
    R1 <--> LED[(shared ledger)]
    R2 <--> LED
    R1 --> T[(MT5 terminal, one account)]
    R2 --> T
    DASH[Local dashboard] -.reads.- LOGS[(logs/)]
```

* Each runtime holds an OS-level single-instance lock (`ops.acquire_singleton`): two copies would double every position.
* Stops and targets always sit **at the broker**, so a dead process never leaves a position unprotected.
* On restart the engine adopts open positions from the broker and reads the deal history, so a day is never traded twice.
