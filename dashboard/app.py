"""FastAPI app + single-page browser UI. Read-only: never places orders."""

from __future__ import annotations

import asyncio
import re
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from dashboard.service import WatchService
from dashboard.store import SnapshotStore

HTML = """<!doctype html>
<html><head><meta charset="utf-8"><title>ITM Options - Trade Monitor</title>
<style>
body{font-family:system-ui,sans-serif;background:#11151c;color:#e6e9ef;margin:0;padding:20px}
h1{font-size:20px;margin:0 0 4px}.sub{color:#8b94a5;font-size:13px;margin-bottom:18px}
.cards{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:18px}
.card{background:#1b212b;border:1px solid #2b3442;border-radius:8px;padding:12px 16px;min-width:160px}
.card b{display:block;font-size:20px;margin-top:4px}.label{color:#8b94a5;font-size:12px}
table{width:100%;border-collapse:collapse;background:#1b212b;border-radius:8px;overflow:hidden;margin-bottom:18px}
th,td{padding:8px 10px;text-align:left;border-bottom:1px solid #2b3442;font-size:13px}
th{color:#8b94a5;font-weight:500}.pos{color:#4ade80}.neg{color:#f87171}
#banner{padding:10px 14px;border-radius:8px;margin-bottom:14px;background:#16351f;color:#86efac}
#banner.error{background:#3b1d1d;color:#fca5a5}
button{background:#2563eb;border:0;color:#fff;padding:7px 12px;border-radius:6px;cursor:pointer}
</style></head><body>
<h1>Trade monitor</h1>
<div class="sub">Read-only view of your broker · <span id="updated">loading…</span> ·
<button onclick="refresh()">Refresh now</button></div>
<div id="banner"></div>
<div class="cards" id="cards"></div>
<h3>Positions</h3><table id="positions"></table>
<h3>Open orders</h3><table id="orders"></table>
<script>
const ALLOW_CLOSE = __ALLOW_CLOSE__;
const money = v => v === null || v === undefined ? '-' : '$' + Number(v).toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2});
function digits(v,cls=''){return '<td class="'+cls+'">'+(v===null||v===undefined?'-':v)+'</td>'}
function render(d){
  const b=document.getElementById('banner');
  b.className = d.status==='ok' ? '' : 'error';
  b.textContent = d.status==='ok' ? 'Connected' : ('Broker unavailable: '+(d.error||'unknown error')+' (showing last good snapshot)');
  document.getElementById('updated').textContent = d.ts ? new Date(d.ts).toLocaleString() : 'never';
  const a=d.account||{};
  document.getElementById('cards').innerHTML =
    card('Net liquidation',money(a.net_liquidation))+
    card('Cash',money(a.cash))+
    card('Buying power',money(a.buying_power))+
    card('Positions',(d.positions||[]).length)+
    card('Open orders',(d.orders||[]).length);
  let h='<tr><th>Symbol</th><th>Qty</th><th>Avg</th><th>DTE</th><th>Bid</th><th>Ask</th><th>Unrealized</th><th>Close</th></tr>';
  for(const p of d.positions||[]){
    const q=(d.quotes||{})[p.symbol]||{};
    const pnl=p.unrealized_pnl;
    const isOption=/\\d{6}[CP]\\d{8}/.test(p.symbol.replace(/\\s/g,''));
    const btn=(ALLOW_CLOSE&&isOption) ? '<button onclick="closePos(\\''+p.symbol+'\\','+p.quantity+','+(pnl===null?'null':pnl)+')">Close</button>' : '-';
    h+='<tr><td>'+p.symbol+'</td>'+digits(p.quantity)+digits(p.avg_cost&&money(p.avg_cost))+digits(p.dte)+
       digits(q.bid&&money(q.bid))+digits(q.ask&&money(q.ask))+digits(pnl===null?'-':money(pnl),pnl>0?'pos':(pnl<0?'neg':''))+'<td>'+btn+'</td></tr>';
  }
  document.getElementById('positions').innerHTML=h;
  let o='<tr><th>Order</th><th>Symbol</th><th>Action</th><th>Limit</th><th>Status</th></tr>';
  for(const x of d.orders||[]) o+='<tr><td>'+x.order_id+'</td><td>'+x.contract_symbol+'</td><td>'+x.action+'</td><td>'+money(x.limit)+'</td><td>'+x.status+'</td></tr>';
  document.getElementById('orders').innerHTML=o;
}
async function closePos(sym,qty,pnl){
  const msg='Send a BUY-TO-CLOSE order for '+Math.abs(qty)+' contract of '+sym+'?\\nEstimated P&L: '+(pnl===null?'unknown':money(pnl))+'\\nThis places a real order at the current '+ (qty<0?'ask':'bid') + '.';
  if(!confirm(msg)) return;
  const r=await fetch('/api/close',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({symbol:sym,quantity:qty,confirm:true})});
  const d=await r.json();
  alert(d.status==='ok' ? ('Order '+d.order_id+' '+d.status+' @ '+money(d.limit)) : ('Failed: '+(d.error||'unknown')));
  load();
}
function card(l,v){return '<div class="card"><div class="label">'+l+'</div><b>'+v+'</b></div>'}
async function load(){const r=await fetch('/api/snapshot');render(await r.json())}
async function refresh(){await fetch('/api/refresh',{method:'POST'});await load()}
load();setInterval(load,30000);
</script></body></html>"""


@asynccontextmanager
async def lifespan(app: FastAPI):
    service: WatchService = app.state.service
    store: SnapshotStore = app.state.store
    await asyncio.to_thread(service.refresh)
    stop = threading.Event()

    def loop():
        while not stop.wait(app.state.interval):
            service.refresh()

    thread = threading.Thread(target=loop, daemon=True)
    thread.start()
    yield
    stop.set()
    thread.join(timeout=2)


app = FastAPI(title="ITM Options Trade Monitor", lifespan=lifespan)


class CloseRequest(BaseModel):
    symbol: str
    quantity: float
    confirm: bool = False


@app.get("/", response_class=HTMLResponse)
def index():
    return HTML.replace("__ALLOW_CLOSE__", "true" if app.state.allow_close else "false")


@app.get("/api/snapshot")
def snapshot():
    return app.state.store.latest() or {}


@app.get("/api/history")
def history(limit: int = 200):
    return app.state.store.history(min(limit, 500))


@app.get("/api/status")
def status():
    store: SnapshotStore = app.state.store
    return {
        "status": store.get_meta("status"),
        "error": store.get_meta("last_error"),
        "close_enabled": bool(app.state.allow_close),
        "last_close": store.get_meta("last_close"),
    }


@app.post("/api/close")
def close_position(request: CloseRequest):
    if not app.state.allow_close:
        return JSONResponse(status_code=403, content={"status": "error", "error": "close is disabled; start with --allow-close"})
    if not request.confirm:
        return JSONResponse(status_code=400, content={"status": "error", "error": "confirm=true required"})
    if not re.search(r"\d{6}[CP]\d{8}", request.symbol.replace(" ", "")):
        return JSONResponse(status_code=400, content={"status": "error", "error": "only option positions can be closed here"})
    result = app.state.service.close_position(request.symbol, request.quantity)
    app.state.service.refresh()
    return result


@app.post("/api/refresh")
def refresh():
    return app.state.service.refresh()
