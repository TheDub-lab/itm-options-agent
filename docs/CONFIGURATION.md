# Configuration

## `config.yaml`

| Section | Key | Meaning |
|---|---|---|
| `account` | `buying_power` | Used only to size cash-secured puts |
| `watchlist` | `symbol`, `shares_owned`, `cost_basis` | Covered calls need 100 shares/contract; `cost_basis: null` falls back to spot |
| `strategies` | `enabled`, `allowed_sentiments` | Research-driven eligibility gate per strategy |
| `screen` | `strict_itm`, `itm_buffer_pct` | Call strike < spot, put strike > spot, with an intrinsic buffer |
| `screen` | `min_dte`, `max_dte`, `max_expirations` | Expiry window |
| `screen` | `min_bid`, `max_premium`, `require_bid` | $20/share default cap; never fall back to last price |
| `screen` | `min_extrinsic`, `max_spread_pct`, `min_volume`, `min_open_interest` | Liquidity and sanity filters |
| `screen` | `min_annualized_yield`, `max_assignment_probability` | Applied to time-value yield and delta estimate |
| `screen` | `max_contracts`, `top_per_strategy` | Sizing and output cap |
| `model` | `risk_free_rate`, `dividend_yield`, `fallback_iv` | Black-Scholes inputs; `fallback_iv` replaces implausible IVs |
| `scoring` | `weight_*`, `yield_target` | Ranking weights (should sum to 1.0) |
| `research` | `cli_cmd`, `api_key_source`, limits, cache | TradingAgents invocation and caching |
| `output` | `directory`, `write_chain_json` | Where reports go |

## `bot/config.yaml`

| Section | Key | Meaning |
|---|---|---|
| `execution` | `adapter` | `ibkr` or `dryrun` |
| `execution` | `host`, `paper_port`, `live_port`, `client_id` | IBKR socket settings. TWS paper 7497, Gateway paper 4002 |
| `execution` | `allow_live` | First live gate (must be true in the file) |
| `execution` | `allow_fallback_signals` | Allow trading candidates made without TradingAgents research; default false |
| `execution` | `verify_quotes`, `market_data_type` | Delayed type 3 is fine for paper; no bid means no order |
| `inputs` | `candidates_file`, `poll_seconds`, `max_signal_age_minutes` | Input polling and staleness |
| `limits` | `kill_switch_file`, `max_orders_per_day`, `max_orders_per_symbol_per_day` | Hard caps |
| `limits` | `max_contracts_per_order`, `max_capital_per_day`, `max_open_positions`, `max_spread_pct` | More caps |
| `quote_collar` | `max_below_limit_pct`, `max_above_limit_pct` | Reject stale prices outside the collar |

## Live trading gates

All three must be present:

1. `execution.allow_live: true` in `bot/config.yaml`
2. `--live` on the bot command
3. `IBKR_LIVE_CONFIRM=I_UNDERSTAND` in the environment

There is no fourth path. Paper remains the default everywhere.
