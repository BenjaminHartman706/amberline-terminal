"""Amberline Terminal: a small market terminal you run on your own computer.

Data comes from Yahoo Finance through the free `yfinance` library (no API key).
If the live feed can't be reached, the app falls back to clearly labeled
DEMO data so the screen still works.
"""
from __future__ import annotations

import math
import os
import zlib
import time
import webbrowser
import threading
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

HERE = Path(__file__).parent
app = FastAPI(title="Amberline Terminal")

# ---------------------------------------------------------------- settings
WATCHLIST = ["^GSPC"]  # always shown; the panel also lists the tickers you look up (kept in your browser)
INDICES = [
    ("^GSPC", "S&P 500"), ("^DJI", "DOW JONES"), ("^IXIC", "NASDAQ COMP"),
    ("^RUT", "RUSSELL 2000"), ("^VIX", "VIX"), ("^TNX", "US 10Y YIELD"),
    ("^FTSE", "FTSE 100"), ("^GDAXI", "DAX"), ("^N225", "NIKKEI 225"),
    ("^HSI", "HANG SENG"), ("GC=F", "GOLD"), ("CL=F", "WTI CRUDE"),
    ("BTC-USD", "BITCOIN"),
]
SECTORS = [
    ("XLK", "Technology"), ("XLC", "Communication"), ("XLY", "Discretionary"),
    ("XLF", "Financials"), ("XLV", "Health Care"), ("XLI", "Industrials"),
    ("XLP", "Staples"), ("XLE", "Energy"), ("XLB", "Materials"),
    ("XLU", "Utilities"), ("XLRE", "Real Estate"),
]
NAMES = {"^GSPC": "S&P 500 INDEX", "NVDA": "NVIDIA Corp", "TSLA": "Tesla Inc",
         "IREN": "IREN Ltd", "GOOGL": "Alphabet Inc (Google)"}
ALIASES = {"SPX": "^GSPC", "SPY500": "^GSPC", "SP500": "^GSPC", "INX": "^GSPC",
           "DOW": "^DJI", "NDX": "^IXIC", "NASDAQ": "^IXIC", "VIX": "^VIX",
           "IRON": "IREN", "GOOGLE": "GOOGL", "NVIDIA": "NVDA", "TESLA": "TSLA",
           "BTC": "BTC-USD", "GOLD": "GC=F", "OIL": "CL=F"}
CACHE_SECONDS = 300

# ---------------------------------------------------------------- helpers
# On Render's free plan the app gets 512 MB of memory and is restarted (502 errors) if it goes over.
# There we use fewer download threads, prune the cache, and free memory when usage gets high.
ON_RENDER = bool(os.environ.get("RENDER"))
DL_THREADS = 8 if ON_RENDER else True
MEM_SOFT_MB = 380      # above this, drop cached data and hand freed memory back to the system
CACHE_MAX = 250        # most cache entries kept at once

_cache: dict[str, tuple] = {}  # key -> (saved_at, value, is_demo, ttl)
_cache_lock = threading.Lock()

try:  # glibc: fewer malloc arenas means far less memory held by idle download threads
    import ctypes
    _libc = ctypes.CDLL("libc.so.6")
    _libc.mallopt(-8, 2)  # M_ARENA_MAX = 2
except Exception:  # noqa: BLE001  (not Linux/glibc, e.g. a Mac)
    _libc = None


def rss_mb() -> float:
    """Memory this process is using, in MB (0 where it can't be read)."""
    try:
        with open("/proc/self/statm") as f:
            return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1e6
    except Exception:  # noqa: BLE001
        return 0.0


def free_memory(force: bool = False):
    """Drop expired cache entries (all but the newest few if memory is high) and return memory to the OS."""
    import gc
    now = time.time()
    with _cache_lock:
        for k in [k for k, v in _cache.items() if now - v[0] > v[3]]:
            _cache.pop(k, None)
        high = force or rss_mb() > MEM_SOFT_MB
        if high or len(_cache) > CACHE_MAX:
            keep = 40 if high else CACHE_MAX
            for k in sorted(_cache, key=lambda k: _cache[k][0])[:max(0, len(_cache) - keep)]:
                _cache.pop(k, None)
    gc.collect()
    if _libc is not None:
        try:
            _libc.malloc_trim(0)
        except Exception:  # noqa: BLE001
            pass
    if high:
        print(f"[memory] trimmed cache, now {rss_mb():.0f} MB, {len(_cache)} entries")


