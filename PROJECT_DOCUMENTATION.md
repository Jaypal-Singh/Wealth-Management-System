# AI-Powered Wealth Management & Algorithmic Trading Platform
## Complete Project Documentation

---

## 1. Vision

Ek scalable, secure, research-driven, aur intelligent wealth management ecosystem banana — sirf ek trading bot nahi. Long-term goal:

1. **Phase A**: Profitable, reliable, risk-managed trading algorithms develop karna — Indian index segment (Nifty, Bank Nifty, aur anya major indices) par focus karke
2. **Phase B**: Historical backtesting → paper trading → live market validation ke through algorithms ko continuously improve karna
3. **Phase C**: Jab algorithms alag-alag market conditions me consistently profitable/stable performance dikhayein, tab company establish karna
4. **Phase D**: SEBI/legal/regulatory requirements follow karte hue clients onboard karna, aur unke accounts par AI-driven portfolio management + automated trading services dena

**Core principle**: Trading decisions sirf technical indicators par depend nahi karenge — balki technical + options data + fundamentals + news/sentiment + macroeconomic events + FII/DII activity ko combine karke intelligent decisions liye jayenge, phase-wise built kiya jayega.

---

## 2. System Architecture

```
Data sources → Data layer → Signal generation → Strategy & risk engine → Execution engine
                                                                              ↕
                                                                        Web dashboard
```

### Layers

| Layer | Responsibility | Phase 1 Status |
|---|---|---|
| **Data sources** | Broker API (Angel One SmartAPI), future: news/macro APIs | Not yet connected |
| **Data layer** | Ingestion (WebSocket live ticks) + Storage (TimescaleDB) | Skeleton ready |
| **Signal generation** | Technical + OI/options analysis (later: fundamentals, sentiment, macro) | **Implemented & tested** |
| **Strategy & risk engine** | Signal → trade decision, position sizing, stop-loss, daily loss limits | Skeleton ready |
| **Execution engine** | Paper trading (simulated) / Live trading (real orders) — same interface | Skeleton ready |
| **Web dashboard** | Strategy builder, backtesting, live monitoring, analytics, risk controls | Not started (frontend already exists, needs backend wiring) |

### Design principles followed
- Har layer apna alag Python package hai — naye signal sources (fundamentals/news/macro) future phases me add karna sirf ek nayi file, existing code touch nahi hoga
- `signals/` aur `strategy/` jaan-boojh kar alag rakhe hain — risk rules kabhi bhi signal logic se tangled nahi honi chahiye
- `paper_trading.py` aur `live_trading.py` same function signature share karte hain — paper se live switch karna sirf ek config flag (`TRADING_MODE`) hai, code rewrite nahi

---

## 3. Phase-Wise Intelligence Roadmap

| Phase | Layer Added | Purpose |
|---|---|---|
| **Phase 1** (current) | Technical indicators + Options data (OI, PCR) | Base signal generation |
| **Phase 2** | Fundamentals (earnings, corporate actions, index rebalancing) | Signal filtering/confirmation |
| **Phase 3** | News + Sentiment (NLP-based) | Real-time event risk overlay |
| **Phase 4** | Govt/Macro (RBI policy, budget, FII/DII flow, global cues) | Macro regime filter |

Har phase pehle wale layer ko **replace nahi**, **enhance** karta hai.

---

## 4. Phase 1 Strategy — Full Logic

**Trading focus**: Index options (Nifty, Bank Nifty) — direction signal generation (strategy type — buy/spread/straddle — decide karna abhi baaki hai, ye agla decision point hai)

### Step 1 — Technical Bias (Underlying price se)

Teen indicators, har ek +1 (bullish) ya -1 (bearish):

| Indicator | Bullish Condition | Bearish Condition |
|---|---|---|
| EMA Crossover | 9 EMA > 21 EMA | 9 EMA < 21 EMA |
| Price vs VWAP | Price > VWAP | Price < VWAP |
| RSI | RSI > 50 | RSI < 50 |

**Score**: -3 (strong bearish) se +3 (strong bullish). Score ±2/±3 par hi "bullish"/"bearish" bias set hota hai, warna "neutral" (no trade).

### Step 2 — OI Confirmation (Options chain se)

ATM (At-The-Money) strike par OI buildup pattern check hota hai — price aur OI dono ke direction se:

| Pattern | Price | OI | Matlab |
|---|---|---|---|
| Long Buildup | ↑ | ↑ | Fresh bullish conviction |
| Short Buildup | ↓ | ↑ | Fresh bearish conviction |
| Long Unwinding | ↓ | ↓ | Bullish weakening (position close ho rahi hai) |
| Short Covering | ↑ | ↓ | Weak bounce, naya conviction nahi |

- **Bullish confirmed** = Call me Long Buildup, YA Put me Short Covering
- **Bearish confirmed** = Put me Long Buildup, YA Call me Short Covering
- Technical bias aur OI pattern match nahi karte → trade skip

