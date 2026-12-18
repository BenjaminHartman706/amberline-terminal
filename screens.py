"""MOST (biggest movers) and ERN (earnings) screens.

Data: Yahoo Finance via yfinance. S&P 500 member list: datasets/s-and-p-500-companies on GitHub
(a copy ships in data/sp500.csv). Falls back to labeled DEMO data when the feed can't be reached.
"""
from __future__ import annotations

import io
import math
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import yfinance as yf
from fastapi import APIRouter, HTTPException

HERE = Path(__file__).parent
SP500_URL = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"


def r(x, n=2):
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else round(f, n)


def col(df: pd.DataFrame, *names):
    """Find a column by any of several spellings (Yahoo renames things)."""
    low = {str(c).lower().replace(" ", "").replace("_", ""): c for c in df.columns}
    for n in names:
        k = n.lower().replace(" ", "").replace("_", "")
        if k in low:
            return low[k]
    return None


def sp500_members() -> pd.DataFrame:
    try:
        t = requests.get(SP500_URL, timeout=15).text
        df = pd.read_csv(io.StringIO(t))
        if len(df) > 400:
            df.to_csv(HERE / "data" / "sp500.csv", index=False)
            return df
    except Exception as e:
        print("[sp500 list]", e)
    return pd.read_csv(HERE / "data" / "sp500.csv")