def _memory_watch():
    while True:
        time.sleep(30)
        try:
            free_memory()
        except Exception as e:  # noqa: BLE001
            print("[memory]", e)


threading.Thread(target=_memory_watch, daemon=True).start()


def cached(key, fn, ttl=CACHE_SECONDS):
    now = time.time()
    hit = _cache.get(key)
    if hit and now - hit[0] < ttl and not (hit[2] and not os.environ.get("AMBERLINE_DEMO")):
        return hit[1]
    if hit and hit[2] and now - hit[0] < min(ttl, 30) and not os.environ.get("AMBERLINE_DEMO"):
        return hit[1]  # simulated fallback: retry live data after 30 s instead of keeping it 5 min
    if ON_RENDER and rss_mb() > MEM_SOFT_MB:
        free_memory()
    val = fn()
    demo = (isinstance(val, dict) and val.get("demo") is True) or (isinstance(val, tuple) and len(val) == 2 and val[1] is True)
    with _cache_lock:
        _cache[key] = (now, val, demo, ttl)
    return val


def norm(sym: str) -> str:
    s = sym.strip().upper()
    if s in ALIASES:
        return ALIASES[s]
    import fx as _fx
    return _fx.fx_symbol(s) or s


def clean(x):
    """Make numbers JSON-safe."""
    if x is None:
        return None
    try:
        f = float(x)
    except (TypeError, ValueError):
        return x
    return None if math.isnan(f) or math.isinf(f) else round(f, 4)


_DEMO_BASE = {"^GSPC": 6000, "^DJI": 44000, "^IXIC": 19500, "^RUT": 2300, "^VIX": 16,
              "^TNX": 4.3, "^FTSE": 8500, "^GDAXI": 21000, "^N225": 40000, "^HSI": 21000,
              "GC=F": 2900, "CL=F": 70, "BTC-USD": 95000, "NVDA": 150, "TSLA": 380,
              "IREN": 14, "GOOGL": 190}
_DEMO_VOL = {"^VIX": 0.9, "IREN": 0.95, "TSLA": 0.6, "NVDA": 0.5, "BTC-USD": 0.55}


def demo_history(sym: str, keep: int = 1260) -> pd.DataFrame:
    """Synthetic but realistic-looking prices, used only when live data is unavailable."""
    full = 2520  # build one long series and trim it, so every panel agrees
    rng = np.random.default_rng(zlib.crc32(sym.encode()))
    vol = _DEMO_VOL.get(sym, 0.08 if sym.endswith("=X") or sym == "DX-Y.NYB" else 0.22) / math.sqrt(252)
    drift = 0.10 / 252
    rets = rng.normal(drift, vol, full)
    path = np.exp(np.cumsum(rets))
    end = _DEMO_BASE.get(sym, 100)
    close = end * path / path[-1]
    days = full
    idx = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=days)
    opn = np.r_[close[0], close[:-1]] * (1 + rng.normal(0, vol / 4, days))
    high = np.maximum(opn, close) * (1 + np.abs(rng.normal(0, vol / 2, days)))
    low = np.minimum(opn, close) * (1 - np.abs(rng.normal(0, vol / 2, days)))
    volm = rng.integers(1_000_000, 50_000_000, days)
    df = pd.DataFrame({"Open": opn, "High": high, "Low": low,
                       "Close": close, "Volume": volm}, index=idx)
    return df.iloc[-keep:]


YF_LOCK = threading.Lock()
LIVE_SECONDS = 30  # how often the latest price of each symbol is re-checked
LIVE_MAX = 60      # lists bigger than this (the S&P 500 scan) use daily bars only


