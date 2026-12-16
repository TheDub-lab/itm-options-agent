# Architecture

The system is four small layers connected by files, not a monolith.

```
TradingAgents CLI
   |  -p "..." --json  (headless research)
   v
ta_signal.py  -----------------> signals (sentiment, conviction, thesis, risks)
                                         |
chain_fetch.mjs (yahoo-finance2)          |
   |  normalized option chains             |
   v                                      v
screener.py  <-----------------------------+
   |  strict ITM + liquidity/yield/assignment filters + ranking
   v
out/latest/candidates.json  (order-ticket templates, no execution)
   |
   v
bot/bot.py  ->  risk.py (static, quote, position checks)
              ->  ibkr.py (paper-first) or dryrun.py
              ->  store.py (dedupe, daily caps, kill switch)
```

## Why this shape

- **Research and execution are decoupled.** TradingAgents can be swapped, run on a schedule, or replaced by another producer as long as it writes compatible candidates JSON.
- **Signals are structured.** Free-form research is parsed into a fenced JSON verdict, with a keyword fallback so a parsing failure never silently becomes a trade.
- **Screening is deterministic.** Moneyness, premium, time value, spread, volume, OI, DTE, yield and assignment probability are computed from the chain, not from the LLM.
- **Execution is gated.** Every order passes independent checks; rejections are recorded with reasons in `bot/state.json`.
- **Paper is the default.** Live requires three separate opt-ins.

## Key modules

| File | Responsibility |
|---|---|
| `ta_signal.py` | Runs the CLI, parses `turn.completed`, caches signals for 12h |
| `chain.py` / `tools/chain_fetch.mjs` | Normalizes Yahoo option chains (one dated request per expiry) |
| `quant.py` | Black-Scholes delta / assignment estimate, intrinsic vs time value, annualized yields |
| `screener.py` | Strict-ITM filter, liquidity and risk caps, weighted ranking |
| `report.py` | Markdown report and full JSON payload |
| `main.py` | Orchestration and CLI flags |
| `bot/risk.py` | Pre-trade gates: static, quote collar, position checks |
| `bot/base.py` | BrokerAdapter contract: connect, disconnect, positions, quote, place_order |
| `bot/adapters.py` | Adapter registry; `execution.adapter` selects one |
| `bot/ibkr.py` | IBKR adapter via `ib_async`, paper port by default |
| `bot/dryrun.py` | Simulated adapter + ledger, no broker needed |
| `bot/store.py` | JSON state: dedupe, daily counters, kill switch |

## Scoring

A weighted blend of time-value yield, liquidity, research alignment, ITM depth and assignment risk. Weights live in `config.yaml` and should sum to 1.0. The research view gates *eligibility*; the score decides *order* among eligible candidates.

## Risk model

- **Assignment probability** is a Black-Scholes delta estimate using each contract's implied volatility and the configured risk-free rate. It is an estimate, not a promise.
- **Yield** is reported twice: time-value (extrinsic) yield for ranking, and total-credit yield for reality.
- **Strict ITM** means call strike < spot, put strike > spot, with a small intrinsic buffer.
- Contracts priced at or below intrinsic value are rejected — selling below intrinsic gives away money immediately.

## Extension points

- Add a broker by implementing `connect`, `open_positions`, `quote`, and `place_order` and selecting it in `build_adapter()`.
- Add a signal producer by writing the same `candidates.json` schema.
- Add strategies by adding an entry under `strategies` with its own allowed sentiments.
- Replace Yahoo by rewriting `tools/chain_fetch.mjs`; keep the normalized field names.

## Known limitations

- Yahoo quotes are delayed and sometimes lack bids/IV for longer expiries. Those contracts are skipped rather than guessed.
- The bot does not query share balances for covered-call sizing; `shares_owned` in config is authoritative.
- No position reconciliation beyond avoiding duplicate short-option contracts.
- IB Gateway requires a GUI login and typically needs a daily re-login after the Saturday reset.