### Step 3 — PCR Sanity Filter

PCR = Total Put OI / Total Call OI

- PCR < 0.7 aur bias bullish → already call-heavy/possible overbought → trade skip (caution)
- PCR > 1.3 aur bias bearish → already put-heavy/possible oversold → trade skip (caution)

### Final Signal Flow

```
Technical Score (EMA + VWAP + RSI)
        ↓
Technical Bias (bullish/bearish/neutral)
        ↓
OI Confirmation Check (matches bias?)
        ↓
PCR Sanity Filter
        ↓
FINAL SIGNAL: bullish / bearish / no_trade
```

---

## 5. Code Structure

```
trading-platform/
├── app/
│   ├── main.py                       FastAPI entrypoint
│   ├── config.py                     Central settings (.env driven)
│   │
│   ├── data/                         LAYER: Data ingestion + storage
│   │   ├── broker/angel_one.py       Angel One SmartAPI wrapper (skeleton)
│   │   ├── ingestion.py              Live tick WebSocket handler (skeleton)
│   │   └── storage.py                DB read/write functions (skeleton)
│   │
│   ├── signals/                      LAYER: Signal generation — ✅ IMPLEMENTED
│   │   ├── technical.py              EMA, RSI, VWAP, get_technical_score/bias
│   │   ├── options_analysis.py       OI buildup, PCR, Max Pain, OI confirmation
│   │   └── signal_engine.py          Combines everything → final signal
│   │
│   ├── strategy/                     LAYER: Strategy & risk (skeleton)
│   │   ├── risk_management.py        Position sizing, stop-loss, daily loss limit
│   │   └── strategy_engine.py        Signal → trade decision
│   │
│   ├── execution/                    LAYER: Execution (skeleton)
│   │   ├── paper_trading.py          Simulated orders
│   │   └── live_trading.py           Real orders via broker
│   │
│   ├── backtest/backtester.py        Historical strategy testing (skeleton)
│   ├── database/
│   │   ├── models.py                 SQLAlchemy tables: OHLCV, OptionChainSnapshot, Signal, Trade
│   │   └── session.py                DB connection management
│   └── api/routes/                   Endpoints dashboard will call (skeleton)
│       ├── data_routes.py
│       ├── strategy_routes.py
│       └── dashboard_routes.py
│
├── scripts/
│   ├── fetch_historical_data.py      Backfill script (to be implemented)
│   └── test_signal_example.py        ✅ Working mock-data test for signal engine
├── tests/
├── .env.example                      Config template (broker keys, DB URL, risk limits)
├── requirements.txt                  FastAPI, pandas, SQLAlchemy, smartapi-python, vectorbt, etc.
└── README.md
```

### What's actually working right now
Running `python scripts/test_signal_example.py` proves the Phase 1 signal pipeline end-to-end on mock data:
```
Technical score   : 3
Technical bias    : bullish
OI confirmed      : True
PCR               : 0.87
FINAL SIGNAL      : bullish
```

### What's still skeleton (raises `NotImplementedError`)
- Angel One SmartAPI login, historical data fetch, options chain fetch, WebSocket feed
- Database read/write functions
- Risk management calculations (position sizing, stop-loss, daily loss check)
- Strategy engine (strike selection, strategy type decision)
- Paper trading & live trading order placement
- Backtester
- All API routes (dashboard endpoints)

---

## 6. Tech Stack

- **Backend**: Python + FastAPI (async, WebSocket support)
- **Database**: PostgreSQL + TimescaleDB extension (time-series data)
- **Data processing**: Pandas, NumPy
- **Backtesting**: vectorbt
- **Task scheduling**: Celery + Redis
- **Broker integration**: smartapi-python (Angel One), designed to support multiple brokers later
- **Frontend**: Existing website, connects via API

---

## 7. Immediate Next Steps (in order)

1. **Angel One API integration** — login, historical data fetch, options chain fetch (needed before anything can run on real data)
2. **Backtest the Phase 1 signal logic** on real historical Nifty/Bank Nifty data to see if it's actually profitable
3. **Strategy type decision** — once direction signal is validated, decide strike selection + strategy type (directional buy vs. spread)
4. **Risk management implementation** — position sizing, stop-loss, daily loss limits
5. **Paper trading engine** — validate signals against live market without real money
6. **Dashboard backend wiring** — connect existing frontend to these APIs
7. Only after consistent, stable paper trading performance across different market conditions → move toward live trading, then company formation & regulatory compliance (SEBI registration etc.)

---

## 8. Important Reminders

- Phase 1 signal logic is currently validated **only on synthetic/mock data**, not real market data. It must be backtested on real historical data before any conclusions about profitability can be drawn.
- Regulatory compliance (SEBI Research Analyst / Investment Adviser / Portfolio Manager registration) is mandatory before onboarding any external clients — this is a Phase D item, not something to skip.
- Risk management and execution layers are deliberately kept separate from signal logic so that tightening risk rules later never requires touching the strategy code.