def live_quote(sym: str) -> dict | None:
    """Latest price and previous close straight from Yahoo's chart feed (same source as finance.yahoo.com)."""
    def load():
        try:
            t = yf.Ticker(sym)
            t.history(period="1d", interval="1m", prepost=False, auto_adjust=False)
            md = t.get_history_metadata() or {}
            px, prev, ts = md.get("regularMarketPrice"), md.get("chartPreviousClose") or md.get("previousClose"), md.get("regularMarketTime")
            if not px or not ts:
                return None
            tz = md.get("exchangeTimezoneName") or "America/New_York"
            day = pd.Timestamp(ts, unit="s", tz="UTC").tz_convert(tz).tz_localize(None).normalize()
            return {"price": float(px), "prev": float(prev) if prev else None, "time": int(ts), "day": day,
                    "high": md.get("regularMarketDayHigh"), "low": md.get("regularMarketDayLow"),
                    "volume": md.get("regularMarketVolume")}
        except Exception as e:  # noqa: BLE001
            print("[live]", sym, e)
            return None
    return cached(f"live:{sym}", load, ttl=LIVE_SECONDS)


def live_quotes(symbols: list[str]) -> dict[str, dict]:
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=16) as ex:
        res = dict(zip(symbols, ex.map(live_quote, symbols)))
    return {k: v for k, v in res.items() if v}


def apply_live(df: pd.DataFrame, lq: dict | None) -> pd.DataFrame:
    """Put the latest live price into the daily bars: update today's bar, or add it if Yahoo's daily
    series hasn't caught up yet (which is what made a day's change look wrong)."""
    if not lq or df is None or not len(df):
        return df
    df = df.copy()
    last_day = pd.Timestamp(df.index[-1]).tz_localize(None).normalize() if getattr(df.index, "tz", None) else pd.Timestamp(df.index[-1]).normalize()
    px = lq["price"]
    if lq["day"] == last_day:
        i = df.index[-1]
        df.loc[i, "Close"] = px
        if lq.get("high"):
            df.loc[i, "High"] = max(float(lq["high"]), px)
        if lq.get("low"):
            df.loc[i, "Low"] = min(float(lq["low"]), px)
        if lq.get("volume"):
            df.loc[i, "Volume"] = float(lq["volume"])
    elif lq["day"] > last_day:
        prev = float(df["Close"].iloc[-1])
        row = pd.DataFrame({"Open": [lq["prev"] or prev], "High": [max(px, float(lq.get("high") or px))],
                            "Low": [min(px, float(lq.get("low") or px))], "Close": [px],
                            "Volume": [float(lq.get("volume") or 0)]}, index=[lq["day"]])
        df = pd.concat([df, row[[c for c in df.columns if c in row.columns]]])
    return df


def fetch_many(symbols: list[str], period: str = "2y") -> tuple[dict[str, pd.DataFrame], bool]:
    """Daily history for many symbols with the latest live price folded in. Returns ({sym: df}, is_demo).
    Daily bars are downloaded at most every 5 minutes; live prices are re-checked every 30 seconds."""
    if len(symbols) > LIVE_MAX:
        return _fetch_daily(symbols, period)
    data, demo = cached(f"daily:{period}:{','.join(symbols)}", lambda: _fetch_daily(symbols, period), ttl=CACHE_SECONDS)
    if demo:
        return data, demo
    live = live_quotes(list(data))
    return {s: apply_live(df, live.get(s)) for s, df in data.items()}, False


def _fetch_daily(symbols: list[str], period: str = "2y", _retry: bool = False) -> tuple[dict[str, pd.DataFrame], bool]:
    """Download daily history for many symbols. Returns ({sym: df}, is_demo)."""
    out: dict[str, pd.DataFrame] = {}
    if os.environ.get("AMBERLINE_DEMO"):  # force simulated data (for testing without a network)
        symbols_live = []
    else:
        symbols_live = symbols
    try:
        if not symbols_live:
            raise RuntimeError("demo mode")
        # yfinance's download() keeps shared state, so two at once can wipe each other's results.
        # Downloads take turns; big lists go in chunks so other screens aren't kept waiting.
        step = 50 if ON_RENDER else 100
        for k in range(0, len(symbols), step):
            chunk = symbols[k:k + step]
            with YF_LOCK:
                raw = yf.download(chunk, period=period, interval="1d", auto_adjust=True,
                                  group_by="ticker", progress=False, threads=DL_THREADS, timeout=20)
            for s in chunk:
                try:
                    df = raw[s] if isinstance(raw.columns, pd.MultiIndex) else raw
                    df = df.dropna(subset=["Close"])
                    if len(df):
                        out[s] = df
                except KeyError:
                    pass
    except Exception as e:  # network or Yahoo hiccup
        print("[data] download failed:", e)
    if out:
        return out, False
    if symbols_live and not _retry:  # Yahoo sometimes returns nothing when hit by several requests at once
        time.sleep(2)
        return _fetch_daily(symbols, period, _retry=True)
    days = {"1y": 260, "2y": 520, "5y": 1260, "10y": 2520, "max": 2520}.get(period, 520)
    return {s: demo_history(s, days) for s in symbols}, True


