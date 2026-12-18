// Amberline Terminal frontend: plain JS, no build step.
const $ = s => document.querySelector(s);
const state = { sym: "^GSPC", period: "1y", style: localStorage.getItem("chartStyle") || "line", sectorKey: "chg_pct", market: null, quote: null, bt: null };
const DISPLAY = { "^GSPC": "SPX", "^DJI": "INDU", "^IXIC": "CCMP", "^RUT": "RTY", "^VIX": "VIX", "^TNX": "US10Y",
  "^FTSE": "UKX", "^GDAXI": "DAX", "^N225": "NKY", "^HSI": "HSI", "GC=F": "GOLD", "CL=F": "WTI", "BTC-USD": "BTC" };
const disp = s => DISPLAY[s] || s;

// ---------- formatting
const fmt = (v, d = 2) => v == null ? "—" : Number(v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
const sign = v => v == null ? "flat" : v > 0 ? "up" : v < 0 ? "down" : "flat";
const pct = (v, d = 2) => v == null ? `<span class="flat">—</span>` : `<span class="${sign(v)}">${v > 0 ? "+" : ""}${fmt(v, d)}%</span>`;
const chg = (v, d = 2) => v == null ? "—" : `<span class="${sign(v)}">${v > 0 ? "+" : ""}${fmt(v, d)}</span>`;
const big = v => v == null ? "—" : v >= 1e12 ? fmt(v / 1e12) + "T" : v >= 1e9 ? fmt(v / 1e9) + "B" : v >= 1e6 ? fmt(v / 1e6) + "M" : fmt(v, 0);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const say = t => { $("#msg").textContent = t; clearTimeout(say.t); say.t = setTimeout(() => $("#msg").textContent = "", 4000); };

async function api(path) {
  const r = await fetch(path);
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
  return r.json();
}
function setFeed(demo) {
  const f = $("#feed");
  f.textContent = demo ? "DEMO DATA" : "LIVE · " + new Date().toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", second: "2-digit" });
  f.title = demo ? "" : "Prices update automatically about every 30 seconds (Yahoo Finance, real-time for most US stocks).";
  f.className = "pill " + (demo ? "demo" : "live");
  $("#demo-banner").classList.toggle("hidden", !demo);
}

// ---------- canvas helpers
function setupCanvas(c) {
  const dpr = window.devicePixelRatio || 1, r = c.getBoundingClientRect();
  c.width = Math.max(1, r.width * dpr); c.height = Math.max(1, r.height * dpr);
  const ctx = c.getContext("2d"); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return { ctx, w: r.width, h: r.height };
}
function sparkline(values, up) {
  const c = document.createElement("canvas"); c.className = "spark";
  requestAnimationFrame(() => {
    const { ctx, w, h } = setupCanvas(c); const v = values.filter(x => x != null);
    if (v.length < 2) return;
    const lo = Math.min(...v), hi = Math.max(...v), sx = w / (v.length - 1), sy = (h - 2) / ((hi - lo) || 1);
    ctx.strokeStyle = up ? "#2ee07a" : "#ff4d4d"; ctx.lineWidth = 1.2; ctx.beginPath();
    v.forEach((y, i) => { const X = i * sx, Y = h - 1 - (y - lo) * sy; i ? ctx.lineTo(X, Y) : ctx.moveTo(X, Y); });
    ctx.stroke();
  });
  return c;
}
function niceTicks(lo, hi, n = 6) {
  const span = hi - lo || 1, step0 = span / n, mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map(m => m * mag).find(s => s >= step0);
  const out = []; for (let t = Math.ceil(lo / step) * step; t <= hi; t += step) out.push(t); return out;
}

// ---------- market overview
function renderAnalyzer(m) {
  const s = m.spx; if (!s) { $("#analyzer").innerHTML = "No S&P data"; return; }
  const trendCls = /DOWN|WEAK/.test(s.trend) ? "down" : /UP/.test(s.trend) ? "up" : "flat";
  const vix = s.vix, vixTxt = vix == null ? "—" : vix < 15 ? "CALM" : vix < 20 ? "NORMAL" : vix < 30 ? "ELEVATED" : "FEARFUL";
  const regime = [
    s.vs_sma200 > 0 ? "above its 200-day average (long-term uptrend)" : "below its 200-day average (long-term downtrend)",
    s.vs_sma50 > 0 ? "above its 50-day" : "below its 50-day",
  ];
  $("#analyzer").innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:baseline">
      <div><span class="big">${fmt(s.last)}</span> <span>${chg(s.chg)} ${pct(s.chg_pct)}</span></div>
      <div class="sub">${m.as_of}</div></div>
    <div class="verdict">TREND: <b class="${trendCls}">${s.trend}</b><br>
      <span class="sub">Index is ${regime[0]} and ${regime[1]}.${s.cross ? ` Last ${s.cross.type.toLowerCase()} on ${s.cross.date}.` : ""}</span></div>
    <div class="kv">
      <span class="k">1M</span><span class="v">${pct(s.ret_1m)}</span><span class="k">YTD</span><span class="v">${pct(s.ret_ytd)}</span>
      <span class="k">3M</span><span class="v">${pct(s.ret_3m)}</span><span class="k">1Y</span><span class="v">${pct(s.ret_1y)}</span>
      <span class="k">vs 50D</span><span class="v">${pct(s.vs_sma50)}</span><span class="k">vs 200D</span><span class="v">${pct(s.vs_sma200)}</span>
      <span class="k">Off high</span><span class="v">${pct(s.cur_dd)}</span><span class="k">VIX</span><span class="v">${fmt(vix)} <span class="sub">${vixTxt}</span></span>
    </div>
    <div style="margin-top:6px" class="sub">SECTOR BREADTH: ${s.sectors_up_today}/${s.sectors_total} up today · ${fmt(s.breadth50, 0)}% above 50D · ${fmt(s.breadth200, 0)}% above 200D</div>
    <div class="meter"><i style="width:${s.breadth50}%"></i></div>`;
}
function renderMonitor(m) {
  const t = $("#monitor");
  t.innerHTML = `<tr><th>INDEX</th><th>LAST</th><th>1D</th><th>YTD</th><th>30D</th></tr>`;
  m.indices.forEach(r => {
    const tr = document.createElement("tr"); tr.className = "click";
    tr.innerHTML = `<td><span class="sym">${disp(r.sym)}</span> <span class="sub">${esc(r.name)}</span></td>
      <td class="n">${fmt(r.last)}</td><td class="n">${pct(r.chg_pct)}</td><td class="n">${pct(r.ret_ytd, 1)}</td><td class="n"></td>`;
    tr.lastElementChild.appendChild(sparkline(r.spark, (r.spark.at(-1) ?? 0) >= (r.spark[0] ?? 0)));
    tr.onclick = () => load(r.sym); t.appendChild(tr);
  });
}
function renderSectors() {
  const m = state.market; if (!m) return; const k = state.sectorKey;
  const rows = [...m.sectors].sort((a, b) => (b[k] ?? -1e9) - (a[k] ?? -1e9));
  const max = Math.max(...rows.map(r => Math.abs(r[k] ?? 0)), 0.01);
  $("#sectors").innerHTML = rows.map(r => {
    const v = r[k] ?? 0, w = Math.abs(v) / max * 50;
    const style = v >= 0 ? `left:50%;width:${w}%;background:#2ee07a` : `right:50%;width:${w}%;background:#ff4d4d`;
    return `<div class="secrow" data-sym="${r.sym}"><span><span class="sym">${r.sym}</span> <span class="sub">${r.name}</span></span>
      <div class="bar"><span class="mid"></span><i style="${style}"></i></div><span style="text-align:right">${pct(r[k], 1)}</span></div>`;
  }).join("");
  document.querySelectorAll(".secrow").forEach(el => el.onclick = () => load(el.dataset.sym));
}
async function loadMarket() {
  try {
    const m = await api("/api/market"); state.market = m; setFeed(m.demo);
    renderAnalyzer(m); renderMonitor(m); renderSectors();
  } catch (e) { $("#analyzer").innerHTML = `<span class="down">Market data error: ${esc(e.message)}</span>`; }
}
state.recent = JSON.parse(localStorage.getItem("recent") || "[]");
function addRecent(sym) {
  if (!sym || sym === "^GSPC") return;
  state.recent = [sym, ...state.recent.filter(x => x !== sym)].slice(0, 8);
  localStorage.setItem("recent", JSON.stringify(state.recent)); loadWatch();
}
async function loadWatch() {
  try {
    const w = await api("/api/watchlist?syms=" + encodeURIComponent(state.recent.join(","))), t = $("#watch");
    t.innerHTML = `<tr><th>TICKER</th><th>LAST</th><th>CHG</th><th>%CHG</th><th>YTD</th><th>30D</th></tr>`;
    w.rows.forEach(r => {
      const tr = document.createElement("tr"); tr.className = "click" + (r.sym === state.sym ? " sel" : ""); tr.dataset.sym = r.sym;
      tr.innerHTML = `<td><span class="sym">${disp(r.sym)}</span><div class="sub">${esc(r.name)}</div></td><td class="n">${fmt(r.last)}</td>
        <td class="n">${chg(r.chg)}</td><td class="n">${pct(r.chg_pct)}</td><td class="n">${pct(r.ret_ytd, 1)}</td><td class="n"></td>`;
      tr.lastElementChild.appendChild(sparkline(r.spark, (r.spark.at(-1) ?? 0) >= (r.spark[0] ?? 0)));
      tr.onclick = () => load(r.sym); t.appendChild(tr);
    });
    if (!state.recent.length) t.insertAdjacentHTML("beforeend", `<tr><td colspan=6 class="sub" style="padding-top:8px">Type any ticker in the command bar (e.g. AAPL). Stocks you look up appear here.</td></tr>`);
  } catch (e) { $("#watch").innerHTML = `<tr><td class="down">${esc(e.message)}</td></tr>`; }
}