def build_router(fetch_many, cached, history, norm, NAMES, WATCHLIST):
    router = APIRouter()

    # ------------------------------------------------------------ MOST: biggest movers
    def spx_table():
        mem = cached("sp500:members", sp500_members, ttl=86400)
        mem = mem.rename(columns={col(mem, "Symbol"): "sym", col(mem, "Security", "Name"): "name",
                                  col(mem, "GICS Sector", "Sector"): "sector"})
        mem["yf"] = mem["sym"].str.replace(".", "-", regex=False)
        data, demo = fetch_many(list(mem["yf"]), "3mo")
        rows = []
        for _, m in mem.iterrows():
            df = data.get(m["yf"])
            if df is None or len(df) < 3:
                continue
            c, v = df["Close"], df["Volume"] if "Volume" in df else None
            last = c.iloc[-1]
            def ch(n):
                return r((last / c.iloc[-1 - n] - 1) * 100) if len(c) > n else None
            vol = float(v.iloc[-1]) if v is not None else None
            avg = float(v.iloc[-21:-1].mean()) if v is not None and len(v) > 21 else None
            rows.append({"sym": m["yf"], "name": m["name"], "sector": m["sector"], "last": r(last),
                         "chg": r(last - c.iloc[-2]), "d1": ch(1), "d5": ch(5), "m1": ch(21),
                         "vol": vol, "dollar_vol": r(vol * last, 0) if vol else None,
                         "relvol": r(vol / avg) if vol and avg else None,
                         "spark": [r(x) for x in c.iloc[-30:]]})
        return {"rows": rows, "demo": demo, "as_of": str(max(df.index[-1] for df in data.values()).date()) if data else None}

    def us_screen(kind):
        try:
            res = yf.screen(kind, count=50)
            out = []
            for q in res.get("quotes", []):
                px = q.get("regularMarketPrice")
                vol, avg = q.get("regularMarketVolume"), q.get("averageDailyVolume3Month")
                out.append({"sym": q.get("symbol"), "name": q.get("shortName") or q.get("longName") or q.get("symbol"),
                            "sector": q.get("sector") or "", "last": r(px), "chg": r(q.get("regularMarketChange")),
                            "d1": r(q.get("regularMarketChangePercent")), "vol": vol,
                            "dollar_vol": r(vol * px, 0) if vol and px else None,
                            "relvol": r(vol / avg) if vol and avg else None, "mcap": q.get("marketCap")})
            return out
        except Exception as e:
            print("[screen]", kind, e)
            return None

    import threading
    import time as _time
    _spx = {"t": 0.0, "data": None, "started": 0.0, "gen": 0}

    def _scan(gen):
        try:
            res = spx_table()
            _spx["data"], _spx["t"] = res, _time.time()
        except Exception as e:  # noqa: BLE001
            print("[movers] S&P 500 scan failed:", e)
        finally:
            if _spx["gen"] == gen:
                _spx["started"] = 0.0

    def _ensure_scan():
        """Start a background scan unless one is running. A scan stuck for over 2.5 minutes
        (a Yahoo download that never returns) is abandoned and a fresh one started."""
        now = _time.time()
        if _spx["started"] and now - _spx["started"] < 150:
            return
        _spx["gen"] += 1
        _spx["started"] = now
        threading.Thread(target=_scan, args=(_spx["gen"],), daemon=True).start()

    def spx_cached(wait=75):
        """Serve the last S&P 500 scan right away and refresh it in the background when it is over
        5 minutes old. With no scan yet, wait up to `wait` seconds; returns None if it isn't ready."""
        if _spx["data"] is None or _time.time() - _spx["t"] > 300:
            _ensure_scan()
        if _spx["data"] is None:
            deadline = _time.time() + wait
            while _spx["data"] is None and _time.time() < deadline:
                _time.sleep(0.5)
        return _spx["data"]

    @router.get("/api/movers")
    def movers(scope: str = "spx", window: str = "d1", min_pct: float = 0.0, min_price: float = 0.0):
        if window not in ("d1", "d5", "m1"):
            raise HTTPException(400, "window must be d1, d5 or m1")
        if scope in ("us", "us_fallback"):
            g = cached("scr:g", lambda: us_screen("day_gainers"), ttl=60)
            l = cached("scr:l", lambda: us_screen("day_losers"), ttl=60)
            a = cached("scr:a", lambda: us_screen("most_actives"), ttl=60)
            if g is not None or l is not None:
                window = "d1"
                f = lambda rows: [x for x in (rows or []) if abs(x["d1"] or 0) >= min_pct and (x["last"] or 0) >= min_price]
                return {"scope": "us", "window": "d1", "demo": False, "gainers": f(g)[:25], "losers": f(l)[:25],
                        "active": [x for x in (a or []) if (x["last"] or 0) >= min_price][:25], "sectors": [], "breadth": None,
                        "note": "All US stocks (Yahoo screeners: day gainers, day losers, most active). 1-day moves only."}
            if scope == "us_fallback":
                raise HTTPException(503, "Movers data is still loading. Try again in a minute (F9).")
            scope = "spx"  # screener unavailable: fall back
        t = spx_cached()
        if t is None:  # S&P scan still running (slow or stalled download): show all-US movers meanwhile
            if scope != "us_fallback":
                res = movers("us_fallback", "d1", min_pct, min_price)
                if isinstance(res, dict):
                    res["note"] = ("The S&P 500 scan is still loading, so these are all-US movers for now. "
                                   "Press F9 in a minute for the S&P 500 view. " + res.get("note", ""))
                return res
            raise HTTPException(503, "Movers data is still loading. Try again in a minute (F9).")
        rows = [x for x in t["rows"] if x[window] is not None and (x["last"] or 0) >= min_price]
        up = sorted([x for x in rows if x[window] >= min_pct and x[window] > 0], key=lambda x: -x[window])
        dn = sorted([x for x in rows if x[window] <= -min_pct and x[window] < 0], key=lambda x: x[window])
        act = sorted(rows, key=lambda x: -(x["dollar_vol"] or 0))
        sec = {}
        for x in rows:
            sec.setdefault(x["sector"], []).append(x[window])
        sectors = sorted([{"sector": k, "avg": r(np.mean(v)), "n": len(v), "up": sum(1 for z in v if z > 0)}
                          for k, v in sec.items()], key=lambda s: -(s["avg"] or 0))
        return {"scope": "spx", "window": window, "demo": t["demo"], "as_of": t["as_of"],
                "gainers": up[:25], "losers": dn[:25], "active": act[:25], "sectors": sectors,
                "unusual": sorted([x for x in rows if x["relvol"]], key=lambda x: -x["relvol"])[:10],
                "breadth": {"up": sum(1 for x in rows if x[window] > 0), "down": sum(1 for x in rows if x[window] < 0),
                            "total": len(rows), "big_up": sum(1 for x in rows if x[window] >= 5),
                            "big_down": sum(1 for x in rows if x[window] <= -5)},
                "note": "S&P 500 members, computed from daily closes."}

    # ------------------------------------------------------------ ERN: earnings
    def demo_ern(sym):
        rng = np.random.default_rng(zlib.crc32(("ern" + sym).encode()))
        base = {"NVDA": 0.9, "TSLA": 0.5, "GOOGL": 2.4, "IREN": 0.05}.get(sym, 1.5)
        today = date.today()
        hist = []
        for k in range(8, 0, -1):
            d = today - timedelta(days=91 * k - int(rng.integers(0, 10)))
            est = base * (1 - 0.04 * k)
            act = est * (1 + rng.normal(0.04, 0.08))
            hist.append({"date": d.isoformat(), "est": r(est), "act": r(act), "surprise": r((act / est - 1) * 100, 1)})
        nxt = today + timedelta(days=int(rng.integers(20, 75)))
        return {"next": {"date": nxt.isoformat(), "eps_avg": r(base * 1.05), "eps_low": r(base * 0.95), "eps_high": r(base * 1.15),
                         "rev_avg": base * 4e10, "rev_low": base * 3.8e10, "rev_high": base * 4.2e10},
                "hist": hist,
                "estimates": [{"period": p, "label": lbl, "eps": r(base * m), "eps_low": r(base * m * .9), "eps_high": r(base * m * 1.1),
                               "n": 30, "year_ago": r(base * m * .8), "growth": 25.0, "rev": base * 4e10 * m,
                               "rev_growth": 20.0} for p, lbl, m in (("0q", "Current qtr", 1.05), ("+1q", "Next qtr", 1.12),
                                                                      ("0y", "Current FY", 4.2), ("+1y", "Next FY", 5.0))],
                "trend": {"current": r(base * 1.05), "7daysAgo": r(base * 1.04), "30daysAgo": r(base * 1.02),
                          "60daysAgo": r(base), "90daysAgo": r(base * .98)},
                "revisions": {"up7": 3, "up30": 9, "down7": 0, "down30": 2}, "targets": None}

    def live_ern(sym):
        t = yf.Ticker(sym)
        out = {"next": None, "hist": [], "estimates": [], "trend": None, "revisions": None, "targets": None}
        try:
            cal = t.calendar or {}
            ed = cal.get("Earnings Date") or []
            if ed:
                out["next"] = {"date": str(ed[0]), "date_end": str(ed[-1]) if len(ed) > 1 else None,
                               "eps_avg": r(cal.get("Earnings Average"), 3), "eps_low": r(cal.get("Earnings Low"), 3),
                               "eps_high": r(cal.get("Earnings High"), 3), "rev_avg": cal.get("Revenue Average"),
                               "rev_low": cal.get("Revenue Low"), "rev_high": cal.get("Revenue High")}
        except Exception as e:
            print("[ern cal]", sym, e)
        try:  # earnings dates incl. time of day, plus history
            ed = t.get_earnings_dates(limit=16)
            if ed is not None and len(ed):
                ce, ca, cs = col(ed, "EPS Estimate"), col(ed, "Reported EPS"), col(ed, "Surprise(%)", "Surprise (%)")
                now = pd.Timestamp.now(tz=ed.index.tz)
                fut = ed[ed.index > now]
                if len(fut) and out["next"] is not None:
                    d = fut.index[-1]
                    out["next"]["time"] = d.strftime("%H:%M %Z")
                    out["next"]["timing"] = "Before open" if d.hour < 12 else "After close"
                past = ed[(ed.index <= now) & ed[ca].notna()] if ca else ed.iloc[0:0]
                for d, row in past.iloc[:8][::-1].iterrows():
                    out["hist"].append({"date": d.strftime("%Y-%m-%d"), "est": r(row[ce], 3) if ce else None,
                                        "act": r(row[ca], 3), "surprise": r(row[cs], 1) if cs else None,
                                        "amc": d.hour >= 12})
        except Exception as e:
            print("[ern dates]", sym, e)
        if not out["hist"]:
            try:
                eh = t.earnings_history
                if eh is not None and len(eh):
                    for d, row in eh.iterrows():
                        out["hist"].append({"date": str(pd.Timestamp(d).date()), "est": r(row.get("epsEstimate"), 3),
                                            "act": r(row.get("epsActual"), 3),
                                            "surprise": r((row.get("surprisePercent") or 0) * 100, 1)})
            except Exception as e:
                print("[ern hist]", sym, e)
        try:
            ee, re_ = t.earnings_estimate, t.revenue_estimate
            labels = {"0q": "Current qtr", "+1q": "Next qtr", "0y": "Current FY", "+1y": "Next FY"}
            for p, lbl in labels.items():
                if ee is None or p not in ee.index:
                    continue
                e = ee.loc[p]
                rv = re_.loc[p] if re_ is not None and p in re_.index else {}
                out["estimates"].append({"period": p, "label": lbl, "eps": r(e.get("avg"), 3), "eps_low": r(e.get("low"), 3),
                                         "eps_high": r(e.get("high"), 3), "n": r(e.get("numberOfAnalysts"), 0),
                                         "year_ago": r(e.get("yearAgoEps"), 3), "growth": r((e.get("growth") or 0) * 100, 1),
                                         "rev": r(rv.get("avg"), 0) if len(rv) else None,
                                         "rev_growth": r((rv.get("growth") or 0) * 100, 1) if len(rv) else None})
        except Exception as e:
            print("[ern est]", sym, e)
        try:
            tr = t.eps_trend
            if tr is not None and "0q" in tr.index:
                out["trend"] = {k: r(v, 3) for k, v in tr.loc["0q"].items() if k in
                                ("current", "7daysAgo", "30daysAgo", "60daysAgo", "90daysAgo")}
            rv = t.eps_revisions
            if rv is not None and "0q" in rv.index:
                x = rv.loc["0q"]
                out["revisions"] = {"up7": r(x.get("upLast7days"), 0), "up30": r(x.get("upLast30days"), 0),
                                    "down7": r(x.get("downLast7Days", x.get("downLast7days")), 0),
                                    "down30": r(x.get("downLast30days"), 0)}
        except Exception as e:
            print("[ern trend]", sym, e)
        try:
            pt = t.analyst_price_targets or {}
            if pt:
                out["targets"] = {k: r(v) for k, v in pt.items()}
        except Exception as e:
            print("[ern targets]", sym, e)
        return out

    @router.get("/api/earnings/{sym}")
    def earnings(sym: str):
        sym = norm(sym)
        if sym.startswith("^"):
            raise HTTPException(400, "Indexes don't report earnings. Try a stock, e.g. ERN NVDA.")
        df, demo = history(sym, "10y")
        e = cached(f"ern:{sym}", (lambda: demo_ern(sym)) if demo else (lambda: live_ern(sym)), ttl=3600)
        c = df["Close"]
        # price reaction: close before the report -> close after it
        for h in e["hist"]:
            d = pd.Timestamp(h["date"])
            before = c[c.index < d] if not h.get("amc") else c[c.index <= d]
            after = c[c.index > d] if h.get("amc") else c[c.index >= d]
            if len(before) and len(after):
                h["move"] = r((after.iloc[0] / before.iloc[-1] - 1) * 100, 1)
        moves = [abs(h["move"]) for h in e["hist"] if h.get("move") is not None]
        surp = [h["surprise"] for h in e["hist"] if h.get("surprise") is not None]
        beats = [s for s in surp if s > 0]
        nxt = e.get("next")
        days = (date.fromisoformat(nxt["date"][:10]) - date.today()).days if nxt else None
        return {"sym": sym, "name": NAMES.get(sym, sym), "demo": demo, **e, "days_to": days,
                "summary": {"beat_rate": r(len(beats) / len(surp) * 100, 0) if surp else None,
                            "avg_surprise": r(np.mean(surp), 1) if surp else None,
                            "avg_abs_move": r(np.mean(moves), 1) if moves else None, "n": len(surp)}}

    @router.get("/api/earnings-calendar")
    def ern_calendar(days: int = 14, syms: str = ""):
        def load():
            start, end = date.today(), date.today() + timedelta(days=days)
            mkt, demo = [], False
            try:
                df = yf.Calendars(start=start, end=end).get_earnings_calendar(market_cap=1e9, filter_most_active=False, limit=100)
                if df is not None and len(df):
                    cd, cn, cm = col(df, "Event Start Date"), col(df, "Company"), col(df, "Marketcap")
                    ce, ct = col(df, "EPS Estimate"), col(df, "Timing", "Event Start Date Type", "Startdatetimetype")
                    for s, row in df.iterrows():
                        d = pd.Timestamp(row[cd]) if cd else None
                        mkt.append({"sym": s, "name": row[cn] if cn else s, "date": d.strftime("%Y-%m-%d") if d is not None else None,
                                    "timing": str(row[ct]) if ct and pd.notna(row[ct]) else None,
                                    "eps": r(row[ce], 3) if ce else None, "mcap": r(row[cm], 0) if cm else None})
            except Exception as e:
                print("[ern calendar]", e)
            if not mkt:
                demo = True
                rng = np.random.default_rng(7)
                pool = [("ORCL", "Oracle"), ("ADBE", "Adobe"), ("MU", "Micron"), ("FDX", "FedEx"), ("NKE", "Nike"),
                        ("GIS", "General Mills"), ("ACN", "Accenture"), ("CCL", "Carnival"), ("KMX", "CarMax"),
                        ("PAYX", "Paychex"), ("LEN", "Lennar"), ("DRI", "Darden"), ("CTAS", "Cintas"), ("WGO", "Winnebago")]
                for i, (s, n) in enumerate(pool):
                    d = start + timedelta(days=int(rng.integers(0, days)))
                    mkt.append({"sym": s, "name": n, "date": d.isoformat(), "timing": ["BMO", "AMC"][i % 2],
                                "eps": r(rng.uniform(0.3, 4)), "mcap": float(rng.uniform(5e9, 3e11))})
            mkt = [m for m in mkt if m["date"]]
            mkt.sort(key=lambda m: (m["date"], -(m["mcap"] or 0)))
            return {"days": days, "demo": demo, "market": mkt}
        out = dict(cached(f"erncal:{days}", load, ttl=3600))
        wl = []
        for s in list(dict.fromkeys(norm(x) for x in syms.split(",") if x.strip()))[:8]:
            if s.startswith("^") or s.endswith("=X") or s.endswith(".NYB"):
                continue
            try:
                e = earnings(s)
                n = e.get("next") or {}
                wl.append({"sym": s, "name": e["name"], "date": n.get("date"), "timing": n.get("timing"),
                           "days_to": e.get("days_to"), "eps": n.get("eps_avg"), "rev": n.get("rev_avg"),
                           "beat_rate": e["summary"]["beat_rate"], "avg_abs_move": e["summary"]["avg_abs_move"]})
            except Exception as ex:
                print("[ern wl]", s, ex)
        out["watchlist"] = sorted(wl, key=lambda w: w["date"] or "9999")
        return out

    def warm():  # pre-load the S&P 500 scan in the background so MOST opens fast
        import os
        import time
        time.sleep(90 if os.environ.get("RENDER") else 3)  # let the first visitor's page load first
        try:
            spx_cached()
        except Exception as e:
            print("[warm movers]", e)
    import threading
    threading.Thread(target=warm, daemon=True).start()

    return router