def history(sym: str, period: str = "5y") -> tuple[pd.DataFrame, bool]:
    def load():
        data, demo = fetch_many([sym], period)
        if sym not in data:
            raise HTTPException(404, f"No data for {sym}")
        return data[sym], demo
    return cached(f"hist:{sym}:{period}", load, ttl=LIVE_SECONDS)


def pct(a, b):
    return None if b in (0, None) or a is None else (a / b - 1) * 100


def ret_since(close: pd.Series, days: int):
    if len(close) <= days:
        return None
    return pct(close.iloc[-1], close.iloc[-1 - days])


def ytd(close: pd.Series):
    this_year = close[close.index.year == close.index[-1].year]
    prev = close[close.index < this_year.index[0]]
    base = prev.iloc[-1] if len(prev) else this_year.iloc[0]
    return pct(close.iloc[-1], base)


def stats_for(df: pd.DataFrame) -> dict:
    c = df["Close"]
    r = c.pct_change().dropna()
    last_year = c.iloc[-252:]
    peak = c.cummax()
    dd = c / peak - 1
    sma50 = c.rolling(50).mean().iloc[-1]
    sma200 = c.rolling(200).mean().iloc[-1]
    return {k: clean(v) for k, v in {
        "last": c.iloc[-1],
        "chg": c.iloc[-1] - c.iloc[-2] if len(c) > 1 else None,
        "chg_pct": ret_since(c, 1),
        "ret_1w": ret_since(c, 5), "ret_1m": ret_since(c, 21), "ret_3m": ret_since(c, 63),
        "ret_6m": ret_since(c, 126), "ret_ytd": ytd(c), "ret_1y": ret_since(c, 252),
        "ret_3y": ret_since(c, 756),
        "vol_1y": r.iloc[-252:].std() * math.sqrt(252) * 100,
        "vol_1m": r.iloc[-21:].std() * math.sqrt(252) * 100,
        "max_dd": dd.min() * 100,
        "max_dd_1y": (last_year / last_year.cummax() - 1).min() * 100,
        "cur_dd": dd.iloc[-1] * 100,
        "hi_52w": last_year.max(), "lo_52w": last_year.min(),
        "sma50": sma50, "sma200": sma200,
        "vs_sma50": pct(c.iloc[-1], sma50), "vs_sma200": pct(c.iloc[-1], sma200),
        "sharpe_1y": (r.iloc[-252:].mean() / r.iloc[-252:].std()) * math.sqrt(252) if r.iloc[-252:].std() else None,
        "avg_vol_3m": df["Volume"].iloc[-63:].mean() if "Volume" in df else None,
    }.items()}


def trend_label(s: dict) -> str:
    last, a, b = s.get("last"), s.get("sma50"), s.get("sma200")
    if None in (last, a, b):
        return "N/A"
    if last > a > b:
        return "STRONG UPTREND"
    if last > b and a > b:
        return "UPTREND, PULLING BACK" if last < a else "UPTREND"
    if last < a < b:
        return "DOWNTREND"
    if last > b:
        return "RECOVERING"
    return "WEAK / BELOW 200D"


def cross_info(c: pd.Series, fast=50, slow=200):
    f, s = c.rolling(fast).mean(), c.rolling(slow).mean()
    state = (f > s).astype(int)
    flips = state.diff().fillna(0)
    flips = flips[flips != 0]
    if not len(flips):
        return None
    d = flips.index[-1]
    return {"type": "GOLDEN CROSS" if flips.iloc[-1] > 0 else "DEATH CROSS",
            "date": d.strftime("%Y-%m-%d")}