// ---------- price chart
function drawChart(hover) {
  const q = state.quote; if (!q) return;
  const c = $("#chart"), { ctx, w, h } = setupCanvas(c), bars = q.bars;
  ctx.clearRect(0, 0, w, h);
  const padR = 64, padB = 22, padT = 8, volH = Math.min(70, h * 0.18), plotW = w - padR - 6, priceH = h - padB - padT - volH - 6;
  const vals = bars.flatMap(b => [b.h, b.l, b.s50, b.s200]).concat(q.period === "1d" ? [q.prev_close] : []).filter(v => v != null);
  let lo = Math.min(...vals), hi = Math.max(...vals); const pad = (hi - lo) * 0.05; lo -= pad; hi += pad;
  const X = i => 6 + (i + 0.5) * plotW / bars.length, Y = v => padT + (hi - v) / (hi - lo) * priceH;
  // grid + axis
  ctx.font = "11px Menlo, monospace"; ctx.fillStyle = "#7d8692"; ctx.strokeStyle = "#151a20"; ctx.lineWidth = 1;
  niceTicks(lo, hi).forEach(t => { const y = Math.round(Y(t)) + .5; ctx.beginPath(); ctx.moveTo(6, y); ctx.lineTo(6 + plotW, y); ctx.stroke(); ctx.fillText(fmt(t, t < 10 ? 2 : t < 1000 ? 1 : 0), plotW + 12, y + 4); });
  const nLabels = Math.max(2, Math.floor(plotW / 110)), every = Math.ceil(bars.length / nLabels);
  for (let i = 0; i < bars.length; i += every) { const x = X(i); ctx.beginPath(); ctx.moveTo(x, padT); ctx.lineTo(x, h - padB); ctx.stroke(); ctx.fillText(bars[i].lab || bars[i].t.slice(bars.length > 300 ? 0 : 2, bars.length > 300 ? 7 : 10), Math.max(4, x - 26), h - 6); }
  // volume
  const vmax = Math.max(...bars.map(b => b.v || 0)) || 1, vBase = h - padB, bw = Math.max(1, plotW / bars.length * 0.7);
  bars.forEach((b, i) => { ctx.fillStyle = b.c >= b.o ? "#2ee07a40" : "#ff4d4d40"; const vh = (b.v || 0) / vmax * volH; ctx.fillRect(X(i) - bw / 2, vBase - vh, bw, vh); });
  // price: candles if few bars, else line + area
  if (state.style === "candle") {
    bars.forEach((b, i) => { const up = b.c >= b.o; ctx.strokeStyle = ctx.fillStyle = up ? "#2ee07a" : "#ff4d4d";
      ctx.beginPath(); ctx.moveTo(X(i), Y(b.h)); ctx.lineTo(X(i), Y(b.l)); ctx.stroke();
      const y1 = Y(Math.max(b.o, b.c)), y2 = Y(Math.min(b.o, b.c)); ctx.fillRect(X(i) - bw / 2, y1, bw, Math.max(1, y2 - y1)); });
  } else {
    const lineCol = q.period === "1d" && q.prev_close ? (bars.at(-1).c >= q.prev_close ? "#2ee07a" : "#ff4d4d") : "#ffa028";
    const g = ctx.createLinearGradient(0, padT, 0, padT + priceH); g.addColorStop(0, lineCol + "33"); g.addColorStop(1, lineCol + "00");
    ctx.beginPath(); bars.forEach((b, i) => i ? ctx.lineTo(X(i), Y(b.c)) : ctx.moveTo(X(i), Y(b.c)));
    ctx.strokeStyle = lineCol; ctx.lineWidth = 1.5; ctx.stroke();
    ctx.lineTo(X(bars.length - 1), padT + priceH); ctx.lineTo(X(0), padT + priceH); ctx.fillStyle = g; ctx.fill();
  }
  const line = (key, color) => { ctx.beginPath(); let s = false; ctx.strokeStyle = color; ctx.lineWidth = 1.3;
    bars.forEach((b, i) => { if (b[key] == null) return; s ? ctx.lineTo(X(i), Y(b[key])) : (ctx.moveTo(X(i), Y(b[key])), s = true); }); ctx.stroke(); };
  line("s50", "#4fa3ff"); line("s200", "#ff5fd2");
  if (q.period === "1d" && q.prev_close != null) {
    const py = Math.round(Y(q.prev_close)) + .5; ctx.strokeStyle = "#9aa3ad"; ctx.lineWidth = 1; ctx.setLineDash([2, 4]);
    ctx.beginPath(); ctx.moveTo(6, py); ctx.lineTo(6 + plotW, py); ctx.stroke(); ctx.setLineDash([]);
    ctx.fillStyle = "#9aa3ad"; ctx.font = "11px Menlo, monospace"; ctx.fillText(`PREV CLOSE ${fmt(q.prev_close)}`, 10, py - 4);
  }
  // last price tag
  const last = bars.at(-1).c, ly = Y(last); ctx.fillStyle = "#ffa028"; ctx.fillRect(plotW + 8, ly - 8, padR - 6, 16);
  ctx.fillStyle = "#000"; ctx.fillText(fmt(last), plotW + 11, ly + 4);
  // drag-to-measure selection
  state.geo = { plotW, n: bars.length };
  const sel = state.sel, tip = $("#crosshair");
  if (sel && sel.a !== sel.b && bars[sel.a] && bars[sel.b]) {
    const i0 = Math.min(sel.a, sel.b), i1 = Math.max(sel.a, sel.b), b0 = bars[i0], b1 = bars[i1];
    const d = b1.c - b0.c, p = d / b0.c * 100, up = d >= 0, col = up ? "#2ee07a" : "#ff4d4d";
    ctx.fillStyle = up ? "#2ee07a1c" : "#ff4d4d1c"; ctx.fillRect(X(i0), padT, X(i1) - X(i0), h - padB - padT);
    if (state.style !== "candle") {
      ctx.beginPath(); for (let i = i0; i <= i1; i++) i === i0 ? ctx.moveTo(X(i), Y(bars[i].c)) : ctx.lineTo(X(i), Y(bars[i].c));
      ctx.strokeStyle = col; ctx.lineWidth = 2.2; ctx.stroke();
    }
    ctx.strokeStyle = col; ctx.lineWidth = 1;
    [i0, i1].forEach(i => { ctx.beginPath(); ctx.moveTo(X(i), padT); ctx.lineTo(X(i), h - padB); ctx.stroke();
      ctx.beginPath(); ctx.arc(X(i), Y(bars[i].c), 4, 0, 7); ctx.fillStyle = col; ctx.fill(); });
    const seg = bars.slice(i0, i1 + 1), hiR = Math.max(...seg.map(b => b.h)), loR = Math.min(...seg.map(b => b.l));
    const cal = Math.round((new Date(b1.t) - new Date(b0.t)) / 864e5);
    const lines = [[`${b0.t}  ->  ${b1.t}`, "#d9dde3"],
      [`${up ? "+" : "-"}$${fmt(Math.abs(d))}   (${up ? "+" : ""}${fmt(p)}%)`, col],
      [`${fmt(b0.c)} -> ${fmt(b1.c)}`, "#d9dde3"],
      [q.intraday ? intradaySpan(b0, b1, seg, i1 - i0) : `${cal} days · ${i1 - i0} trading days`, "#7d8692"],
      [`Range high ${fmt(hiR)} · low ${fmt(loR)}`, "#7d8692"]];
    ctx.font = "bold 14px Menlo, monospace";
    const bw2 = Math.max(...lines.map(l => ctx.measureText(l[0]).width)) + 24, bh = lines.length * 17 + 10;
    const bx = Math.max(8, Math.min((X(i0) + X(i1)) / 2 - bw2 / 2, plotW - bw2)), by = padT + 6;
    ctx.fillStyle = "#000000e0"; ctx.fillRect(bx, by, bw2, bh); ctx.strokeStyle = col; ctx.strokeRect(bx + .5, by + .5, bw2, bh);
    lines.forEach(([t, c], k) => { ctx.fillStyle = c; ctx.font = (k === 1 ? "bold 14px" : "12px") + " Menlo, monospace"; ctx.fillText(t, bx + 10, by + 20 + k * 17); });
    if (sel.dragging) hover = null;
  }
  // crosshair
  if (hover != null) {
    const i = Math.max(0, Math.min(bars.length - 1, Math.floor((hover - 6) / plotW * bars.length))), b = bars[i];
    ctx.strokeStyle = "#ffa02880"; ctx.setLineDash([3, 3]); ctx.beginPath(); ctx.moveTo(X(i), padT); ctx.lineTo(X(i), h - padB); ctx.stroke(); ctx.setLineDash([]);
    tip.innerHTML = `<b style="color:#ffa028">${b.t}</b> O ${fmt(b.o)} H ${fmt(b.h)} L ${fmt(b.l)} C ${fmt(b.c)}<br>${q.intraday ? "" : `<span style="color:#4fa3ff">SMA50 ${fmt(b.s50)}</span> · <span style="color:#ff5fd2">SMA200 ${fmt(b.s200)}</span> · `}VOL ${big(b.v)}`;
    tip.classList.remove("hidden"); tip.style.left = Math.max(4, Math.min(X(i) + 12, w - tip.offsetWidth - 6)) + "px"; tip.style.top = (state.sel && state.sel.a !== state.sel.b ? h - 100 : 10) + "px";
  } else tip.classList.add("hidden");
}
function intradaySpan(b0, b1, seg, n) {
  const days = new Set(seg.map(b => b.t.slice(0, 10))).size;
  if (days > 1) return `${days} sessions · ${n} bars`;
  const mins = Math.round((new Date(b1.t.replace(" ", "T")) - new Date(b0.t.replace(" ", "T"))) / 6e4);
  return `${Math.floor(mins / 60)}h ${mins % 60}m · ${n} bars`;
}
function renderQuote(q) {
  const s = q.stats, i = q.info;
  const td = q.today || { last: s.last, chg: s.chg, pct: s.chg_pct };
  const ps = q.bars.length ? (q.bars.at(-1).c - q.bars[0].o) : null, pp = q.bars.length ? ps / q.bars[0].o * 100 : null;
  const plabel = { "5d": "5D", "1m": "1M", "3m": "3M", "6m": "6M", "1y": "1Y", "2y": "2Y", "5y": "5Y", "10y": "10Y" }[q.period];
  $("#chart-title").innerHTML = `${disp(q.sym)} <span class="tag">${esc(i.name)}</span> &nbsp;<span class="px">${fmt(td.last)}</span>
    <span class="today ${sign(td.chg)}">TODAY ${td.chg > 0 ? "+" : ""}${fmt(td.chg)} (${td.pct > 0 ? "+" : ""}${fmt(td.pct)}%)</span>
    ${plabel ? `<span class="tag">${plabel}: ${pct(pp)}</span>` : ""}`;
  $("#legend").innerHTML = `<span class="hint">DRAG ON CHART TO MEASURE</span><span><b style="color:#ffa028">■</b> PRICE</span>${q.intraday
    ? `<span>${q.period === "1d" ? "5-MIN" : "30-MIN"} BARS</span>${q.period === "1d" && q.prev_close != null ? `<span><b style="color:#9aa3ad">┄</b> PREV CLOSE: ${fmt(q.prev_close)}</span>` : ""}`
    : `<span><b style="color:#4fa3ff">■</b> SMA 50: ${fmt(s.sma50)}</span><span><b style="color:#ff5fd2">■</b> SMA 200: ${fmt(s.sma200)}</span>`}<span>TREND: <b class="${/DOWN|WEAK/.test(q.trend) ? "down" : /UP/.test(q.trend) ? "up" : "flat"}">${q.trend}</b></span>
    ${q.cross ? `<span>LAST CROSS: <b class="${q.cross.type.startsWith("GOLDEN") ? "up" : "down"}">${q.cross.type}</b> ${q.cross.date}</span>` : ""}`;
  $("#stats-title").textContent = `KEY STATS · ${disp(q.sym)}`;
  const kv = (k, v) => `<span class="k">${k}</span><span class="v">${v}</span>`;
  $("#stats").innerHTML = `<div class="kv">
    ${kv("1W", pct(s.ret_1w))}${kv("1M", pct(s.ret_1m))}${kv("3M", pct(s.ret_3m))}${kv("6M", pct(s.ret_6m))}
    ${kv("YTD", pct(s.ret_ytd))}${kv("1Y", pct(s.ret_1y))}${kv("3Y", pct(s.ret_3y, 0))}${kv("Sharpe 1Y", fmt(s.sharpe_1y))}
    ${kv("Vol 1Y", fmt(s.vol_1y, 1) + "%")}${kv("Vol 1M", fmt(s.vol_1m, 1) + "%")}
    ${kv("Max DD", pct(s.max_dd, 1))}${kv("DD 1Y", pct(s.max_dd_1y, 1))}
    ${kv("Off high", pct(s.cur_dd, 1))}${kv("vs 200D", pct(s.vs_sma200, 1))}
    ${kv("52W High", fmt(s.hi_52w))}${kv("52W Low", fmt(s.lo_52w))}
    ${i.mcap ? kv("Mkt Cap", big(i.mcap)) : ""}${i.pe ? kv("P/E", fmt(i.pe, 1)) : ""}${i.fpe ? kv("Fwd P/E", fmt(i.fpe, 1)) : ""}${i.beta ? kv("Beta", fmt(i.beta)) : ""}
    ${kv("Avg Vol 3M", big(s.avg_vol_3m))}${i.sector ? kv("Sector", `<span class="sub">${esc(i.sector)}</span>`) : ""}
  </div>`;
  drawChart();
}
async function loadQuote() {
  try { const q = await api(`/api/quote/${encodeURIComponent(state.sym)}?period=${state.period}`); state.quote = q; if (q.sym !== state.sym || !state.recent.includes(q.sym)) addRecent(q.sym); state.sym = q.sym; state.sel = null; setFeed(q.demo); renderQuote(q); }
  catch (e) { say(`Could not load ${state.sym}: ${e.message}`); }
}

// ---------- news
async function loadNews() {
  $("#news-title").textContent = `NEWS · ${disp(state.sym)}`; $("#news").innerHTML = `<div class="loading">Loading headlines…</div>`;
  try {
    const n = await api(`/api/news/${encodeURIComponent(state.sym)}`);
    $("#news").innerHTML = n.items.length ? n.items.map(it => {
      const t = it.time ? new Date(it.time) : null;
      const when = t && !isNaN(t) ? t.toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "";
      return `<div class="news-item"><a href="${esc(it.url || "#")}" target="_blank" rel="noopener">${esc(it.title)}</a><div class="meta"><b>${esc(it.source || "")}</b> ${when}</div></div>`;
    }).join("") : `<div class="loading">No headlines available right now. (News needs the live feed.)</div>`;
  } catch (e) { $("#news").innerHTML = `<div class="down">${esc(e.message)}</div>`; }
}

// ---------- backtest
function drawEquity() {
  const b = state.bt; if (!b) return;
  const { ctx, w, h } = setupCanvas($("#equity")), cv = b.curve; ctx.clearRect(0, 0, w, h);
  const vals = cv.flatMap(p => [p.s, p.b]); let lo = Math.min(...vals), hi = Math.max(...vals); const pd = (hi - lo) * .06; lo -= pd; hi += pd;
  const X = i => 4 + i / (cv.length - 1) * (w - 50), Y = v => 6 + (hi - v) / (hi - lo) * (h - 24);
  ctx.font = "10px Menlo, monospace"; ctx.fillStyle = "#7d8692"; ctx.strokeStyle = "#151a20";
  niceTicks(lo, hi, 4).forEach(t => { const y = Y(t); ctx.beginPath(); ctx.moveTo(4, y); ctx.lineTo(w - 46, y); ctx.stroke(); ctx.fillText(t.toFixed(t < 10 ? 1 : 0) + "x", w - 42, y + 3); });
  ctx.fillText(cv[0].t, 4, h - 4); ctx.fillText(cv.at(-1).t, w - 120, h - 4);
  const ln = (k, col) => { ctx.beginPath(); cv.forEach((p, i) => i ? ctx.lineTo(X(i), Y(p[k])) : ctx.moveTo(X(i), Y(p[k]))); ctx.strokeStyle = col; ctx.lineWidth = 1.5; ctx.stroke(); };
  ln("b", "#7d8692"); ln("s", "#ffa028");
  ctx.fillStyle = "#ffa028"; ctx.fillText("■ STRATEGY", 8, 16); ctx.fillStyle = "#7d8692"; ctx.fillText("■ BUY & HOLD", 90, 16);
}
async function runBacktest() {
  const f = +$("#bt-fast").value || 50, s = +$("#bt-slow").value || 200, y = +$("#bt-years").value || 5;
  try {
    const b = await api(`/api/backtest/${encodeURIComponent(state.sym)}?fast=${f}&slow=${s}&years=${y}`); state.bt = b;
    $("#bt-title").textContent = `BACKTEST · ${disp(b.sym)} · SMA ${b.fast}/${b.slow} CROSSOVER`;
    const S = b.strategy, B = b.buyhold, row = (k, a, c) => `<tr><td>${k}</td><td class="n">${a}</td><td class="n">${c}</td></tr>`;
    const better = (S.total ?? 0) > (B.total ?? 0);
    $("#bt-stats").innerHTML = `<table class="tbl"><tr><th></th><th>STRATEGY</th><th>BUY&amp;HOLD</th></tr>
      ${row("Total return", pct(S.total, 1), pct(B.total, 1))}${row("CAGR", pct(S.cagr, 1), pct(B.cagr, 1))}
      ${row("Sharpe", fmt(S.sharpe), fmt(B.sharpe))}${row("Max drawdown", pct(S.max_dd, 1), pct(B.max_dd, 1))}
      ${row("Volatility", fmt(S.vol, 1) + "%", fmt(B.vol, 1) + "%")}
      ${row("Trades / win rate", `${b.n_trades} / ${fmt(b.win_rate, 0)}%`, "—")}${row("Time in market", fmt(b.exposure, 0) + "%", "100%")}</table>
      <div class="sub" style="margin-top:4px">${b.start} → ${b.end} · Signal now: <b class="${b.in_market ? "up" : "down"}">${b.in_market ? "IN (fast above slow)" : "OUT (in cash)"}</b>
      · ${better ? '<span class="up">beat</span>' : '<span class="down">lagged</span>'} buy &amp; hold</div>`;
    $("#bt-trades").innerHTML = `<table class="tbl"><tr><th>ENTRY</th><th>EXIT</th><th>RETURN</th></tr>${b.trades.map(t => `<tr><td>${t.in}</td><td class="n">${t.out}</td><td class="n">${pct(t.ret, 1)}</td></tr>`).join("") || `<tr><td colspan=3 class="sub">No trades in window</td></tr>`}</table>`;
    drawEquity();
  } catch (e) { $("#bt-stats").innerHTML = `<span class="down">${esc(e.message)}</span>`; }
}


