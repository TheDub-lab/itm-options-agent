// Fetches normalized option chains with yahoo-finance2, the same library TradingAgents uses.
// Input on stdin:  {"symbols":["AAPL"],"max_expirations":6}
// Output on stdout: {"as_of":..., "chains":[{symbol, spot, spot_as_of, expirations:[...]}]}
// No trading, no credentials: this is public delayed market data.

// Resolve yahoo-finance2 from this repo's node_modules (installed by scripts/setup.sh),
// or from an explicit path via YAHOO_FINANCE2_MODULE.
const candidates = [
  process.env.YAHOO_FINANCE2_MODULE,
  "yahoo-finance2",
].filter(Boolean);
let YahooFinance;
let lastError;
for (const candidate of candidates) {
  try {
    YahooFinance = (await import(candidate)).default;
    if (typeof YahooFinance === "function") break;
  } catch (err) {
    lastError = err;
  }
}
if (typeof YahooFinance !== "function") {
  console.error("Cannot load yahoo-finance2: " + String(lastError?.message ?? lastError));
  process.exit(1);
}
const yf = new YahooFinance({ suppressNotices: ["yahooSurvey"] });

function num(v) {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

function normContract(c, symbol, expiration) {
  return {
    symbol,
    contract_symbol: c.contractSymbol ?? null,
    type: null, // filled by the caller from which array it came from
    expiration,
    strike: num(c.strike),
    bid: num(c.bid),
    ask: num(c.ask),
    last_price: num(c.lastPrice),
    volume: num(c.volume) ?? 0,
    open_interest: num(c.openInterest) ?? 0,
    implied_volatility: num(c.impliedVolatility),
    quote_as_of: c.lastTradeDate ? new Date(c.lastTradeDate).toISOString() : null,
  };
}

function toDate(v) {
  if (v instanceof Date) return v;
  if (typeof v === "number" || (typeof v === "string" && /^\d+$/.test(v))) {
    const n = Number(v);
    return new Date(n < 1e11 ? n * 1000 : n);
  }
  return new Date(v);
}

async function fetchChain(symbol, maxExpirations) {
  const head = await yf.options(symbol);
  const quote = head.quote ?? {};
  const spot = num(quote.regularMarketPrice);
  const expirations = [];

  const dates = (head.expirationDates ?? []).slice(0, maxExpirations);
  for (const raw of dates) {
    const when = toDate(raw);
    // A dated call keeps bid/ask/IV per expiration; the undated call does not reliably do so.
    let chain = head;
    if (raw !== dates[0]) {
      chain = await yf.options(symbol, { date: when });
    }
    const expiration = when.toISOString().slice(0, 10);
    const bucket = (chain.options ?? [])[0] ?? {};
    const calls = (bucket.calls ?? []).map((c) => ({ ...normContract(c, symbol, expiration), type: "CALL" }));
    const puts = (bucket.puts ?? []).map((p) => ({ ...normContract(p, symbol, expiration), type: "PUT" }));
    expirations.push({ expiration, calls, puts });
  }

  return {
    symbol,
    spot,
    spot_as_of: quote.regularMarketTime ? new Date(quote.regularMarketTime).toISOString() : null,
    currency: quote.currency ?? null,
    expirations,
  };
}

let input = "";
for await (const chunk of process.stdin) input += chunk;
const req = JSON.parse(input || "{}");
const symbols = Array.isArray(req.symbols) ? req.symbols : [];
const maxExpirations = Math.max(1, Math.min(24, req.max_expirations ?? 6));
const chains = [];
const errors = [];

for (const symbol of symbols) {
  try {
    chains.push(await fetchChain(String(symbol).toUpperCase().trim(), maxExpirations));
  } catch (err) {
    errors.push({ symbol, error: String(err?.message ?? err) });
  }
}

process.stdout.write(JSON.stringify({ as_of: new Date().toISOString(), chains, errors }) + "\n");