# ---------------------------------------------------------------- API
@app.get("/api/market")
def market():
    def load():
        syms = [s for s, _ in INDICES] + [s for s, _ in SECTORS]
        data, demo = fetch_many(syms, "2y")
        idx = []
        for s, name in INDICES:
            if s in data:
                st = stats_for(data[s])
                spark = [clean(v) for v in data[s]["Close"].iloc[-30:]]
                idx.append({"sym": s, "name": name, **st, "spark": spark})
        sec = []
        for s, name in SECTORS:
            if s in data:
                st = stats_for(data[s])
                sec.append({"sym": s, "name": name, "chg_pct": st["chg_pct"], "ret_1m": st["ret_1m"],
                            "ret_ytd": st["ret_ytd"], "ret_1y": st["ret_1y"],
                            "above50": (st["vs_sma50"] or 0) > 0, "above200": (st["vs_sma200"] or 0) > 0})
        spx = data.get("^GSPC")
        summary = None
        if spx is not None:
            st = stats_for(spx)
            n = len(sec) or 1
            summary = {
                **st, "trend": trend_label(st), "cross": cross_info(spx["Close"]),
                "breadth50": sum(x["above50"] for x in sec) / n * 100,
                "breadth200": sum(x["above200"] for x in sec) / n * 100,
                "sectors_up_today": sum((x["chg_pct"] or 0) > 0 for x in sec),
                "sectors_total": len(sec),
                "vix": next((i["last"] for i in idx if i["sym"] == "^VIX"), None),
            }
        return {"demo": demo, "indices": idx, "sectors": sec, "spx": summary,
                "as_of": time.strftime("%Y-%m-%d %H:%M")}
    return cached("market", load, ttl=LIVE_SECONDS)


@app.get("/api/watchlist")
def watchlist(syms: str = ""):
    extra = [norm(x) for x in syms.split(",") if x.strip()][:10]
    lst = WATCHLIST + [x for x in dict.fromkeys(extra) if x not in WATCHLIST]

    def load():
        data, demo = fetch_many(lst, "2y")
        rows = []
        for s in lst:
            if s in data:
                st = stats_for(data[s])
                info = (_cache.get(f"info:{s}") or (0, {}))[1] or {}
                rows.append({"sym": s, "name": NAMES.get(s) or info.get("name") or s, "last": st["last"], "chg": st["chg"],
                             "chg_pct": st["chg_pct"], "ret_ytd": st["ret_ytd"], "trend": trend_label(st),
                             "spark": [clean(v) for v in data[s]["Close"].iloc[-30:]]})
        return {"demo": demo, "rows": rows}
    return cached("watchlist:" + ",".join(lst), load, ttl=LIVE_SECONDS)


def demo_intraday(daily: pd.DataFrame, days: int, step_min: int) -> pd.DataFrame:
    """Simulated intraday bars that end at each demo day's close (used only without a live feed)."""
    rows, idx = [], []
    per_day = 390 // step_min
    for k in range(days, 0, -1):
        day, prev = daily.index[-k], daily["Close"].iloc[-k - 1]
        close = daily["Close"].iloc[-k]
        rng = np.random.default_rng(zlib.crc32(f"{day}{close}".encode()))
        walk = np.cumsum(rng.normal(0, abs(close) * 0.0015, per_day))
        path = prev + walk - np.linspace(0, 1, per_day) * (walk[-1] - (close - prev))
        start = pd.Timestamp(day.date()) + pd.Timedelta(hours=9, minutes=30)
        for i, px in enumerate(path):
            o = path[i - 1] if i else prev
            rows.append({"Open": o, "High": max(o, px) * 1.0005, "Low": min(o, px) * 0.9995, "Close": px,
                         "Volume": float(rng.integers(50_000, 2_000_000))})
            idx.append(start + pd.Timedelta(minutes=step_min * i))
    return pd.DataFrame(rows, index=pd.DatetimeIndex(idx))


def intraday(sym: str, period: str, daily: pd.DataFrame, demo: bool) -> pd.DataFrame:
    interval, days, step = ("5m", 1, 5) if period == "1d" else ("30m", 5, 30)

    def load():
        if not demo:
            try:
                with YF_LOCK:
                    raw = yf.download(sym, period=f"{days}d", interval=interval, auto_adjust=True, prepost=False,
                                      progress=False, multi_level_index=False)
                raw = raw.dropna(subset=["Close"])
                if len(raw):
                    return raw
            except Exception as e:
                print("[intraday]", sym, e)
        return demo_intraday(daily, days, step)
    return cached(f"intra:{sym}:{period}", load, ttl=60)