// ---------- FED & RATES screen
const ms = t => new Date(t + "T00:00:00").getTime();
function drawSeries(canvas, series, opt = {}) {
  const { ctx, w, h } = setupCanvas(canvas); ctx.clearRect(0, 0, w, h);
  const all = series.flatMap(s => s.pts).filter(p => p[1] != null); if (all.length < 2) return;
  const xs = all.map(p => ms(p[0])), x0 = Math.min(...xs), x1 = Math.max(...xs);
  let lo = Math.min(...all.map(p => p[1])), hi = Math.max(...all.map(p => p[1]));
  if (opt.zero) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
  const pad = (hi - lo) * .08 || .1; lo -= pad; hi += pad;
  const padR = 48, padB = 18, X = t => 4 + (ms(t) - x0) / (x1 - x0) * (w - padR - 8), Y = v => 6 + (hi - v) / (hi - lo) * (h - padB - 10);
  ctx.font = "10px Menlo, monospace"; ctx.strokeStyle = "#151a20"; ctx.fillStyle = "#7d8692"; ctx.lineWidth = 1;
  niceTicks(lo, hi, 5).forEach(t => { const y = Math.round(Y(t)) + .5; ctx.beginPath(); ctx.moveTo(4, y); ctx.lineTo(w - padR, y); ctx.stroke(); ctx.fillText(t.toFixed(opt.unit === "bp" ? 0 : Math.abs(hi - lo) < 3 ? 2 : 1) + (opt.unit || "%"), w - padR + 4, y + 3); });
  for (let y = new Date(x0).getFullYear() + 1; y <= new Date(x1).getFullYear(); y++) { const t = `${y}-01-01`, x = X(t); if (x > w - padR - 20) continue; ctx.beginPath(); ctx.moveTo(x, 6); ctx.lineTo(x, h - padB); ctx.stroke(); ctx.fillText(String(y), x + 2, h - 5); }
  if (opt.zero) { ctx.strokeStyle = "#ff4d4d80"; ctx.setLineDash([3, 3]); ctx.beginPath(); ctx.moveTo(4, Y(0)); ctx.lineTo(w - padR, Y(0)); ctx.stroke(); ctx.setLineDash([]); }
  series.forEach(s => {
    const P = s.pts.filter(p => p[1] != null); if (!P.length) return;
    if (s.fillZero) { ctx.beginPath(); ctx.moveTo(X(P[0][0]), Y(0)); P.forEach(p => ctx.lineTo(X(p[0]), Y(p[1]))); ctx.lineTo(X(P.at(-1)[0]), Y(0)); ctx.closePath(); ctx.fillStyle = s.color + "30"; ctx.fill(); }
    ctx.beginPath(); ctx.strokeStyle = s.color; ctx.lineWidth = s.width || 1.4;
    P.forEach((p, i) => { const x = X(p[0]), y = Y(p[1]); if (!i) ctx.moveTo(x, y); else if (s.step) { ctx.lineTo(x, Y(P[i - 1][1])); ctx.lineTo(x, y); } else ctx.lineTo(x, y); });
    ctx.stroke();
  });
}
function drawCurve(curve) {
  const c = $("#fed-curve"), { ctx, w, h } = setupCanvas(c); ctx.clearRect(0, 0, w, h); if (!curve.length) return;
  const vals = curve.flatMap(r => [r.y, r.m1, r.y1]).filter(v => v != null);
  let lo = Math.min(...vals), hi = Math.max(...vals); const pad = (hi - lo) * .15 || .2; lo -= pad; hi += pad;
  const padL = 10, padR = 50, padB = 22, n = curve.length;
  const X = i => padL + 20 + i * (w - padL - padR - 40) / (n - 1), Y = v => 8 + (hi - v) / (hi - lo) * (h - padB - 16);
  ctx.font = "11px Menlo, monospace"; ctx.strokeStyle = "#151a20"; ctx.fillStyle = "#7d8692";
  niceTicks(lo, hi, 5).forEach(t => { const y = Math.round(Y(t)) + .5; ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(w - padR, y); ctx.stroke(); ctx.fillText(t.toFixed(2) + "%", w - padR + 4, y + 4); });
  curve.forEach((r, i) => { ctx.fillStyle = "#7d8692"; ctx.fillText(r.tenor, X(i) - 10, h - 6); });
  const ln = (k, col, wd, dots) => { ctx.beginPath(); ctx.strokeStyle = col; ctx.lineWidth = wd; let st = false;
    curve.forEach((r, i) => { if (r[k] == null) return; st ? ctx.lineTo(X(i), Y(r[k])) : (ctx.moveTo(X(i), Y(r[k])), st = true); }); ctx.stroke();
    if (dots) curve.forEach((r, i) => { if (r[k] == null) return; ctx.fillStyle = col; ctx.beginPath(); ctx.arc(X(i), Y(r[k]), 3.5, 0, 7); ctx.fill();
      ctx.fillStyle = "#fff"; ctx.fillText(r[k].toFixed(2), X(i) - 16, Y(r[k]) - 9); }); };
  ln("y1", "#7d8692", 1.2); ln("m1", "#4fa3ff", 1.2); ln("y", "#ffa028", 2.4, true);
}
const bps = v => v == null ? `<span class="flat">—</span>` : `<span class="${sign(v)}">${v > 0 ? "+" : ""}${Math.round(v)}</span>`;
function renderFed(f) {
  state.fed = f; setFeed(f.demo);
  if (f.snapshot && !f.demo) { const pill = $("#feed"); if (pill) { pill.textContent = "FRED DATA AS OF " + f.snapshot; pill.title = "The St. Louis Fed's FRED site couldn't be reached from this server, so the FED screen shows its last saved FRED data. Market prices on this screen are still live."; } }
  const p = f.policy;
  if (p) {
    $("#fed-asof").textContent = "AS OF " + p.as_of;
    const lc = p.last_change, nm = f.next_meeting;
    $("#fed-policy").innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:baseline">
        <div><span class="sub">TARGET RANGE</span><br><span class="rate-big">${fmt(p.lower)}–${fmt(p.upper)}%</span></div>
        <div style="text-align:right"><span class="sub">EFFECTIVE (EFFR)</span><br><span class="big">${fmt(p.effr)}%</span></div></div>
      <div class="kv" style="margin-top:6px">
        <span class="k">Last move</span><span class="v">${lc ? `${bps(lc.bps)}bp <span class="sub">${lc.date}</span>` : "—"}</span>
        <span class="k">1Y change</span><span class="v">${bps(p.chg_1y_bps)}bp</span>
        <span class="k">Next FOMC</span><span class="v" style="color:#ffa028">${nm ? nm.date : "—"}</span>
        <span class="k">Projections</span><span class="v">${nm ? (nm.sep ? "YES (dot plot)" : "no") : "—"}</span></div>
      <div class="verdict" style="margin-top:8px"><b>THE READ</b><ul class="fed-read">${f.read.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>`;
    drawSeries($("#fed-hist"), [{ pts: f.hist_10y || [], color: "#3a424c", width: 1 }, { pts: p.hist_2y, color: "#4fa3ff" },
      { pts: p.hist_lower, color: "#a8691c", step: true, width: 1 }, { pts: p.hist_upper, color: "#ffa028", step: true, width: 2 }]);
  }
  $("#fed-implied").innerHTML = f.implied.length ? `<table class="tbl"><tr><th>HORIZON</th><th>T-BILL</th><th>IMPLIED RATE</th><th>MOVE</th><th>≈ 25BP MOVES</th></tr>
    ${f.implied.map(r => `<tr><td>${r.horizon}</td><td class="n">${fmt(r.bill)}%</td><td class="n">${fmt(r.end_rate)}%</td><td class="n">${bps(r.move_bps)}bp</td>
      <td class="n">${r.cuts > 0.25 ? `<span class="up">${fmt(r.cuts, 1)} cut${r.cuts >= 1.5 ? "s" : ""}</span>` : r.cuts < -0.25 ? `<span class="down">${fmt(-r.cuts, 1)} hike${r.cuts <= -1.5 ? "s" : ""}</span>` : `<span class="flat">no change</span>`}</td></tr>`).join("")}</table>
    <div class="note2">Rough estimate: Treasury bill yields roughly equal the average Fed rate investors expect over the bill's life. For exact meeting-by-meeting odds, see CME FedWatch.</div>` : `<div class="loading">No data</div>`;
  const sp = f.spreads || {};
  $("#curve-spreads").innerHTML = `2s10s ${bps(sp["2s10s"]?.bps)}bp · 3m10y ${bps(sp["3m10y"]?.bps)}bp`;
  drawCurve(f.curve);
  $("#fed-yields").innerHTML = `<tr><th>TENOR</th>${f.curve.map(r => `<th>${r.tenor}</th>`).join("")}</tr>
    <tr><td class="sub">YIELD</td>${f.curve.map(r => `<td class="n" style="color:#fff">${fmt(r.y)}</td>`).join("")}</tr>
    <tr><td class="sub">1D bp</td>${f.curve.map(r => `<td class="n">${bps(r.d1_bps)}</td>`).join("")}</tr>
    <tr><td class="sub">1M bp</td>${f.curve.map(r => `<td class="n">${bps(r.m1_bps)}</td>`).join("")}</tr>
    <tr><td class="sub">1Y bp</td>${f.curve.map(r => `<td class="n">${bps(r.y1_bps)}</td>`).join("")}</tr>`;
  if (sp["2s10s"]) drawSeries($("#fed-spread"), [{ pts: sp["2s10s"].hist.map(([t, v]) => [t, v * 100]), color: "#ffa028", fillZero: true }], { zero: true, unit: "bp" });
  $("#fed-macro").innerHTML = `<tr><th>INDICATOR</th><th>LATEST</th><th>PRIOR</th><th>1Y AGO</th><th>3Y</th></tr>` + f.macro.map(m => {
    const u = m.unit === "k" ? "k" : "%", d = m.ago3 == null ? 0 : m.val - m.ago3;
    const arrow = Math.abs(d) < 0.05 ? "→" : d > 0 ? "↑" : "↓";
    const vs = m.target ? `<span class="sub"> tgt ${m.target}%</span>` : "";
    return `<tr><td>${esc(m.name)}<div class="sub">${m.date}${vs}</div></td><td class="n" style="color:#fff">${fmt(m.val, m.unit === "k" ? 0 : 1)}${u} <span class="sub">${arrow}</span></td>
      <td class="n">${fmt(m.prev, m.unit === "k" ? 0 : 1)}${u}</td><td class="n">${fmt(m.ago12, m.unit === "k" ? 0 : 1)}${u}</td><td class="n"></td></tr>`;
  }).join("");
  [...$("#fed-macro").querySelectorAll("tr")].slice(1).forEach((tr, i) => { const sk = f.macro[i].spark; tr.lastElementChild.appendChild(sparkline(sk, (sk.at(-1) ?? 0) >= (sk[0] ?? 0))); });
  const yrs = f.sep.years;
  $("#fed-sep").innerHTML = `<tr><th>MEDIAN</th>${yrs.map(y => `<th>${y}</th>`).join("")}<th>LONG RUN</th></tr>` +
    f.sep.rows.map(r => `<tr><td>${esc(r.name)}</td>${yrs.map(y => `<td class="n">${r.vals[y] != null ? fmt(r.vals[y], 1) + "%" : "—"}</td>`).join("")}<td class="n">${r.lr != null ? fmt(r.lr, 1) + "%" : "—"}</td></tr>`).join("");
  $("#fed-meetings").innerHTML = "2027 FOMC: " + f.fomc.filter(m => m.date >= "2027").map(m => `${m.date.slice(5)}${m.sep ? "*" : ""}`).join(" · ") + "  (* = new projections)";
  const sens = f.sensitivity || { rows: [] };
  $("#sens-note").textContent = sens.tnx_1m_bps != null ? `10Y ${sens.tnx_1m_bps > 0 ? "+" : ""}${sens.tnx_1m_bps}bp IN 1M` : "";
  $("#fed-impact").innerHTML = `<div><table class="tbl"><tr><th>RATE-DRIVEN</th><th>LATEST</th><th>1M</th><th>1Y</th></tr>
      ${f.impact.map(r => `<tr><td>${esc(r.name)}</td><td class="n" style="color:#fff">${fmt(r.val)}${r.unit}</td>
        <td class="n">${r.pct ? pct(r.m1_pct, 1) : chg(r.m1) + "<span class='sub'>pt</span>"}</td><td class="n">${r.pct ? pct(r.y1_pct, 1) : chg(r.y1) + "<span class='sub'>pt</span>"}</td></tr>`).join("")}</table>
      <div class="note2">Mortgage rates track the 10Y yield. A stronger dollar usually follows higher US rates. Wider credit spreads mean tighter money for riskier borrowers.</div></div>
    <div><table class="tbl"><tr><th>RATE-SENSITIVE ASSETS</th><th>1M</th><th>IF 10Y +0.25pt</th></tr>
      ${sens.rows.map(r => `<tr class="click" data-sym="${r.sym}"><td><span class="sym">${r.sym}</span> <span class="sub">${esc(r.name)}</span></td><td class="n">${pct(r.ret_1m, 1)}</td><td class="n">${pct(r.per_25bp, 1)}</td></tr>`).join("")}</table>
      <div class="note2">"If 10Y +0.25pt" = typical weekly move of each asset when the 10-year yield rose a quarter point (past 2 years). Click to chart.</div></div>`;
  document.querySelectorAll("#fed-impact tr.click").forEach(tr => tr.onclick = () => { showView("eq"); load(tr.dataset.sym); });
}
async function loadFed() {
  try { renderFed(await api("/api/fed")); } catch (e) { $("#fed-policy").innerHTML = `<span class="down">Fed data error: ${esc(e.message)}</span>`; }
  try {
    const n = await api("/api/fed/news");
    $("#fed-news").innerHTML = n.items.length ? n.items.map(it => {
      const t = it.time ? new Date(it.time) : null, when = t && !isNaN(t) ? t.toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "";
      return `<div class="news-item${it.official ? " official" : ""}"><a href="${esc(it.url || "#")}" target="_blank" rel="noopener">${esc(it.title)}</a><div class="meta"><b>${esc(it.source || "")}</b> ${when}</div></div>`;
    }).join("") : `<div class="loading">No headlines available right now.</div>`;
  } catch (e) { $("#fed-news").innerHTML = `<div class="down">${esc(e.message)}</div>`; }
}
function showView(v, quiet) {
  state.view = v;
  [["eq", "#eq-view"], ["fed", "#fed-view"], ["most", "#most-view"], ["ern", "#ern-view"], ["fx", "#fx-view"], ["top", "#top-view"], ["radar", "#radar-view"], ["stress", "#stress-view"]].forEach(([k, id]) => $(id).classList.toggle("hidden", v !== k));
  if (v === "fed") { if (!state.fed) loadFed(); else requestAnimationFrame(() => renderFed(state.fed)); }
  else if (v === "fx") { if (!state.fxData) loadFx(); else requestAnimationFrame(() => { drawFxChart(); }); }
  else if (v === "top") loadTop();
  else if (v === "radar") loadRadar(state.client.radar && Date.now() - state.client.radarAt > 5 * 60 * 1000);
  else if (v === "stress") loadStress();
  else if (v === "most") { if (!state.mostLoaded) { state.mostLoaded = true; loadMovers(); } }
  else if (v === "ern") { if (!state.ernCalLoaded) { state.ernCalLoaded = true; loadErnCalendar(); } if (!quiet) loadErn(); else if (state.ern.data) requestAnimationFrame(() => drawErnChart(state.ern.data.hist)); }
  else requestAnimationFrame(() => { drawChart(); drawEquity(); });
}

// ---------- MOST: biggest movers
state.most = { scope: "spx", window: "d1" };
const bigN = v => v == null ? "—" : v >= 1e12 ? fmt(v / 1e12, 1) + "T" : v >= 1e9 ? fmt(v / 1e9, 1) + "B" : v >= 1e6 ? fmt(v / 1e6, 1) + "M" : v >= 1e3 ? fmt(v / 1e3, 0) + "K" : fmt(v, 0);
function moverRows(el, rows, key) {
  el.innerHTML = `<tr><th>#</th><th style="text-align:left">TICKER</th><th>LAST</th><th>${{ d1: "1D", d5: "5D", m1: "1M" }[key]} %</th><th>$ VOL</th><th>RVOL</th></tr>` +
    (rows.length ? rows.map((x, i) => `<tr class="click" data-sym="${esc(x.sym)}"><td class="sub">${i + 1}</td>
      <td><span class="sym">${esc(x.sym)}</span><div class="sub">${esc((x.name || "").slice(0, 26))}</div></td>
      <td class="n">${fmt(x.last)}</td><td class="n"><b>${pct(x[key])}</b></td><td class="n">${bigN(x.dollar_vol)}</td>
      <td class="n">${x.relvol != null ? fmt(x.relvol, 1) + "x" : "—"}<span class="rv" style="width:${Math.min(40, (x.relvol || 0) * 10)}px"></span></td></tr>`).join("")
      : `<tr><td colspan=6 class="sub">Nothing passes the filter.</td></tr>`);
  el.querySelectorAll("tr.click").forEach(tr => tr.onclick = () => { showView("eq"); load(tr.dataset.sym); });
}
async function loadMovers() {
  const m = state.most, min = +$("#most-min").value || 0, px = +$("#most-price").value || 0;
  $("#most-breadth").textContent = "Loading movers… (the first S&P 500 scan takes ~20 seconds)";
  try {
    const d = await api(`/api/movers?scope=${m.scope}&window=${m.window}&min_pct=${min}&min_price=${px}`);
    setFeed(d.demo);
    if (d.window !== m.window) { m.window = d.window; document.querySelectorAll("#most-window a").forEach(a => a.classList.toggle("on", a.dataset.v === d.window)); }
    moverRows($("#most-g"), d.gainers, d.window); moverRows($("#most-l"), d.losers, d.window); moverRows($("#most-a"), d.active, d.window);
    $("#most-g-n").textContent = `${d.gainers.length} SHOWN`; $("#most-l-n").textContent = `${d.losers.length} SHOWN`;
    const b = d.breadth;
    $("#most-breadth").innerHTML = b ? `ADVANCERS <span class="up">${b.up}</span> · DECLINERS <span class="down">${b.down}</span> of ${b.total} · ≥+5%: <span class="up">${b.big_up}</span> · ≤-5%: <span class="down">${b.big_down}</span>${d.as_of ? " · " + d.as_of : ""}` : "ALL US STOCKS · 1-DAY";
    const secMax = Math.max(0.01, ...d.sectors.map(x => Math.abs(x.avg || 0)));
    $("#most-sec").innerHTML = d.sectors.length ? d.sectors.map(x => { const v = x.avg || 0, w = Math.abs(v) / secMax * 50;
      return `<div class="secrow" style="grid-template-columns:150px 1fr 90px;cursor:default"><span class="sub" style="color:#d9dde3">${esc(x.sector)}</span>
        <div class="bar"><span class="mid"></span><i style="${v >= 0 ? `left:50%;width:${w}%;background:#2ee07a` : `right:50%;width:${w}%;background:#ff4d4d`}"></i></div>
        <span style="text-align:right">${pct(v)} <span class="sub">${x.up}/${x.n}</span></span></div>`; }).join("") : `<div class="sub">Sector view needs S&amp;P 500 scope.</div>`;
    const u = $("#most-u");
    u.innerHTML = (d.unusual || []).length ? `<tr><th style="text-align:left">TICKER</th><th>RVOL</th><th>%CHG</th></tr>` + d.unusual.map(x => `<tr class="click" data-sym="${esc(x.sym)}"><td><span class="sym">${esc(x.sym)}</span> <span class="sub">${esc((x.name || "").slice(0, 22))}</span></td><td class="n">${fmt(x.relvol, 1)}x</td><td class="n">${pct(x[d.window])}</td></tr>`).join("") : `<tr><td class="sub">Needs S&amp;P 500 scope.</td></tr>`;
    u.querySelectorAll("tr.click").forEach(tr => tr.onclick = () => { showView("eq"); load(tr.dataset.sym); });
    $("#most-note").textContent = d.note + " RVOL = today's volume ÷ 20-day average. $ VOL = shares traded × price. Click any row to open its chart.";
  } catch (e) { $("#most-breadth").innerHTML = `<span class="down">Movers error: ${esc(e.message)}</span>`; }
}

// ---------- ERN: earnings
state.ern = { sym: null, days: 14 };
const timingTag = t => { if (!t) return ""; const u = String(t).toUpperCase(); const bmo = /BMO|BEFORE/.test(u), amc = /AMC|AFTER/.test(u);
  return `<span class="timing ${bmo ? "bmo" : amc ? "amc" : ""}">${bmo ? "BMO" : amc ? "AMC" : esc(u.slice(0, 4))}</span>`; };
const dayName = d => new Date(d + "T12:00:00").toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
async function loadErnCalendar() {
  try {
    const c = await api(`/api/earnings-calendar?days=${state.ern.days}&syms=${encodeURIComponent(state.recent.join(","))}`);
    const wl = $("#ern-wl");
    wl.innerHTML = `<tr><th style="text-align:left">TICKER</th><th>DATE</th><th>IN</th><th>EPS EST</th><th>BEAT %</th><th>AVG MOVE</th></tr>` +
      c.watchlist.map(w => `<tr class="click" data-sym="${esc(w.sym)}"><td><span class="sym">${esc(w.sym)}</span> ${timingTag(w.timing)}</td>
        <td class="n">${w.date ? dayName(w.date) : "—"}</td><td class="n">${w.days_to != null ? w.days_to + "d" : "—"}</td><td class="n">${w.eps != null ? "$" + fmt(w.eps) : "—"}</td>
        <td class="n">${w.beat_rate != null ? fmt(w.beat_rate, 0) + "%" : "—"}</td><td class="n">${w.avg_abs_move != null ? "±" + fmt(w.avg_abs_move, 1) + "%" : "—"}</td></tr>`).join("") +
      (c.watchlist.length ? "" : `<tr><td colspan=6 class="sub">Look up stocks (or type ERN AAPL) and their next reports show here.</td></tr>`);
    let html = "", last = "";
    c.market.forEach(m => { if (m.date !== last) { html += `<div class="daygrp">${dayName(m.date)}</div>`; last = m.date; }
      html += `<div class="news-item click" data-sym="${esc(m.sym)}" style="display:grid;grid-template-columns:70px 1fr 48px 64px 60px;gap:6px;cursor:pointer;padding:3px 0">
        <span class="sym">${esc(m.sym)}</span><span>${esc((m.name || "").slice(0, 28))}</span>${timingTag(m.timing) || "<span></span>"}
        <span class="n" style="text-align:right">${m.eps != null ? "$" + fmt(m.eps) : "—"}</span><span class="sub" style="text-align:right">${bigN(m.mcap)}</span></div>`; });
    $("#ern-cal").innerHTML = html || `<div class="sub">No reports in this window.</div>`;
    document.querySelectorAll("#ern-view [data-sym]").forEach(el => el.onclick = () => loadErn(el.dataset.sym));
  } catch (e) { $("#ern-cal").innerHTML = `<span class="down">${esc(e.message)}</span>`; }
}
function drawErnChart(h) {
  const { ctx, w, h: H } = setupCanvas($("#ern-chart")); ctx.clearRect(0, 0, w, H);
  const pts = h.filter(x => x.act != null || x.est != null); if (!pts.length) return;
  const vals = pts.flatMap(x => [x.act, x.est]).filter(v => v != null);
  let lo = Math.min(0, ...vals), hi = Math.max(...vals); hi += (hi - lo) * .2 || 1;
  const padB = 30, padT = 18, padR = 44, slot = (w - padR - 10) / pts.length, Y = v => padT + (hi - v) / (hi - lo) * (H - padB - padT);
  ctx.font = "10px Menlo, monospace"; ctx.strokeStyle = "#151a20"; ctx.fillStyle = "#7d8692";
  niceTicks(lo, hi, 4).forEach(t => { const y = Y(t); ctx.beginPath(); ctx.moveTo(6, y); ctx.lineTo(w - padR, y); ctx.stroke(); ctx.fillText("$" + t.toFixed(2), w - padR + 4, y + 3); });
  pts.forEach((x, i) => {
    const cx = 10 + slot * i + slot / 2, bw = Math.min(26, slot * .32), beat = (x.act ?? 0) >= (x.est ?? 0);
    if (x.est != null) { ctx.fillStyle = "#5c6672"; ctx.fillRect(cx - bw - 1, Y(Math.max(x.est, 0)), bw, Math.abs(Y(x.est) - Y(0))); }
    if (x.act != null) { ctx.fillStyle = beat ? "#2ee07a" : "#ff4d4d"; ctx.fillRect(cx + 1, Y(Math.max(x.act, 0)), bw, Math.abs(Y(x.act) - Y(0))); }
    ctx.fillStyle = "#7d8692"; ctx.fillText(x.date.slice(2, 7), cx - 16, H - 16);
    if (x.surprise != null) { ctx.fillStyle = x.surprise >= 0 ? "#2ee07a" : "#ff4d4d"; ctx.fillText((x.surprise > 0 ? "+" : "") + x.surprise.toFixed(1) + "%", cx - 18, H - 4); }
  });
}
async function loadErn(sym) {
  const stockish = x => x && !x.startsWith("^") && !x.endsWith("=X") && !x.endsWith(".NYB");
  sym = sym || state.ern.sym || (stockish(state.sym) ? state.sym : state.recent.find(stockish));
  if (!sym) { showView("ern", true); $("#ern-next").innerHTML = `<div class="sub">Type <b style="color:#ffa028">ERN</b> followed by a ticker, e.g. <b style="color:#ffa028">ERN AAPL</b>, or click a company in the calendar.</div>`; return; }
  state.ern.sym = sym; showView("ern", true);
  $("#ern-title").textContent = `ERN · ${sym} EARNINGS`;
  $("#ern-next").innerHTML = `<div class="loading">Loading ${esc(sym)} earnings…</div>`;
  try {
    const e = await api(`/api/earnings/${encodeURIComponent(sym)}`); state.ern.data = e; setFeed(e.demo);
    const n = e.next;
    $("#ern-co").textContent = `${disp(e.sym)} · ${e.name} · NEXT REPORT`;
    $("#ern-cd").textContent = e.days_to != null ? (e.days_to >= 0 ? `IN ${e.days_to} DAYS` : "DATE PASSED, AWAITING UPDATE") : "";
    const range = (lo, avg, hiv, f) => (lo == null || hiv == null || hiv <= lo) ? "" : `<div class="rangebar"><i style="left:0;background:#7d8692"></i><i style="left:calc(${(avg - lo) / (hiv - lo) * 100}% - 1px);background:#ffa028"></i><i style="right:0;background:#7d8692"></i>
        <span style="left:0;transform:none">${f(lo)}</span><span style="left:${(avg - lo) / (hiv - lo) * 100}%;color:#ffa028">${f(avg)}</span><span style="right:0;left:auto;transform:none">${f(hiv)}</span></div>`;
    $("#ern-next").innerHTML = n ? `<div style="display:flex;justify-content:space-between;align-items:baseline">
        <div><span class="sub">REPORT DATE</span><br><span class="countdown">${dayName(n.date)}</span> ${timingTag(n.timing)}${n.date_end ? `<span class="sub"> (window to ${n.date_end})</span>` : ""}</div>
        <div style="text-align:right"><span class="sub">CONSENSUS EPS</span><br><span class="scorebig">$${fmt(n.eps_avg)}</span><br><span class="sub">CONSENSUS REVENUE</span><br><span class="scorebig">$${bigN(n.rev_avg)}</span></div></div>
      <div class="sub" style="margin-top:6px">EPS ESTIMATE RANGE (low · consensus · high)</div>${range(n.eps_low, n.eps_avg, n.eps_high, v => "$" + fmt(v))}
      <div class="sub">REVENUE ESTIMATE RANGE</div>${range(n.rev_low, n.rev_avg, n.rev_high, v => "$" + bigN(v))}`
      : `<div class="sub">No upcoming report date published yet.</div>`;
    drawErnChart(e.hist);
    $("#ern-hist").innerHTML = `<tr><th style="text-align:left">REPORTED</th><th>EST EPS</th><th>ACTUAL</th><th>SURPRISE</th><th>RESULT</th><th>STOCK MOVE</th></tr>` +
      [...e.hist].reverse().map(x => `<tr><td>${x.date}</td><td class="n">${x.est != null ? "$" + fmt(x.est) : "—"}</td><td class="n" style="color:#fff">${x.act != null ? "$" + fmt(x.act) : "—"}</td>
        <td class="n">${pct(x.surprise, 1)}</td><td class="n">${x.surprise == null ? "—" : x.surprise > 0 ? '<span class="up">BEAT</span>' : x.surprise < 0 ? '<span class="down">MISS</span>' : "IN LINE"}</td><td class="n">${pct(x.move, 1)}</td></tr>`).join("");
    const sm = e.summary;
    $("#ern-score").innerHTML = `<div class="kv">
      <span class="k">Beat rate</span><span class="v"><span class="scorebig ${sm.beat_rate >= 50 ? "up" : "down"}">${sm.beat_rate != null ? fmt(sm.beat_rate, 0) + "%" : "—"}</span> <span class="sub">of ${sm.n}</span></span>
      <span class="k">Avg surprise</span><span class="v">${pct(sm.avg_surprise, 1)}</span>
      <span class="k">Avg stock move</span><span class="v" style="color:#ffa028">±${fmt(sm.avg_abs_move, 1)}%</span>
      <span class="k">Days to report</span><span class="v">${e.days_to ?? "—"}</span></div>
      <div class="note2">Avg stock move = average size of the price jump across the report (close before to close after). It's a rough guide to how much this stock usually moves on earnings.</div>`;
    $("#ern-est").innerHTML = `<tr><th style="text-align:left">PERIOD</th><th>EPS</th><th>LOW–HIGH</th><th>#</th><th>YoY</th><th>REVENUE</th><th>YoY</th></tr>` +
      e.estimates.map(x => `<tr><td>${x.label}</td><td class="n" style="color:#fff">$${fmt(x.eps)}</td><td class="n sub">${fmt(x.eps_low)}–${fmt(x.eps_high)}</td><td class="n">${x.n ?? "—"}</td>
        <td class="n">${pct(x.growth, 0)}</td><td class="n">$${bigN(x.rev)}</td><td class="n">${pct(x.rev_growth, 0)}</td></tr>`).join("");
    const t = e.trend, rv = e.revisions;
    $("#ern-trend").innerHTML = t ? `<table class="tbl"><tr><th style="text-align:left">EPS EST</th><th>90D AGO</th><th>60D</th><th>30D</th><th>7D</th><th>NOW</th></tr>
      <tr><td class="sub">Current qtr</td><td class="n">${fmt(t["90daysAgo"])}</td><td class="n">${fmt(t["60daysAgo"])}</td><td class="n">${fmt(t["30daysAgo"])}</td><td class="n">${fmt(t["7daysAgo"])}</td><td class="n" style="color:#fff">${fmt(t.current)}</td></tr></table>
      <div style="margin-top:6px">Change over 90 days: ${t["90daysAgo"] ? pct((t.current / t["90daysAgo"] - 1) * 100, 1) : "—"}
      ${rv ? ` · Revisions last 30d: <span class="up">↑${rv.up30 ?? 0}</span> <span class="down">↓${rv.down30 ?? 0}</span> · last 7d: <span class="up">↑${rv.up7 ?? 0}</span> <span class="down">↓${rv.down7 ?? 0}</span>` : ""}</div>` : `<div class="sub">No estimate trend available.</div>`;
    const p = e.targets;
    $("#ern-pt").innerHTML = p && p.mean ? `<div class="kv"><span class="k">Current</span><span class="v">$${fmt(p.current)}</span><span class="k">Mean target</span><span class="v" style="color:#ffa028">$${fmt(p.mean)}</span>
      <span class="k">Low</span><span class="v">$${fmt(p.low)}</span><span class="k">High</span><span class="v">$${fmt(p.high)}</span>
      <span class="k">Upside to mean</span><span class="v">${pct(p.current ? (p.mean / p.current - 1) * 100 : null, 1)}</span><span class="k">Median</span><span class="v">$${fmt(p.median)}</span></div>
      ${range(p.low, p.current, p.high, v => "$" + fmt(v, 0))}<div class="note2">Where Wall Street analysts think the stock will trade in 12 months. The amber tick is today's price within their range.</div>` : `<div class="sub">No analyst targets available${e.demo ? " in demo mode" : ""}.</div>`;
  } catch (err) { $("#ern-next").innerHTML = `<span class="down">${esc(err.message)}</span>`; }
}

// ---------- FX: currencies & the dollar
state.fxWin = "d1"; state.fxPeriod = "1y"; state.fxSel = "DX-Y.NYB";
const FXCODES = ["USD", "EUR", "JPY", "GBP", "CHF", "CAD", "AUD", "NZD", "SEK", "NOK", "CNY", "HKD", "SGD", "KRW", "INR", "MXN", "BRL", "ZAR", "TRY"];
function fxSym(t) {
  t = String(t || "").toUpperCase().replace("/", "");
  if (["DXY", "USDX", "DOLLAR"].includes(t)) return "DX-Y.NYB";
  if (t.length === 6 && FXCODES.includes(t.slice(0, 3)) && FXCODES.includes(t.slice(3))) return t + "=X";
  return null;
}
const fxDp = v => v == null ? 2 : v >= 100 ? 2 : v >= 10 ? 3 : 4;
async function loadFx() {
  try { state.fxData = await api("/api/fx"); setFeed(state.fxData.demo); renderFx(); fxSelect(state.fxSel); }
  catch (e) { $("#fx-dxy").innerHTML = `<span class="down">FX error: ${esc(e.message)}</span>`; }
}
function renderFx() {
  const f = state.fxData; if (!f) return; const W = state.fxWin, WL = { d1: "1D", w1: "1W", m1: "1M", ytd: "YTD", y1: "1Y" }[W];
  const d = f.dxy;
  $("#fx-dxy").innerHTML = d ? `<div style="display:flex;justify-content:space-between;align-items:baseline;cursor:pointer" id="dxy-click">
      <div><span class="rate-big">${fmt(d.last, 2)}</span> ${chg(d.chg)} ${pct(d.d1)}</div><div class="sub">52W ${fmt(d.lo52)}–${fmt(d.hi52)}</div></div>
    <div class="kv" style="margin-top:6px"><span class="k">1W</span><span class="v">${pct(d.w1)}</span><span class="k">1M</span><span class="v">${pct(d.m1)}</span>
      <span class="k">YTD</span><span class="v">${pct(d.ytd)}</span><span class="k">1Y</span><span class="v">${pct(d.y1)}</span>
      <span class="k">vs 200D</span><span class="v">${pct(d.sma200 ? (d.last / d.sma200 - 1) * 100 : null)}</span><span class="k">Trend</span><span class="v">${d.sma200 ? (d.last > d.sma200 ? '<span class="up">STRONG $</span>' : '<span class="down">WEAK $</span>') : "—"}</span></div>
    <div class="note2">DXY = the dollar against a fixed basket: ${f.dxy_weights.map(([c, w]) => `${c} ${w}%`).join(" · ")}. Up = stronger dollar.</div>` : `<div class="sub">No DXY data.</div>`;
  const dc = $("#dxy-click"); if (dc) dc.onclick = () => fxSelect("DX-Y.NYB");
  $("#fx-rank-lab").textContent = WL + " · + = USD STRONGER";
  const rows = [...f.rows].filter(r => r.usd[W] != null).sort((a, b) => b.usd[W] - a.usd[W]);
  const mx = Math.max(0.01, ...rows.map(r => Math.abs(r.usd[W])));
  $("#fx-rank").innerHTML = rows.map(r => { const v = r.usd[W], w = Math.abs(v) / mx * 50;
    return `<div class="secrow" data-sym="${r.sym}" style="grid-template-columns:150px 1fr 64px"><span><span class="sym">${r.code}</span> <span class="sub">${esc(r.region)}</span></span>
      <div class="bar"><span class="mid"></span><i style="${v >= 0 ? `left:50%;width:${w}%;background:#2ee07a` : `right:50%;width:${w}%;background:#ff4d4d`}"></i></div><span style="text-align:right">${pct(v)}</span></div>`; }).join("");
  let html = `<tr><th style="text-align:left">PAIR</th><th>LAST</th><th>1D</th><th>1W</th><th>1M</th><th>YTD</th><th>1Y</th><th>30D</th></tr>`;
  ["G10", "EM"].forEach(g => {
    html += `<tr><td colspan=8 class="grp">${g === "G10" ? "G10 MAJORS" : "EMERGING MARKETS"}</td></tr>`;
    f.rows.filter(r => r.group === g).forEach(r => { html += `<tr class="click${r.sym === state.fxSel ? " sel" : ""}" data-sym="${r.sym}"><td><span class="sym">${r.pair}</span><div class="sub">${esc(r.name)}</div></td>
      <td class="n" style="color:#fff">${fmt(r.last, fxDp(r.last))}</td>${["d1", "w1", "m1", "ytd", "y1"].map(k => `<td class="n">${pct(r[k], k === "d1" || k === "w1" ? 2 : 1)}</td>`).join("")}<td class="n" data-spark="${r.code}"></td></tr>`; });
  });
  $("#fx-table").innerHTML = html;
  f.rows.forEach(r => { const td = $(`#fx-table td[data-spark="${r.code}"]`); if (td) td.appendChild(sparkline(r.spark, (r.spark.at(-1) ?? 0) >= (r.spark[0] ?? 0))); });
  document.querySelectorAll("#fx-view [data-sym]").forEach(el => el.onclick = () => fxSelect(el.dataset.sym));
  const M = f.matrix, U = f.usd_per, P = f.usd_per_prev;
  $("#fx-matrix").innerHTML = `<tr><th></th>${M.map(c => `<th>${c}</th>`).join("")}</tr>` + M.map(rw => `<tr><th class="rowh">${rw}</th>${M.map(cl => {
    if (rw === cl) return `<td class="diag">—</td>`;
    const v = U[rw] / U[cl], pv = P[rw] / P[cl], ch = (v / pv - 1) * 100;
    return `<td class="click" data-sym="${rw}${cl}=X">${fmt(v, fxDp(v))}<small class="${sign(ch)}">${ch > 0 ? "+" : ""}${fmt(ch, 2)}</small></td>`; }).join("")}</tr>`).join("");
  document.querySelectorAll("#fx-matrix td.click").forEach(td => td.onclick = () => fxSelect(td.dataset.sym));
  const opts = Object.keys(U).sort((a, b) => FXCODES.indexOf(a) - FXCODES.indexOf(b)).map(c => `<option value="${c}">${c} · ${esc(f.names[c] || c)}</option>`).join("");
  const fv = $("#cv-from").value || "USD", tv = $("#cv-to").value || "EUR";
  $("#cv-from").innerHTML = opts; $("#cv-to").innerHTML = opts; $("#cv-from").value = fv; $("#cv-to").value = tv; convert();
}
function convert() {
  const f = state.fxData; if (!f) return;
  const a = parseFloat(String($("#cv-amt").value).replace(/,/g, "")) || 0, fr = $("#cv-from").value, to = $("#cv-to").value;
  const rate = f.usd_per[fr] / f.usd_per[to];
  $("#cv-out").innerHTML = `${fmt(a, 2)} ${fr} = <span style="color:#ffa028">${fmt(a * rate, 2)} ${to}</span>`;
  $("#cv-note").textContent = `1 ${fr} = ${fmt(rate, fxDp(rate))} ${to} · 1 ${to} = ${fmt(1 / rate, fxDp(1 / rate))} ${fr}. Mid-market rate; banks and card networks add a spread of roughly 1–3%.`;
}
async function fxSelect(sym) {
  state.fxSel = sym || "DX-Y.NYB";
  document.querySelectorAll("#fx-table tr").forEach(tr => tr.classList.toggle("sel", tr.dataset.sym === state.fxSel));
  try { state.fxQuote = await api(`/api/quote/${encodeURIComponent(state.fxSel)}?period=${state.fxPeriod}`); drawFxChart(); }
  catch (e) { $("#fx-chart-title").textContent = `${state.fxSel}: ${e.message}`; }
}
function drawFxChart() {
  const q = state.fxQuote; if (!q) return;
  const b = q.bars, first = b[0]?.c, last = b.at(-1)?.c, chgP = first ? (last / first - 1) * 100 : null;
  const pr = q.sym.replace("=X", ""), name = q.sym === "DX-Y.NYB" ? "DXY · US DOLLAR INDEX" : pr, quoteTxt = q.sym === "DX-Y.NYB" ? "index points" : `${pr.slice(3)} per 1 ${pr.slice(0, 3)}`;
  $("#fx-chart-title").innerHTML = `${esc(name)} &nbsp;<span style="color:#fff">${fmt(last, fxDp(last))}</span> <span class="today ${sign(q.today?.chg)}">TODAY ${pct(q.today?.pct)}</span> <span class="tag">${state.fxPeriod.toUpperCase()}: ${pct(chgP)}</span>`;
  $("#fx-legend").innerHTML = `<span><b style="color:#ffa028">■</b> PRICE (${quoteTxt})</span><span><b style="color:#4fa3ff">■</b> SMA 50</span><span><b style="color:#ff5fd2">■</b> SMA 200</span><span class="hint" style="cursor:pointer" id="fx-full">OPEN FULL CHART (GP) ›</span>`;
  $("#fx-full").onclick = () => { showView("eq"); load(q.sym); };
  drawSeries($("#fx-chart"), [{ pts: b.map(x => [x.t, x.s200]), color: "#ff5fd2", width: 1.1 }, { pts: b.map(x => [x.t, x.s50]), color: "#4fa3ff", width: 1.1 }, { pts: b.map(x => [x.t, x.c]), color: "#ffa028", width: 1.6 }], { unit: " " });
}

// ---------- TOP: market news from several outlets
state.top = { hours: 24, theme: null, q: "", outlet: "ALL", data: null, loadedAt: 0 };
const ago = iso => { if (!iso) return ""; const m = Math.round((Date.now() - new Date(iso)) / 60000);
  return m < 1 ? "just now" : m < 60 ? `${m}m ago` : m < 1440 ? `${Math.floor(m / 60)}h ${m % 60 ? (m % 60) + "m " : ""}ago` : new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric" }); };
const hhmm = iso => iso ? new Date(iso).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" }) : "";
const toneTag = n => n > 0 ? `<span class="up">▲</span>` : n < 0 ? `<span class="down">▼</span>` : `<span class="sub">•</span>`;
async function loadTop(force) {
  const T = state.top;
  if (!force && T.data && Date.now() - T.loadedAt < 4 * 60 * 1000) return renderTop();
  $("#top-upd").textContent = "Loading headlines from 8 outlets…";
  try { T.data = await api(`/api/topnews?hours=${T.hours}`); T.loadedAt = Date.now(); renderTop(); }
  catch (e) { $("#top-list").innerHTML = `<div class="down">News error: ${esc(e.message)}</div>`; }
}
function topFiltered() {
  const T = state.top, d = T.data; if (!d) return [];
  const q = T.q.trim().toLowerCase();
  return d.stories.filter(s => (!T.theme || s.themes.includes(T.theme)) &&
    (!q || (s.title + " " + s.summary + " " + s.tickers.join(" ") + " " + s.src + " " + s.outlet).toLowerCase().includes(q) || s.themes.some(k => (d.labels[k] || "").toLowerCase().includes(q))));
}
function renderTop() {
  const T = state.top, d = T.data; if (!d) return;
  const live = d.status.filter(x => x.ok).length;
  $("#top-upd").innerHTML = d.demo ? `<span class="down">DEMO HEADLINES: the news feeds couldn't be reached.</span>`
    : `${d.stories.length} stories from <b>${live}</b> outlets · updated ${hhmm(d.updated)} · refreshes every 5 min. Click a headline to open the article.`;
  $("#top-mood").innerHTML = `TONE: <span class="${d.mood.includes("upbeat") ? "up" : d.mood.includes("down") ? "down" : ""}">${d.mood.toUpperCase()}</span>`;
  $("#top-brief").innerHTML = `<div class="brief">${d.brief.map(l => `<p>${esc(l)}</p>`).join("")}</div>
    <div class="note2">Written automatically from today's headlines and market prices. Click a theme below to read the stories behind it.</div>`;
  $("#top-snap").innerHTML = d.snapshot.length ? `<div class="snapgrid">${d.snapshot.map(x => `<div class="click" data-sym="${esc(x.sym)}" style="cursor:pointer"><span>${esc(x.label)}</span><span>${fmt(x.last, x.last > 1000 ? 0 : 2)} ${pct(x.pct)}</span></div>`).join("")}</div>`
    + (d.snap_demo ? `<div class="note2 down">Prices are demo data.</div>` : "") : `<div class="sub">No prices.</div>`;
  $("#top-snap").querySelectorAll("[data-sym]").forEach(el => el.onclick = () => { showView("eq"); load(el.dataset.sym); });
  const mx = Math.max(1, ...d.themes.map(t => t.heat));
  $("#top-themes").innerHTML = d.themes.length ? d.themes.map(t => `<div class="theme${T.theme === t.key ? " on" : ""}" data-k="${t.key}">
      <div class="th"><span><b>${esc(t.label)}</b> <span class="sub">${t.count} ${t.count === 1 ? "story" : "stories"} · ${t.outlets.join(" ")}</span></span>${toneTag(t.tone)}</div>
      <div class="heat" style="width:${Math.round(t.heat / mx * 100)}%"></div>
      ${t.top.map(x => `<a href="${esc(x.link)}" target="_blank" rel="noopener" title="${esc(x.title)}">${esc(x.src)} · ${esc(x.title)}</a>`).join("")}</div>`).join("")
    : `<div class="sub">No themes yet.</div>`;
  $("#top-themes").querySelectorAll(".theme").forEach(el => el.onclick = e => { if (e.target.tagName === "A") return; T.theme = T.theme === el.dataset.k ? null : el.dataset.k; renderTop(); });
  const list = topFiltered().slice(0, 60);
  const lab = T.theme ? d.labels[T.theme] : null;
  $("#top-title").textContent = lab || T.q ? `TOP STORIES · ${(lab || "").toUpperCase()}${lab && T.q ? " · " : ""}${T.q ? `"${T.q.toUpperCase()}"` : ""} (${list.length})` : "TOP STORIES · RANKED BY COVERAGE & MARKET IMPACT";
  $("#top-clear").classList.toggle("hidden", !(T.theme || T.q));
  $("#top-list").innerHTML = list.length ? list.map((s, i) => `<div class="story">
      <div class="hd"><span class="rank">${i + 1}</span><a class="t" href="${esc(s.link)}" target="_blank" rel="noopener">${esc(s.title)}</a></div>
      ${s.summary ? `<div class="sum">${esc(s.summary)}</div>` : ""}
      <div class="meta"><span class="src" title="${esc(s.outlet)} · ${esc(s.section)}">${esc(s.src)}</span>${s.paywall ? `<span class="lock" title="Subscriber site: you may need to sign in to read the full article">🔒</span>` : ""}
        <span>${hhmm(s.time)} · ${ago(s.time)}</span>
        ${s.also.length ? `<span>also in</span>${s.also.map(a => `<a class="src alt" href="${esc(a.link)}" target="_blank" rel="noopener" title="${esc(a.title)}">${esc(a.src)}</a>`).join("")}` : ""}
        ${s.tickers.map(t => `<span class="chip" data-sym="${esc(t)}">${esc(t)}</span>`).join("")}
        ${s.themes.filter(k => k !== "stocks").slice(0, 3).map(k => `<span class="chip theme-chip" data-k="${k}">${esc(d.labels[k])}</span>`).join("")}
        ${toneTag(s.tone)}</div></div>`).join("")
    : `<div class="sub" style="padding:8px">No stories match. Click SHOW ALL to clear the filter.</div>`;
  $("#top-list").querySelectorAll(".chip[data-sym]").forEach(el => el.onclick = () => { showView("eq"); load(el.dataset.sym); say(`Loading ${el.dataset.sym}…`); });
  $("#top-list").querySelectorAll(".chip[data-k]").forEach(el => el.onclick = () => { T.theme = el.dataset.k; renderTop(); });
  $("#top-tickers").innerHTML = d.hot_tickers.length ? `<div class="tickcloud">${d.hot_tickers.map(x => `<span class="chip" data-sym="${esc(x.sym)}" title="mentioned in ${x.n} headline(s)">${esc(x.sym)} <span class="sub">${x.n}</span></span>`).join("")}</div>
    <div class="note2">Companies named in today's headlines. The number counts stories, plus extra outlets covering the same story.</div>` : `<div class="sub">No companies named yet.</div>`;
  $("#top-tickers").querySelectorAll("[data-sym]").forEach(el => el.onclick = () => { showView("eq"); load(el.dataset.sym); });
  const codes = ["ALL", ...Object.keys(d.outlets).filter(c => d.stories.some(s => s.src === c))];
  if (!codes.includes(T.outlet)) T.outlet = "ALL";
  $("#top-outlets").innerHTML = codes.map(c => `<a data-v="${c}" class="${c === T.outlet ? "on" : ""}" title="${esc(d.outlets[c]?.name || "All outlets")}">${c}</a>`).join("");
  $("#top-outlets").querySelectorAll("a").forEach(a => a.onclick = () => { T.outlet = a.dataset.v; renderTop(); });
  const wire = d.stories.filter(s => T.outlet === "ALL" || s.src === T.outlet || s.also.some(a => a.src === T.outlet))
    .map(s => T.outlet !== "ALL" && s.src !== T.outlet ? { ...s, ...s.also.find(a => a.src === T.outlet), summary: "" } : s)
    .sort((a, b) => (b.time || "").localeCompare(a.time || "")).slice(0, 50);
  $("#top-wire").innerHTML = wire.map(s => `<div class="wire"><a href="${esc(s.link)}" target="_blank" rel="noopener" title="${esc(s.summary || "")}">${esc(s.title)}</a>
      <div class="meta"><b style="color:var(--amber-dim)">${esc(s.src)}</b> ${esc(s.section || "")} · ${hhmm(s.time)}</div></div>`).join("") || `<div class="sub">Nothing from this outlet right now.</div>`;
  $("#top-status").innerHTML = d.status.map(x => `<div title="${esc(x.failed.join("; "))}"><span class="${x.ok ? "ok" : "bad"}">●</span> ${esc(x.outlet)} <span class="sub">${x.ok ? `${x.items} items` : "unreachable"}${x.failed.length && x.ok ? ` · ${x.failed.length} feed(s) down` : ""}${d.outlets[x.src]?.paywall ? " · subscriber site, headline + teaser only" : ""}</span></div>`).join("");
}
// ---------- CLIENT screens: RADAR (client news radar) and STRESS (stress test + tax estimate)
const m$ = (v, sgn) => { if (v == null || isNaN(v)) return "—"; const a = Math.abs(v), s = v < 0 ? "-" : sgn && v > 0 ? "+" : "";
  return s + (a >= 1e9 ? "$" + (a / 1e9).toFixed(2) + "B" : a >= 1e6 ? "$" + (a / 1e6).toFixed(a >= 1e7 ? 1 : 2) + "M" : a >= 1e3 ? "$" + Math.round(a / 1e3) + "K" : "$" + Math.round(a)); };
const m$c = v => v == null ? "—" : `<span class="${sign(v)}">${m$(v, true)}</span>`;
state.client = { samples: null, scenarios: null, radar: null, stress: null, filter: "all", sc: "gfc", raise: 1000000 };
state.pf = JSON.parse(localStorage.getItem("clientPf") || "null");
const pfQuery = () => state.pf.holdings.map(h => `${h.sym}:${Math.round(h.amt)}${h.basis != null && h.basis !== "" ? ":" + Math.round(h.basis) : ""}`).join(",");
const pfName = () => state.pf.key === "custom" ? "Custom portfolio" : (state.client.samples.find(s => s.key === state.pf.key) || {}).name || "Portfolio";
async function ensureSamples() {
  const C = state.client; if (C.samples) return;
  const d = await api("/api/client/samples"); C.samples = d.samples; C.scenarios = d.scenarios;
  if (!state.pf || !state.pf.holdings?.length) state.pf = { key: "founder", holdings: d.samples[0].holdings.map(h => ({ ...h })) };
  document.querySelectorAll(".pf-pick").forEach(sel => {
    sel.innerHTML = C.samples.map(s => `<option value="${s.key}">${esc(s.name)}</option>`).join("") + `<option value="custom">Custom portfolio (your own)</option>`;
    sel.onchange = () => { if (sel.value === "custom") { state.pf.key = "custom"; return openPf(); } setPf(sel.value); };
  });
  $("#st-pick").innerHTML = C.scenarios.map(s => `<a data-v="${s.key}">${s.short}</a>`).join("");
  $("#st-pick").querySelectorAll("a").forEach(a => a.onclick = () => { C.sc = a.dataset.v; renderStress(); });
}
function syncPick() { document.querySelectorAll(".pf-pick").forEach(sel => sel.value = state.pf.key); }
function setPf(key, holdings) {
  const s = state.client.samples.find(x => x.key === key);
  state.pf = { key: s ? key : "custom", holdings: holdings || (s ? s.holdings.map(h => ({ ...h })) : state.pf.holdings) };
  localStorage.setItem("clientPf", JSON.stringify(state.pf)); syncPick();
  state.client.radar = state.client.stress = null;
  if (state.view === "radar") loadRadar(); else if (state.view === "stress") loadStress();
}
// --- holdings editor
function openPf() {
  const rows = state.pf.holdings.length ? state.pf.holdings : [{ sym: "", amt: "", basis: "" }];
  $("#pf-samples").innerHTML = `<span class="sub">LOAD A SAMPLE:</span> ` + state.client.samples.map(s => `<button class="btn2" data-k="${s.key}" title="${esc(s.note)}">${esc(s.name.split("·")[0].trim())}</button>`).join("");
  $("#pf-samples").querySelectorAll("button").forEach(b => b.onclick = () => { pfRows(state.client.samples.find(s => s.key === b.dataset.k).holdings); state.pfDraftKey = b.dataset.k; });
  state.pfDraftKey = state.pf.key; pfRows(rows); $("#pf-modal").classList.remove("hidden");
}
function pfRows(rows) {
  $("#pf-rows").innerHTML = `<tr><th>TICKER</th><th>MARKET VALUE $</th><th>COST BASIS $ (optional)</th><th></th></tr>` + rows.map(h => `<tr>
    <td><input class="t" value="${esc(h.sym)}" placeholder="e.g. AAPL"></td><td><input class="a" value="${h.amt ? Math.round(h.amt) : ""}" placeholder="1000000"></td>
    <td><input class="b" value="${h.basis != null && h.basis !== "" ? Math.round(h.basis) : ""}" placeholder="—"></td><td><a title="Remove">✕</a></td></tr>`).join("");
  $("#pf-rows").querySelectorAll("a").forEach(a => a.onclick = () => { a.closest("tr").remove(); pfTotal(); state.pfDraftKey = "custom"; });
  $("#pf-rows").querySelectorAll("input").forEach(i => { i.oninput = () => { pfTotal(); state.pfDraftKey = "custom"; }; i.onkeydown = e => { if (e.key === "Enter") $("#pf-save").click(); }; });
  pfTotal();
}
const num = v => parseFloat(String(v).replace(/[$,\s]/g, "").replace(/k$/i, "e3").replace(/m$/i, "e6"));
function pfRead() {
  return [...$("#pf-rows").querySelectorAll("tr")].slice(1).map(tr => ({ sym: tr.querySelector(".t").value.trim().toUpperCase(), amt: num(tr.querySelector(".a").value), basis: tr.querySelector(".b").value.trim() ? num(tr.querySelector(".b").value) : null }))
    .filter(h => h.sym && h.amt > 0);
}
function pfTotal() { const hs = pfRead(); $("#pf-total").textContent = `${hs.length} holdings · total ${m$(hs.reduce((a, h) => a + h.amt, 0))}`; }
$("#pf-add").onclick = () => {
  const keep = [...$("#pf-rows").querySelectorAll("tr")].slice(1).map(tr => ({ sym: tr.querySelector(".t").value, amt: num(tr.querySelector(".a").value) || "", basis: tr.querySelector(".b").value ? num(tr.querySelector(".b").value) : "" }));
  keep.push({ sym: "", amt: "", basis: "" }); pfRows(keep); $("#pf-rows").querySelector("tr:last-child .t").focus();
};
$("#pf-save").onclick = () => { const hs = pfRead(); if (!hs.length) return say("Add at least one holding"); $("#pf-modal").classList.add("hidden"); setPf(state.pfDraftKey || "custom", hs); };
$("#pf-close").onclick = () => { $("#pf-modal").classList.add("hidden"); syncPick(); };
document.querySelectorAll(".pf-edit").forEach(b => b.onclick = () => ensureSamples().then(openPf));

// --- RADAR
async function loadRadar(force) {
  await ensureSamples(); syncPick(); const C = state.client;
  if (C.radar && !force) return renderRadar();
  $("#radar-upd").textContent = "Scanning news, price moves and earnings…";
  if (!C.radar) $("#radar-list").innerHTML = `<div class="loading">Scanning news, price moves and earnings dates for your names… (first load takes 10-20 seconds)</div>`;
  const q = pfQuery(); C.radarQ = q;
  try { const d = await api(`/api/radar?h=${encodeURIComponent(q)}`); if (C.radarQ !== q) return; C.radar = d; C.radarAt = Date.now(); renderRadar(); }
  catch (e) { $("#radar-list").innerHTML = `<div class="down">Radar error: ${esc(e.message)}</div>`; $("#radar-upd").textContent = ""; }
}
function renderRadar() {
  const C = state.client, d = C.radar; if (!d) return; setFeed(d.demo);
  const top = d.events[0];
  $("#radar-upd").innerHTML = `${d.events.length} items · updated ${hhmm(d.updated)} · refreshes every 5 min`;
  $("#radar-sum").innerHTML = `<div style="display:flex;justify-content:space-between;align-items:baseline"><span class="pfbig">${m$(d.total)}</span><span>${m$c(d.day_chg)} ${pct(d.day_pct)} <span class="sub">TODAY</span></span></div>
    <div class="sumgrid"><div><span class="sub">STOCKS &amp; STOCK FUNDS</span><span>${fmt(d.equity_w, 0)}%</span></div><div><span class="sub">BONDS &amp; CASH-LIKE</span><span>${fmt(d.bond_w, 0)}%</span></div>
    <div><span class="sub">HIGH-PRIORITY ITEMS</span><span class="${d.events.some(e => e.level === "HIGH") ? "down" : ""}">${d.events.filter(e => e.level === "HIGH").length}</span></div><div><span class="sub">EARNINGS ≤ 30 DAYS</span><span>${d.earnings.filter(e => e.days_to <= 30).length}</span></div></div>
    ${top ? `<div class="verdict"><b>TOP OF THE RADAR:</b> ${esc(top.title)}</div>` : ""}`;
  $("#radar-hold").innerHTML = `<tr><th>HOLDING</th><th>VALUE</th><th>WT</th><th>1D</th><th>YTD</th><th>EARNINGS</th></tr>` + d.holdings.map(h => `<tr class="click" data-sym="${esc(h.sym)}">
    <td><span class="sym">${esc(h.sym)}</span><div class="sub" style="max-width:150px;overflow:hidden;text-overflow:ellipsis">${esc(h.name)}</div></td><td class="n">${m$(h.amt)}</td><td class="n">${fmt(h.w, 1)}%</td>
    <td class="n">${pct(h.d1)}</td><td class="n">${pct(h.ytd, 1)}</td><td class="n">${h.ern ? `<span title="in ${h.ern_days} days">${h.ern.slice(5)}</span>` : `<span class="sub">${h.type === "EQUITY" ? "—" : "fund"}</span>`}</td></tr>`).join("");
  $("#radar-hold").querySelectorAll("tr[data-sym]").forEach(tr => tr.onclick = () => { if (tr.dataset.sym === "CASH") return; showView("eq"); load(tr.dataset.sym); });
  const mx = Math.max(...d.exposure.map(e => e.w), 1);
  $("#radar-expo").innerHTML = `<table class="tbl">${d.exposure.slice(0, 9).map(e => `<tr><td><span class="sym">${esc(e.sym)}</span> <span class="sub">${esc(e.name.slice(0, 22))}</span></td>
      <td class="n" style="width:90px"><span class="wbar" style="width:${Math.round(e.w / mx * 60)}px"></span></td><td class="n">${fmt(e.w, 1)}%</td>
      <td class="via">${e.via.map(v => v.sym === "direct" ? "direct" : v.sym).join(" + ")}</td></tr>`).join("")}</table>
    <div class="note2">Combines stocks you own directly with each fund's top 10 holdings. Your stock funds hold many more names than shown.</div>`;
  const F = C.filter, list = d.events.filter(e => F === "all" || (F === "HIGH" ? e.level === "HIGH" : F === "move" ? (e.kind === "move" || e.kind === "level") : e.kind === F));
  $("#radar-list").innerHTML = list.length ? list.map((e, i) => `<div class="ev ${e.level}">
      <div class="hd"><span class="rank">${i + 1}</span>${e.link ? `<a class="t" href="${esc(e.link)}" target="_blank" rel="noopener">${esc(e.title)}</a>` : `<span class="t">${esc(e.title)}</span>`}</div>
      <div class="why"><b>Why it matters:</b> ${esc(e.why)}</div>
      ${e.held || e.impact ? `<div class="held">${esc(e.held)} ${esc(e.impact)}</div>` : ""}
      <div class="meta"><span class="lvl ${e.level}">${e.level}</span><span class="cat">${esc(e.cat)}</span>${e.src ? `<span class="src">${esc(e.src)}</span>` : ""}
        ${e.time && e.kind === "news" || e.kind === "market" ? `<span>${ago(e.time)}</span>` : ""}
        ${e.also?.length ? `<span>also ${e.also.map(a => `<a class="src alt" href="${esc(a.link)}" target="_blank" rel="noopener" title="${esc(a.title)}">${esc(a.src || "")}</a>`).join("")}</span>` : ""}
        ${e.syms.map(s => `<span class="chip" data-sym="${esc(s)}">${esc(s)}</span>`).join("")}</div></div>`).join("")
    : `<div class="sub" style="padding:8px">Nothing in this filter right now.</div>`;
  $("#radar-list").querySelectorAll(".chip[data-sym]").forEach(el => el.onclick = () => { showView("eq"); load(el.dataset.sym); });
  $("#radar-title").textContent = F === "all" ? "THE RADAR · RANKED BY IMPORTANCE TO THIS PORTFOLIO" : `THE RADAR · ${$("#radar-filter a.on").textContent} (${list.length})`;
  $("#radar-ern").innerHTML = d.earnings.length ? `<table class="tbl"><tr><th>DATE</th><th>COMPANY</th><th>YOUR EXPOSURE</th><th>TYPICAL MOVE</th></tr>${d.earnings.map(e => `<tr class="click" data-sym="${esc(e.sym)}">
      <td>${e.date.slice(5)} <span class="sub">${e.days_to === 0 ? "today" : e.days_to + "d"}</span></td><td><span class="sym">${esc(e.sym)}</span> <span class="sub">${e.timing === "before the open" ? "BMO" : e.timing ? "AMC" : ""}</span></td>
      <td class="n">${fmt(e.w, 1)}% <span class="sub">${e.via.map(v => v === "direct" ? "direct" : v).join("+")}</span></td><td class="n">${e.avg_move ? "±" + fmt(e.avg_move, 1) + "%" : "—"}</td></tr>`).join("")}</table>
      <div class="note2">Typical move = average next-day stock move after its recent reports. BMO = before the open, AMC = after the close.</div>` : `<div class="sub">No earnings dates found in the next 60 days.</div>`;
  $("#radar-ern").querySelectorAll("tr[data-sym]").forEach(tr => tr.onclick = () => loadErn(tr.dataset.sym));
  const cs = d.holdings.filter(h => h.chg).sort((a, b) => Math.abs(b.chg) - Math.abs(a.chg)), cm = Math.max(1, ...cs.map(h => Math.abs(h.chg)));
  $("#radar-contrib").innerHTML = cs.length ? cs.slice(0, 8).map(h => `<div class="secrow" data-sym="${esc(h.sym)}"><span><span class="sym">${esc(h.sym)}</span> <span class="sub">${pct(h.d1)}</span></span>
      <div class="bar"><div class="mid"></div><i style="${h.chg >= 0 ? "left:50%" : "right:50%"};width:${Math.abs(h.chg) / cm * 50}%;background:${h.chg >= 0 ? "var(--up)" : "var(--down)"}"></i></div><span style="text-align:right">${m$c(h.chg)}</span></div>`).join("")
    : `<div class="sub">No price changes yet today.</div>`;
  $("#radar-contrib").querySelectorAll("[data-sym]").forEach(el => el.onclick = () => { showView("eq"); load(el.dataset.sym); });
}
document.querySelectorAll("#radar-filter a").forEach(a => a.onclick = () => { state.client.filter = a.dataset.v; document.querySelectorAll("#radar-filter a").forEach(x => x.classList.toggle("on", x === a)); renderRadar(); });

// --- STRESS
async function loadStress(force) {
  await ensureSamples(); syncPick(); const C = state.client;
  if (C.stress && !force) return renderStress();
  $("#st-upd").textContent = "Replaying history…";
  if (!C.stress) $("#st-cards").innerHTML = `<div class="loading">Replaying history… (first load can take 20-30 seconds)</div>`;
  const q = pfQuery(); C.stressQ = q;
  try { const d = await api(`/api/stress?h=${encodeURIComponent(q)}`); if (C.stressQ !== q) return; C.stress = d; renderStress(); }
  catch (e) { $("#st-cards").innerHTML = `<div class="down">Stress test error: ${esc(e.message)}</div>`; $("#st-upd").textContent = ""; }
}
function renderStress() {
  const C = state.client, d = C.stress; if (!d) return;
  const sc = d.scenarios.find(s => s.key === C.sc) || d.scenarios[0]; C.sc = sc.key;
  $("#st-upd").innerHTML = `${esc(pfName())} · ${m$(d.total)} · real daily prices back to 1999`;
  document.querySelectorAll("#st-pick a").forEach(a => a.classList.toggle("on", a.dataset.v === sc.key));
  $("#st-cards").innerHTML = d.scenarios.map(s => `<div class="scard${s.key === sc.key ? " on" : ""}" data-k="${s.key}">
      <div class="nm"><span>${esc(s.name.toUpperCase())}</span><span class="sub">${s.start.slice(0, 7)} → ${s.end.slice(0, 7)}</span></div>
      <div class="row"><div><span>THIS PORTFOLIO</span><b class="${sign(s.worst)}">${fmt(s.worst, 1)}%</b><span class="sub">${m$(s.worst_amt)}</span></div>
        <div><span>S&amp;P 500</span><b class="${sign(s.bench_worst)}">${fmt(s.bench_worst, 1)}%</b></div>
        <div><span>BACK TO EVEN</span><b>${s.rec_months != null ? fmt(s.rec_months, 0) + " mo" : "not yet"}</b><span class="sub">S&amp;P ${s.bench_rec_months != null ? fmt(s.bench_rec_months, 0) + " mo" : "—"}</span></div></div></div>`).join("")
    + `<div class="note2">Worst point = the portfolio's lowest value during the drop, measured from the market's peak. "Back to even" counts months from the peak until the portfolio regained its starting value.</div>`;
  $("#st-cards").querySelectorAll(".scard").forEach(el => el.onclick = () => { C.sc = el.dataset.k; renderStress(); });
  const worse = sc.worst < sc.bench_worst - 2, better = sc.worst > sc.bench_worst + 2;
  const lead = `In a repeat of the <b>${esc(sc.name)}</b>, this portfolio would have fallen about <b class="down">${fmt(-sc.worst, 0)}%</b> at its worst point, roughly <b class="down">${m$(-sc.worst_amt)}</b> on today's ${m$(d.total)}, ${worse ? "a deeper drop than" : better ? "a smaller drop than" : "about the same as"} the S&P 500's ${fmt(-sc.bench_worst, 0)}%. ${sc.rec_months != null ? `It would have taken about <b>${fmt(sc.rec_months, 0)} months</b> from the peak to get back to even${sc.bench_rec_months != null ? ` (S&P 500: ${fmt(sc.bench_rec_months, 0)} months)` : ""}.` : "It would not yet have fully recovered."}`;
  const hurt = [...sc.holdings].sort((a, b) => a.pnl - b.pnl), helped = sc.holdings.filter(h => h.pnl > 0);
  $("#st-what-title").textContent = sc.name.toUpperCase();
  $("#st-what").innerHTML = `<p class="lead">${lead}</p><p class="note">${esc(sc.what)}</p>
    <p class="note"><b style="color:var(--amber)">Biggest drag:</b> ${esc(hurt[0].sym)} (${m$(hurt[0].pnl)}).${helped.length ? ` <b style="color:var(--up)">Cushion:</b> ${helped.map(h => `${esc(h.sym)} ${m$(h.pnl, true)}`).join(", ")}.` : " Nothing in the portfolio rose during this drop."}</p>
    ${sc.proxied ? `<p class="note2">${sc.proxied} holding(s) did not trade yet, so a similar fund or sector stands in (see the table). Stand-ins are approximations.</p>` : ""}`;
  $("#st-title").textContent = `${sc.name.toUpperCase()} · PORTFOLIO vs S&P 500`;
  $("#st-dates").textContent = `PEAK ${sc.start} · S&P LOW ${sc.bench_date}`;
  $("#st-worst-date").textContent = `PORTFOLIO LOW ${sc.worst_date}`;
  $("#st-hold").innerHTML = `<tr><th>HOLDING</th><th>VALUE TODAY</th><th>CHANGE</th><th>$ IMPACT</th><th style="text-align:left">DATA USED</th></tr>` + sc.holdings.map(h => `<tr>
      <td><span class="sym">${esc(h.sym)}</span></td><td class="n">${m$(h.amt)}</td><td class="n">${pct(h.ret, 1)}</td><td class="n">${m$c(h.pnl)}</td>
      <td class="sub" style="white-space:normal">${h.note ? esc(h.note) : "actual prices"}</td></tr>`).join("")
    + `<tr><td><b>TOTAL</b></td><td class="n">${m$(d.total)}</td><td class="n">${pct(sc.worst, 1)}</td><td class="n">${m$c(sc.worst_amt)}</td><td></td></tr>`;
  requestAnimationFrame(drawStress); renderTax();
}
function drawStress() {
  const d = state.client.stress; if (!d || state.view !== "stress") return;
  const sc = d.scenarios.find(s => s.key === state.client.sc);
  drawSeries($("#st-chart"), [{ pts: sc.curve.map(c => [c.t, c.b]), color: "#4fa3ff", width: 1.4 }, { pts: sc.curve.map(c => [c.t, c.p]), color: "#ffa028", width: 2.2 }], { zero: true });
}
function renderTax() {
  const C = state.client, d = C.stress; if (!d) return;
  const rate = ["#tx-fed", "#tx-niit", "#tx-state"].reduce((a, id) => a + (num($(id).value) || 0), 0) / 100;
  const hs = state.pf.holdings.map(h => ({ ...h, basisKnown: h.basis != null && h.basis !== "" && !isNaN(h.basis), b: h.basis != null && h.basis !== "" && !isNaN(h.basis) ? +h.basis : +h.amt }));
  const total = hs.reduce((a, h) => a + h.amt, 0), gain = hs.reduce((a, h) => a + h.amt - h.b, 0);
  const unknown = hs.filter(h => !h.basisKnown && h.sym !== "CASH").map(h => h.sym);
  // 1) raise cash: pro rata vs tax-aware (sell the highest-basis holdings first)
  const raise = Math.min(C.raise, total), f = raise / total;
  const proGain = hs.reduce((a, h) => a + f * (h.amt - h.b), 0);
  let left = raise, smartGain = 0; const picks = [];
  [...hs].sort((a, b) => (a.amt - a.b) / a.amt - (b.amt - b.b) / b.amt).forEach(h => { if (left <= 0) return; const sell = Math.min(left, h.amt); left -= sell; smartGain += sell * (h.amt - h.b) / h.amt; picks.push(`${h.sym} ${m$(sell)}`); });
  const tax = g => Math.max(0, g) * rate;
  // 2) largest position: cost to diversify vs what it lost in this scenario
  const sc = d.scenarios.find(s => s.key === C.sc), big = [...hs].filter(h => (d.types || {})[h.sym] === "EQUITY").sort((a, b) => b.amt - a.amt)[0] || hs[0], bigW = (d.types || {})[big.sym] === "EQUITY" ? big.amt / total : 0;
  const bigSc = sc.holdings.find(h => h.sym === big.sym);
  // 3) loss harvesting if this drop happened now
  const harvest = hs.map(h => { const r = (sc.holdings.find(x => x.sym === h.sym) || {}).ret || 0; const after = h.amt * (1 + r / 100); return { sym: h.sym, loss: Math.max(0, h.b - after) }; }).filter(x => x.loss > 1000);
  const hLoss = harvest.reduce((a, x) => a + x.loss, 0);
  $("#tax-out").innerHTML = `
    <div class="taxbox"><h4>1 · GAINS BUILT INTO THE PORTFOLIO TODAY</h4>
      <div class="kv2"><span>Market value</span><span>${m$(total)}</span><span>Cost basis</span><span>${m$(total - gain)}</span><span>Unrealized gain</span><span class="${sign(gain)}">${m$(gain, true)}</span>
      <span>Tax if everything were sold today (${fmt(rate * 100, 1)}%)</span><span class="down">${m$(tax(gain))}</span></div>
      ${unknown.length ? `<p class="note2">No cost basis entered for ${unknown.join(", ")}: treated as no gain.</p>` : ""}</div>
    <div class="taxbox"><h4>2 · RAISING CASH (e.g. a purchase, or rebalancing)</h4>
      <p>Amount to raise: $<input class="taxin" id="tx-raise" value="${Math.round(C.raise).toLocaleString("en-US")}"></p>
      <div class="kv2"><span>Sell a slice of everything (pro rata)</span><span class="down">${m$(tax(proGain))} tax</span>
      <span>Sell highest-cost-basis holdings first</span><span class="${tax(smartGain) < tax(proGain) ? "good" : ""}">${m$(tax(smartGain))} tax</span></div>
      <p class="note2">Tax-aware order: ${esc(picks.slice(0, 4).join(", "))}${picks.length > 4 ? "…" : ""}. ${tax(proGain) - tax(smartGain) > 500 ? `Estimated saving: <b class="good">${m$(tax(proGain) - tax(smartGain))}</b>.` : ""}${smartGain < 0 ? ` Realizes a net loss of ${m$(-smartGain)}, which can offset other gains.` : ""}</p></div>
    ${bigW >= 0.1 && big.basisKnown ? `<div class="taxbox"><h4>3 · CONCENTRATION CHECK: ${esc(big.sym)} (${fmt(bigW * 100, 0)}% OF PORTFOLIO)</h4>
      <p>Selling all of ${esc(big.sym)} today would realize about <b>${m$(big.amt - big.b)}</b> of gains, roughly <b class="down">${m$(tax(big.amt - big.b))}</b> in tax.</p>
      <p>In the ${esc(sc.name)} replay, this one position ${bigSc && bigSc.pnl < 0 ? `lost about <b class="down">${m$(-bigSc.pnl)}</b> (${fmt(bigSc.ret, 0)}%)` : `changed ${m$(bigSc?.pnl, true)}`}. ${bigSc && -bigSc.pnl > tax(big.amt - big.b) ? "The drawdown risk is larger than the tax bill, which is the usual case for trimming over time, using exchange funds, charitable trusts or gifting, or hedging with options." : "Here the tax bill would exceed the drawdown, so a gradual or hedged approach may make more sense than selling all at once."}</p></div>` : ""}
    <div class="taxbox"><h4>${bigW >= 0.1 && big.basisKnown ? 4 : 3} · IF A ${esc(sc.short)}-STYLE DROP HAPPENED NOW: TAX-LOSS HARVESTING</h4>
      ${hLoss > 0 ? `<p>Holdings that would fall below what was paid: ${harvest.map(x => `${esc(x.sym)} ${m$(x.loss)}`).join(", ")}.</p>
        <p>Harvesting about <b>${m$(hLoss)}</b> of losses could offset gains elsewhere, worth roughly <b class="good">${m$(hLoss * rate)}</b> in tax at these rates.</p>`
        : `<p>No holding would fall below its cost basis, so there would be no losses to harvest. Low-basis positions cushion the tax hit but give no tax benefit in a drop.</p>`}
      <p class="note2">Losses offset gains first, then up to $3,000 a year of ordinary income; the rest carries forward. Wash-sale rule: buying the same security back within 30 days cancels the loss, so advisors switch into a similar (not identical) fund to stay invested.</p></div>
    <p class="note2" style="margin-top:10px">Illustrative only. Real results depend on tax lots, holding periods, other income and state residency. Talk to a tax professional before acting.</p>`;
  $("#tx-raise").onchange = e => { C.raise = num(e.target.value) || 0; renderTax(); };
}
["#tx-fed", "#tx-niit", "#tx-state"].forEach(id => $(id).addEventListener("input", renderTax));
// ---------- navigation & commands
function load(sym) {
  state.sym = sym;
  document.querySelectorAll("#watch tr").forEach(tr => tr.classList.toggle("sel", tr.dataset.sym === sym));
  loadQuote().then(() => { runBacktest(); loadNews(); });
}
function refresh() {
  loadMarket(); loadWatch(); load(state.sym);
  if (state.view === "fed") loadFed(); else state.fed = null;
  if (state.view === "most") loadMovers(); else state.mostLoaded = false;
  if (state.view === "ern") { loadErnCalendar(); loadErn(); } else state.ernCalLoaded = false;
  if (state.view === "fx") loadFx(); else state.fxData = null;
  if (state.view === "top") loadTop(true); else state.top.data = null;
  if (state.view === "radar") loadRadar(true); else state.client.radar = null;
  if (state.view === "stress") loadStress(true);
  say("Refreshed");
}
const PERIODS = ["1D", "5D", "1M", "3M", "6M", "1Y", "2Y", "5Y", "10Y"];
function setPeriod(p) { state.period = p; document.querySelectorAll("#periods a").forEach(a => a.classList.toggle("on", a.dataset.p === p)); }
function setStyle(st) {
  state.style = st; localStorage.setItem("chartStyle", st);
  document.querySelectorAll("#styles a").forEach(a => a.classList.toggle("on", a.dataset.s === st)); drawChart();
}
function runCommand(raw) {
  let parts = raw.trim().toUpperCase().replace(/<GO>/g, "").split(/\s+/).filter(Boolean)
    .filter(t => !["US", "EQUITY", "EQ", "INDEX", "GO", "CURNCY", "CURRENCY"].includes(t)); if (!parts.length) return;
  const FUNCS = { FX: "fx", FXC: "fx", ERN: "ern", EE: "ern", EA: "ern", EVTS: "ern", EARNINGS: "ern", GP: "eq", GIP: "eq", DES: "eq", CN: "eq", MOST: "most", MOV: "most", MOVERS: "most" };
  if (parts.length >= 2 && FUNCS[parts[1]] && !FUNCS[parts[0]]) parts = [parts[1], parts[0], ...parts.slice(2)]; // "NVDA ERN" -> "ERN NVDA"
  const [head, ...rest] = parts;
  if (["MOST", "MOV", "MOVERS", "GAINERS", "LOSERS"].includes(head)) { say("Biggest movers"); return showView("most"); }
  if (["ERN", "EE", "EA", "EVTS", "EARNINGS"].includes(head)) {
    const t = rest[0] ? ({ GOOGLE: "GOOGL", NVIDIA: "NVDA", TESLA: "TSLA", APPLE: "AAPL", MICROSOFT: "MSFT", AMAZON: "AMZN" }[rest[0]] || rest[0]) : null;
    say(`Earnings ${t || ""}`); return loadErn(t);
  }
  if (["GP", "GIP", "DES", "CN"].includes(head)) { if (rest[0]) { showView("eq"); return load(fxSym(rest[0]) || rest[0]); } return showView("eq"); }
  if (["FX", "FXC", "WCRS", "FXIP", "FOREX", "CURRENCIES", "WCR"].includes(head)) { say("FX & the dollar"); showView("fx"); if (head === "FXC") $("#fx-matrix").scrollIntoView({ block: "nearest" }); return; }
  if (["TOP", "N", "NEWS", "NI", "BRIEF", "HEADLINES"].includes(head)) {
    state.top.theme = null; state.top.q = rest.join(" ").toLowerCase(); $("#top-q").value = state.top.q;
    say("Top news" + (rest.length ? `: ${rest.join(" ")}` : "")); showView("top"); return;
  }
  if (["RADAR", "CR", "CLIENT", "PORT", "MYNEWS", "PRTU"].includes(head)) { say("Client news radar"); showView("radar"); return pfCommand(rest); }
  if (["STRESS", "SCEN", "SIM", "STRS", "TAX", "PSIM"].includes(head)) {
    const y = rest.find(x => /^(19|20)\d\d$/.test(x)); say("Portfolio stress test");
    ensureSamples().then(() => { const s = y && state.client.scenarios.find(c => c.short === y || c.start.startsWith(y) || c.end.startsWith(y)); if (s) state.client.sc = s.key;
      showView("stress"); pfCommand(rest.filter(x => x !== y)); if (head === "TAX") $("#tax").scrollIntoView({ block: "nearest" }); }); return;
  }
  if (fxSym(head)) { showView("fx"); return fxSelect(fxSym(head)); }
  if (head === "HELP" || head === "?") return $("#help").classList.remove("hidden");
  if (["FED", "RATES", "BONDS", "MACRO", "FOMC", "TREASURIES", "YIELDS"].includes(head)) { say("Fed & rates"); return showView("fed"); }
  if (head === "REFRESH" || head === "R") return refresh();
  if (head === "LINE" || head === "CANDLE" || head === "CANDLES") return setStyle(head === "LINE" ? "line" : "candle");
  if (head === "BT") { if (rest[0]) $("#bt-fast").value = rest[0]; if (rest[1]) $("#bt-slow").value = rest[1]; if (rest[2]) $("#bt-years").value = rest[2]; return runBacktest(); }
  if (PERIODS.includes(head)) { setPeriod(head.toLowerCase()); return loadQuote(); }
  const sym = ["MKT", "SPX", "SP500", "S&P", "MARKET"].includes(head) ? "^GSPC" : head;
  const p = rest.find(x => PERIODS.includes(x)); if (p) setPeriod(p.toLowerCase());
  showView("eq"); load(sym); say(`Loading ${sym}…`);
}

$("#cmd").addEventListener("keydown", e => { if (e.key === "Enter") { runCommand(e.target.value); e.target.value = ""; } });
document.querySelectorAll(".fkeys button").forEach(b => b.onclick = () => runCommand(b.dataset.cmd));
document.querySelectorAll("#periods a").forEach(a => a.onclick = () => { setPeriod(a.dataset.p); loadQuote(); });
document.querySelectorAll("#sector-range a").forEach(a => a.onclick = () => { state.sectorKey = a.dataset.k; document.querySelectorAll("#sector-range a").forEach(x => x.classList.toggle("on", x === a)); renderSectors(); });
document.querySelectorAll("#styles a").forEach(a => a.onclick = () => setStyle(a.dataset.s));
setStyle(state.style);
$("#bt-run").onclick = runBacktest;
$("#recent-clear").onclick = () => { state.recent = []; localStorage.setItem("recent", "[]"); loadWatch(); };
document.querySelectorAll("#fx-window a").forEach(a => a.onclick = () => { state.fxWin = a.dataset.v; document.querySelectorAll("#fx-window a").forEach(x => x.classList.toggle("on", x === a)); renderFx(); });
document.querySelectorAll("#fx-periods a").forEach(a => a.onclick = () => { state.fxPeriod = a.dataset.p; document.querySelectorAll("#fx-periods a").forEach(x => x.classList.toggle("on", x === a)); fxSelect(state.fxSel); });
["#cv-amt", "#cv-from", "#cv-to"].forEach(id => $(id).addEventListener("input", convert));
$("#cv-amt").addEventListener("keydown", e => { if (!/^F\d+$/.test(e.key) && e.key !== "Escape") e.stopPropagation(); });
document.querySelectorAll("#most-scope a").forEach(a => a.onclick = () => { state.most.scope = a.dataset.v; document.querySelectorAll("#most-scope a").forEach(x => x.classList.toggle("on", x === a)); loadMovers(); });
document.querySelectorAll("#most-window a").forEach(a => a.onclick = () => { state.most.window = a.dataset.v; document.querySelectorAll("#most-window a").forEach(x => x.classList.toggle("on", x === a)); loadMovers(); });
$("#most-go").onclick = loadMovers;
["#most-min", "#most-price"].forEach(id => $(id).addEventListener("keydown", e => { if (e.key === "Enter") { e.stopPropagation(); loadMovers(); } }));
document.querySelectorAll("#ern-days a").forEach(a => a.onclick = () => { state.ern.days = +a.dataset.v; document.querySelectorAll("#ern-days a").forEach(x => x.classList.toggle("on", x === a)); loadErnCalendar(); });
document.querySelectorAll("#top-hours a").forEach(a => a.onclick = () => { state.top.hours = +a.dataset.v; document.querySelectorAll("#top-hours a").forEach(x => x.classList.toggle("on", x === a)); loadTop(true); });
$("#top-q").addEventListener("input", e => { state.top.q = e.target.value; renderTop(); });
$("#top-q").addEventListener("keydown", e => { if (!/^F\d+$/.test(e.key) && e.key !== "Escape") e.stopPropagation(); });
$("#top-clear").onclick = () => { state.top.theme = null; state.top.q = ""; $("#top-q").value = ""; renderTop(); };
setInterval(() => { if (state.view === "top") loadTop(true); if (state.view === "radar" && !document.hidden) loadRadar(true); }, 5 * 60 * 1000);
// Coming back to a tab that sat in the background (e.g. left open overnight): reload everything so it's current.
let hiddenAt = null;
document.addEventListener("visibilitychange", () => {
  if (document.hidden) { hiddenAt = Date.now(); return; }
  if (hiddenAt && Date.now() - hiddenAt > 10 * 60 * 1000) refresh();
  hiddenAt = null;
});
$("#help-close").onclick = () => $("#help").classList.add("hidden");
const FKEYS = { F1: "SPX", F2: "FED", F3: "MOST", F4: "ERN", F5: "FX", F6: "TOP", F7: "RADAR", F8: "STRESS", F9: "REFRESH", F10: "HELP" };
// "RADAR B" loads sample B; "RADAR NVDA 500000 VOO 1000000" sets custom holdings (ticker, market value pairs)
function pfCommand(rest) {
  if (!rest.length) return;
  ensureSamples().then(() => {
    const smp = { A: "founder", B: "exec", C: "family", FOUNDER: "founder", EXEC: "exec", EXECUTIVE: "exec", FAMILY: "family" }[rest[0]];
    if (smp) return setPf(smp);
    const hs = []; for (let i = 0; i < rest.length - 1; i += 2) { const a = num(rest[i + 1]); if (a > 0) hs.push({ sym: rest[i], amt: a, basis: null }); }
    if (hs.length) setPf("custom", hs); else say("Try RADAR NVDA 500000 VOO 1000000, or RADAR A / B / C for a sample");
  });
}
document.addEventListener("keydown", e => {
  if (FKEYS[e.key]) { e.preventDefault(); runCommand(FKEYS[e.key]); }
  else if (e.key === "Escape") { $("#help").classList.add("hidden"); $("#pf-modal").classList.add("hidden"); state.sel = null; drawChart(); }
  else if (e.key === "/" && document.activeElement !== $("#cmd")) { e.preventDefault(); $("#cmd").focus(); }
  else if (document.activeElement.tagName !== "INPUT" && /^[a-zA-Z0-9]$/.test(e.key) && !e.metaKey && !e.ctrlKey) $("#cmd").focus();
});
const chartEl = $("#chart");
const chartX = e => e.clientX - chartEl.getBoundingClientRect().left;
const idxAt = x => { const g = state.geo; return g ? Math.max(0, Math.min(g.n - 1, Math.floor((x - 6) / g.plotW * g.n))) : 0; };
chartEl.addEventListener("pointerdown", e => {
  if (e.button !== 0) return; chartEl.setPointerCapture(e.pointerId);
  const i = idxAt(chartX(e)); state.sel = { a: i, b: i, dragging: true }; drawChart(chartX(e));
});
chartEl.addEventListener("pointermove", e => {
  if (state.sel?.dragging) { state.sel.b = idxAt(chartX(e)); drawChart(); } else drawChart(chartX(e));
});
chartEl.addEventListener("pointerup", e => {
  if (!state.sel) return; state.sel.dragging = false;
  if (state.sel.a === state.sel.b) state.sel = null; // a plain click clears the measurement
  drawChart(chartX(e));
});
chartEl.addEventListener("pointerleave", () => { if (!state.sel?.dragging) drawChart(); });
window.addEventListener("resize", () => { if (state.view === "stress") drawStress(); else if (state.view === "fx") drawFxChart(); else if (state.view === "fed" && state.fed) renderFed(state.fed); else if (state.view === "ern" && state.ern.data) drawErnChart(state.ern.data.hist); else { drawChart(); drawEquity(); } });
setInterval(() => { $("#clock").textContent = new Date().toLocaleString("en-US", { weekday: "short", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" }); }, 1000);
// Live updates: prices refresh on their own every 30 s while the tab is visible (no page reload needed).
setInterval(() => {
  if (document.hidden) return;
  loadMarket(); loadWatch();
  if (state.view === "eq" && !state.sel) loadQuote();
  else if (state.view === "fx") loadFx();
}, 30 * 1000);
setInterval(() => { if (!document.hidden && state.view === "most") loadMovers(); }, 60 * 1000);

loadMarket(); loadWatch(); load(state.sym);
// Links like /?cmd=RADAR or /?cmd=STRESS%202022 open a screen directly.
const startCmd = new URLSearchParams(location.search).get("cmd"); if (startCmd) runCommand(startCmd);