@app.get("/api/quote/{sym}")
def quote(sym: str, period: str = "1y"):
    sym = norm(sym)
    df, demo = history(sym, "10y")
    c = df["Close"]
    st = stats_for(df)
    today = {"last": st["last"], "chg": st["chg"], "pct": st["chg_pct"],
             "prev": clean(c.iloc[-2]) if len(c) > 1 else None}
    is_intra = period in ("1d", "5d")
    prev_close = None
    if is_intra:
        out = intraday(sym, period, df, demo)
        first_day = out.index[0].date()
        before = c[[d.date() < first_day for d in c.index]]
        prev_close = clean(before.iloc[-1]) if len(before) else None
        lab = "%H:%M" if period == "1d" else "%m-%d %H:%M"
        bars = [{"t": d.strftime("%Y-%m-%d %H:%M"), "lab": d.strftime(lab), "o": clean(r.Open), "h": clean(r.High),
                 "l": clean(r.Low), "c": clean(r.Close), "v": clean(r.Volume), "s50": None, "s200": None}
                for d, r in out.iterrows()]
        if period == "1d" and prev_close and bars:
            last = st["last"] if not demo and st.get("last") else bars[-1]["c"]  # live price beats the 5-min bar
            today = {"last": last, "chg": clean(last - prev_close), "pct": clean(pct(last, prev_close)),
                     "prev": prev_close}
    else:
        out = df.copy()
        out["SMA50"] = c.rolling(50).mean()
        out["SMA200"] = c.rolling(200).mean()
        n = {"1m": 21, "3m": 63, "6m": 126, "1y": 252, "2y": 504, "5y": 1260, "10y": 99999}.get(period, 252)
        out = out.iloc[-n:]
        bars = [{"t": d.strftime("%Y-%m-%d"), "o": clean(r.Open), "h": clean(r.High), "l": clean(r.Low),
                 "c": clean(r.Close), "v": clean(r.Volume), "s50": clean(r.SMA50), "s200": clean(r.SMA200)}
                for d, r in out.iterrows()]
    info = {}
    if not demo:
        def load_info():
            try:
                fi = yf.Ticker(sym).info or {}
                return {"name": fi.get("longName") or fi.get("shortName"), "sector": fi.get("sector"),
                        "industry": fi.get("industry"), "mcap": fi.get("marketCap"),
                        "pe": fi.get("trailingPE"), "fpe": fi.get("forwardPE"), "beta": fi.get("beta"),
                        "currency": fi.get("currency")}
            except Exception as e:
                print("[info]", sym, e)
                return {}
        info = cached(f"info:{sym}", load_info)
    info = {k: clean(v) if isinstance(v, (int, float)) else v for k, v in info.items()}
    info["name"] = info.get("name") or NAMES.get(sym, sym)
    lq = None if demo else live_quote(sym)
    return {"sym": sym, "demo": demo, "bars": bars, "stats": st, "trend": trend_label(st),
            "live_time": lq["time"] if lq else None,
            "period": period, "intraday": is_intra, "prev_close": prev_close, "today": today,
            "cross": cross_info(c), "info": info}


@app.get("/api/news/{sym}")
def news(sym: str):
    sym = norm(sym)

    def load():
        items = []
        try:
            for a in yf.Ticker(sym).get_news(count=15):
                c = a.get("content", a)
                prov = c.get("provider") or {}
                url = (c.get("clickThroughUrl") or {}).get("url") or (c.get("canonicalUrl") or {}).get("url") \
                    or c.get("link")
                items.append({"title": c.get("title"),
                              "source": prov.get("displayName") if isinstance(prov, dict) else c.get("publisher"),
                              "time": c.get("pubDate") or c.get("displayTime"), "url": url})
        except Exception as e:
            print("[news]", sym, e)
        return {"sym": sym, "items": [i for i in items if i["title"]]}
    return cached(f"news:{sym}", load)


@app.get("/api/backtest/{sym}")
def backtest(sym: str, fast: int = 50, slow: int = 200, years: int = 5):
    """Moving-average crossover: hold the stock while the fast MA is above the slow MA, else cash."""
    sym = norm(sym)
    if not (2 <= fast < slow <= 400):
        raise HTTPException(400, "Need 2 <= fast < slow <= 400")
    df, demo = history(sym, "10y")
    c = df["Close"]
    f, s = c.rolling(fast).mean(), c.rolling(slow).mean()
    signal = (f > s).astype(float).shift(1)  # trade on the next day, no look-ahead
    start = max(slow, len(c) - years * 252)
    c, signal = c.iloc[start:], signal.iloc[start:]
    r = c.pct_change().fillna(0)
    strat = r * signal
    eq_s, eq_b = (1 + strat).cumprod(), (1 + r).cumprod()

    def metrics(eq, rets):
        yrs = len(rets) / 252
        dd = (eq / eq.cummax() - 1).min()
        sd = rets.std()
        return {"total": clean((eq.iloc[-1] - 1) * 100),
                "cagr": clean((eq.iloc[-1] ** (1 / yrs) - 1) * 100) if yrs > 0 else None,
                "sharpe": clean(rets.mean() / sd * math.sqrt(252)) if sd else None,
                "max_dd": clean(dd * 100), "vol": clean(sd * math.sqrt(252) * 100)}

    # trades
    pos = signal.fillna(0)
    entries = pos.diff().fillna(pos.iloc[0])
    trades, entry_px = [], None
    for d, e in entries.items():
        if e > 0:
            entry_px = (d, c[d])
        elif e < 0 and entry_px:
            trades.append({"in": entry_px[0].strftime("%Y-%m-%d"), "out": d.strftime("%Y-%m-%d"),
                           "ret": clean(pct(c[d], entry_px[1]))})
            entry_px = None
    if entry_px:
        trades.append({"in": entry_px[0].strftime("%Y-%m-%d"), "out": "OPEN",
                       "ret": clean(pct(c.iloc[-1], entry_px[1]))})
    wins = [t for t in trades if (t["ret"] or 0) > 0]
    step = max(1, len(c) // 400)
    curve = [{"t": d.strftime("%Y-%m-%d"), "s": clean(eq_s[d]), "b": clean(eq_b[d])}
             for d in c.index[::step]]
    return {"sym": sym, "demo": demo, "fast": fast, "slow": slow,
            "start": c.index[0].strftime("%Y-%m-%d"), "end": c.index[-1].strftime("%Y-%m-%d"),
            "strategy": metrics(eq_s, strat), "buyhold": metrics(eq_b, r),
            "exposure": clean(pos.mean() * 100), "n_trades": len(trades),
            "win_rate": clean(len(wins) / len(trades) * 100) if trades else None,
            "in_market": bool(pos.iloc[-1] > 0), "trades": trades[-8:][::-1], "curve": curve}


import fed  # noqa: E402  (FED / rates & macro screen)
app.include_router(fed.build_router(fetch_many, cached))
import screens  # noqa: E402  (MOST movers + ERN earnings screens)
app.include_router(screens.build_router(fetch_many, cached, history, norm, NAMES, WATCHLIST))
import fx  # noqa: E402  (FX: dollar index, currencies, cross rates)
app.include_router(fx.build_router(fetch_many, cached, _DEMO_BASE))
import news  # noqa: E402  (TOP: market news from several outlets)
app.include_router(news.build_router(fetch_many, cached))
import client  # noqa: E402  (RADAR client news radar + STRESS portfolio stress test)
app.include_router(client.build_router(fetch_many, cached, norm, YF_LOCK))

app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")


@app.api_route("/", methods=["GET", "HEAD"])
def index():
    return FileResponse(HERE / "static" / "index.html")


@app.api_route("/healthz", methods=["GET", "HEAD"])
def healthz():
    """Tiny check for Render and the keep-alive ping: answers instantly, touches no market data."""
    return {"ok": True, "mem_mb": round(rss_mb()), "cache": len(_cache)}


if __name__ == "__main__":
    import os
    import uvicorn
    port = int(os.environ.get("PORT", 8050))
    if not os.environ.get("NO_BROWSER"):
        threading.Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{port}")).start()
    print(f"\n  Amberline Terminal running at http://127.0.0.1:{port}  (press Ctrl+C to stop)\n")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
