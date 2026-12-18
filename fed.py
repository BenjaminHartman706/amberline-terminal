"""FED screen: policy rate, Treasury curve, market-implied path, Fed projections, macro data, rate impact, news.

Data: FRED (St. Louis Fed) public CSV downloads, no API key; Fed press releases RSS; Yahoo Finance.
If FRED can't be reached, the screen falls back to clearly labeled DEMO data.
"""
from __future__ import annotations

import io
import math
import zlib
import threading
import xml.etree.ElementTree as ET
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import numpy as np
import pandas as pd
import requests
import yfinance as yf
from fastapi import APIRouter

FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv"
FED_RSS = "https://www.federalreserve.gov/feeds/press_monetary.xml"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh) amberline-terminal"}

# 2027 FOMC calendar (federalreserve.gov, tentative). * = new projections (SEP / dot plot)
FOMC = [("2026-12-09", True), ("2027-01-27", False), ("2027-03-17", True), ("2027-04-28", False),
        ("2027-06-09", True), ("2027-07-28", False), ("2027-09-15", True), ("2027-10-27", False),
        ("2027-11-17", True)]

TENORS = [("DGS1MO", "1M", 1 / 12), ("DGS3MO", "3M", 0.25), ("DGS6MO", "6M", 0.5), ("DGS1", "1Y", 1),
          ("DGS2", "2Y", 2), ("DGS5", "5Y", 5), ("DGS10", "10Y", 10), ("DGS30", "30Y", 30)]
MACRO = ["CPIAUCSL", "CPILFESL", "PCEPILFE", "UNRATE", "PAYEMS", "A191RL1Q225SBEA", "T10YIE"]
IMPACT = ["MORTGAGE30US", "DTWEXBGS", "BAMLH0A0HYM2"]
SEP = {"FEDTARMD": "Fed funds rate", "UNRATEMD": "Unemployment rate", "PCECTPIMD": "PCE inflation",
       "JCXFEMD": "Core PCE inflation", "GDPC1MD": "Real GDP growth"}
SEP_LR = {"FEDTARMD": "FEDTARMDLR", "UNRATEMD": "UNRATEMDLR", "PCECTPIMD": "PCECTPIMDLR", "GDPC1MD": "GDPC1MDLR"}
POLICY = ["DFEDTARU", "DFEDTARL", "EFFR"]
SENSITIVE = [("TLT", "Long Treasuries (20Y+)"), ("XHB", "Homebuilders"), ("XLRE", "Real estate"),
             ("XLU", "Utilities"), ("KRE", "Regional banks"), ("XLF", "Financials"),
             ("QQQ", "Nasdaq 100 (growth tech)"), ("GLD", "Gold")]

ALL = POLICY + [t[0] for t in TENORS] + MACRO + IMPACT + list(SEP) + list(SEP_LR.values())


# ---------------------------------------------------------------- data loading
SNAP_FILE = Path(__file__).parent / "data" / "fred_snapshot.csv"  # saved FRED data, used when FRED can't be reached
_snap: dict[str, pd.Series] = {}
_snap_lock = threading.Lock()


def _load_snap() -> dict[str, pd.Series]:
    if not _snap and SNAP_FILE.exists():
        try:
            df = pd.read_csv(SNAP_FILE, parse_dates=["date"])
            for k, g in df.groupby("series"):
                _snap[k] = pd.Series(g["value"].to_numpy(dtype=float), index=pd.DatetimeIndex(g["date"])).dropna()
        except Exception as e:
            print("[fred snapshot]", type(e).__name__, e)
    return _snap


def snapshot(series: str) -> pd.Series | None:
    """Last saved copy of a FRED series (real data, possibly a few days old)."""
    s = _load_snap().get(series)
    return s if s is not None and len(s) else None


def save_snapshot(got: dict):
    """Save every series downloaded this round into one CSV, so a host that can't reach FRED still has real data."""
    try:
        with _snap_lock:
            snap = dict(_load_snap())
            snap.update({k: v for k, v in got.items() if v is not None})
            rows = [pd.DataFrame({"date": v.index.strftime("%Y-%m-%d"), "series": k, "value": v.to_numpy()})
                    for k, v in sorted(snap.items())]
            SNAP_FILE.parent.mkdir(parents=True, exist_ok=True)
            pd.concat(rows).to_csv(SNAP_FILE, index=False)
            _snap.clear(); _snap.update(snap)
    except Exception as e:
        print("[fred save]", type(e).__name__, e)


def fred(series: str, start: str, timeout: float = 20) -> pd.Series | None:
    try:
        r = requests.get(FRED_CSV, params={"id": series, "cosd": start}, headers=UA, timeout=timeout)
        r.raise_for_status()
        df = pd.read_csv(io.StringIO(r.text))
        s = pd.to_numeric(df.iloc[:, 1], errors="coerce")
        s.index = pd.to_datetime(df.iloc[:, 0])
        s = s.dropna()
        return s if len(s) else None
    except Exception as e:
        print("[fred]", series, type(e).__name__, e)
        return None


def _demo(series: str) -> pd.Series:
    """Simulated data, only used when FRED can't be reached."""
    rng = np.random.default_rng(zlib.crc32(series.encode()))
    today = pd.Timestamp.today().normalize()
    if series in SEP or series in SEP_LR.values():
        base = {"FEDTARMD": 3.4, "UNRATEMD": 4.4, "PCECTPIMD": 2.5, "JCXFEMD": 2.6, "GDPC1MD": 1.8}
        if series in SEP:
            yrs = [today.year + k for k in range(0, 4)]
            vals = [base[series] - 0.2 * k * (1 if series != "GDPC1MD" else -0.3) for k in range(4)]
            return pd.Series(vals, index=pd.to_datetime([f"{y}-01-01" for y in yrs]))
        lr = {"FEDTARMDLR": 3.0, "UNRATEMDLR": 4.2, "PCECTPIMDLR": 2.0, "GDPC1MDLR": 1.8}[series]
        return pd.Series([lr], index=[pd.Timestamp(f"{today.year}-01-01")])
    if series in ("DFEDTARU", "DFEDTARL", "EFFR"):
        idx = pd.bdate_range(end=today, periods=2520)
        path = np.r_[np.full(800, 0.25), np.linspace(0.25, 5.5, 400), np.full(700, 5.5), np.linspace(5.5, 3.75, 620)]
        upper = np.round(path[:len(idx)] * 4) / 4
        if series == "DFEDTARU":
            return pd.Series(upper, idx)
        if series == "DFEDTARL":
            return pd.Series(np.maximum(upper - 0.25, 0), idx)
        return pd.Series(np.maximum(upper - 0.17, 0.05), idx)
    spec = {  # (frequency, level, noise)
        "DGS1MO": ("B", 3.72, .01), "DGS3MO": ("B", 3.66, .01), "DGS6MO": ("B", 3.55, .012), "DGS1": ("B", 3.45, .015),
        "DGS2": ("B", 3.42, .03), "DGS5": ("B", 3.62, .035), "DGS10": ("B", 4.12, .035), "DGS30": ("B", 4.70, .03),
        "CPIAUCSL": ("MS", 330, .0022), "CPILFESL": ("MS", 335, .0024), "PCEPILFE": ("MS", 128, .0022),
        "UNRATE": ("MS", 4.4, .08), "PAYEMS": ("MS", 160000, .0006), "A191RL1Q225SBEA": ("QS", 2.0, 1.2),
        "T10YIE": ("B", 2.3, .02), "MORTGAGE30US": ("W-THU", 6.2, .05), "DTWEXBGS": ("B", 120, .003),
        "BAMLH0A0HYM2": ("B", 3.0, .04)}
    freq, level, noise = spec.get(series, ("B", 1.0, .01))
    n = {"B": 2520, "MS": 120, "QS": 40, "W-THU": 520}[freq]
    idx = pd.date_range(end=today, periods=n, freq=freq)
    if series in ("CPIAUCSL", "CPILFESL", "PCEPILFE", "PAYEMS", "DTWEXBGS"):
        drift = {"CPIAUCSL": .0024, "CPILFESL": .0025, "PCEPILFE": .0023, "PAYEMS": .0009, "DTWEXBGS": 0}[series]
        v = np.exp(np.cumsum(rng.normal(drift, noise, n)))
        return pd.Series(level * v / v[-1], idx)
    if series == "A191RL1Q225SBEA":
        return pd.Series(level + rng.normal(0, noise, n), idx)
    walk = np.cumsum(rng.normal(0, noise, n))
    return pd.Series(level + walk - walk[-1], idx)


SNAP_INFO: dict = {"as_of": None}  # set when the FED screen is showing saved FRED data instead of a live download


def load_all() -> tuple[dict[str, pd.Series], bool]:
    start = (date.today() - timedelta(days=365 * 11)).isoformat()
    SNAP_INFO["as_of"] = None
    # Quick probe first: some cloud hosts can't reach FRED, and waiting out 30 timeouts makes the screen hang.
    probe = fred("DGS10", start, timeout=8)
    if probe is not None:
        with ThreadPoolExecutor(max_workers=8) as ex:
            got = dict(zip(ALL, ex.map(lambda s: probe if s == "DGS10" else fred(s, start), ALL)))
        save_snapshot(got)
        # fill any series that failed from the saved copy
        for k, v in got.items():
            if v is None:
                got[k] = snapshot(k)
    else:
        got = {s: snapshot(s) for s in ALL}
        daily = [got[k] for k in POLICY + [t[0] for t in TENORS] if got.get(k) is not None]
        if daily:
            SNAP_INFO["as_of"] = max(v.index[-1] for v in daily).strftime("%Y-%m-%d")
    if sum(v is not None for v in got.values()) == 0:
        return {s: _demo(s) for s in ALL}, True
    return {k: v for k, v in got.items() if v is not None}, False


# ---------------------------------------------------------------- helpers
def r2(x, n=2):
    if x is None:
        return None
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else round(f, n)


def at_or_before(s: pd.Series, when: pd.Timestamp):
    s2 = s[s.index <= when]
    return s2.iloc[-1] if len(s2) else None


def pts(s: pd.Series, since_days: int, every: str | None = None):
    s = s[s.index >= s.index[-1] - pd.Timedelta(days=since_days)]
    if every:
        s = s.resample(every).last().dropna()
    return [[d.strftime("%Y-%m-%d"), r2(v, 3)] for d, v in s.items()]


def next_meeting():
    today = date.today().isoformat()
    for d, sep in FOMC:
        if d >= today:
            return {"date": d, "sep": sep}
    return None


def build_router(fetch_many, cached):
    router = APIRouter()

    def data():
        return cached("fed:data", load_all, ttl=3600)

    @router.get("/api/fed")
    def fed():
        S, demo = data()
        out = {"demo": demo, "snapshot": SNAP_INFO["as_of"], "next_meeting": next_meeting(), "fomc": [{"date": d, "sep": s} for d, s in FOMC]}

        # ---- policy rate
        if "DFEDTARU" in S:
            up, lo = S["DFEDTARU"], S.get("DFEDTARL")
            changes = up[up.diff().fillna(0) != 0]
            last_change = None
            if len(changes):
                d = changes.index[-1]
                last_change = {"date": d.strftime("%Y-%m-%d"),
                               "bps": r2((changes.iloc[-1] - at_or_before(up, d - pd.Timedelta(days=1))) * 100, 0)}
            yr_ago = at_or_before(up, up.index[-1] - pd.Timedelta(days=365))
            out["policy"] = {
                "upper": r2(up.iloc[-1]), "lower": r2(lo.iloc[-1]) if lo is not None else None,
                "effr": r2(S["EFFR"].iloc[-1]) if "EFFR" in S else None,
                "as_of": up.index[-1].strftime("%Y-%m-%d"), "last_change": last_change,
                "chg_1y_bps": r2((up.iloc[-1] - yr_ago) * 100, 0) if yr_ago is not None else None,
                "moves_1y": [{"date": d.strftime("%Y-%m-%d"), "upper": r2(v)} for d, v in changes.items()
                             if d >= up.index[-1] - pd.Timedelta(days=730)][-8:],
                "hist_upper": pts(up, 3650, "W"), "hist_lower": pts(lo, 3650, "W") if lo is not None else [],
                "hist_2y": pts(S["DGS2"], 3650, "W") if "DGS2" in S else [],
            }

        # ---- yield curve
        curve = []
        for sid, label, yrs in TENORS:
            s = S.get(sid)
            if s is None:
                continue
            last = s.index[-1]
            row = {"id": sid, "tenor": label, "years": yrs, "y": r2(s.iloc[-1]), "date": last.strftime("%Y-%m-%d")}
            for k, days in (("d1", 1), ("m1", 30), ("y1", 365)):
                prev = at_or_before(s, last - pd.Timedelta(days=days)) if days > 1 else (s.iloc[-2] if len(s) > 1 else None)
                row[k] = r2(prev)
                row[k + "_bps"] = r2((s.iloc[-1] - prev) * 100, 0) if prev is not None else None
            curve.append(row)
        out["curve"] = curve
        spreads = {}
        if "DGS10" in S and "DGS2" in S:
            sp = (S["DGS10"] - S["DGS2"]).dropna()
            spreads["2s10s"] = {"bps": r2(sp.iloc[-1] * 100, 0), "hist": pts(sp, 3650, "W"),
                                "inverted_days_2y": int((sp[sp.index >= sp.index[-1] - pd.Timedelta(days=730)] < 0).sum())}
            out["hist_10y"] = pts(S["DGS10"], 3650, "W")
            out["hist_2y"] = pts(S["DGS2"], 3650, "W")
        if "DGS10" in S and "DGS3MO" in S:
            sp = (S["DGS10"] - S["DGS3MO"]).dropna()
            spreads["3m10y"] = {"bps": r2(sp.iloc[-1] * 100, 0)}
        out["spreads"] = spreads

        # ---- market-implied path (rough, from T-bill yields vs the effective fed funds rate)
        implied = []
        effr = S["EFFR"].iloc[-1] if "EFFR" in S else None
        if effr is not None:
            for sid, label, months in (("DGS3MO", "3 months", 3), ("DGS6MO", "6 months", 6), ("DGS1", "12 months", 12)):
                if sid in S:
                    y = S[sid].iloc[-1]
                    # bills ~= average expected policy rate over their life; assume a straight-line path
                    move = 2 * (y - effr) * 100
                    implied.append({"horizon": label, "months": months, "bill": r2(y), "end_rate": r2(effr + move / 100),
                                    "move_bps": r2(move, 0), "cuts": r2(-move / 25, 1)})
        out["implied"] = implied

        # ---- Fed projections (SEP medians)
        sep_rows, years = [], set()
        for sid, name in SEP.items():
            s = S.get(sid)
            if s is None:
                continue
            s = s[s.index.year >= date.today().year]
            vals = {str(d.year): r2(v, 1) for d, v in s.items()}
            years |= set(vals)
            lr = S.get(SEP_LR.get(sid, ""), None)
            sep_rows.append({"id": sid, "name": name, "vals": vals,
                             "lr": r2(lr.iloc[-1], 1) if lr is not None and len(lr) else None})
        out["sep"] = {"years": sorted(years)[:4], "rows": sep_rows}

        # ---- macro
        def yoy(s):
            return (s.pct_change(12) * 100).dropna()
        macro = []
        spec = [("CPIAUCSL", "CPI inflation (YoY)", yoy, "%", 2.0), ("CPILFESL", "Core CPI (YoY)", yoy, "%", 2.0),
                ("PCEPILFE", "Core PCE, Fed's gauge (YoY)", yoy, "%", 2.0), ("UNRATE", "Unemployment rate", None, "%", None),
                ("PAYEMS", "Payrolls, monthly change", lambda s: s.diff().dropna(), "k", None),
                ("A191RL1Q225SBEA", "Real GDP growth (q/q ann.)", None, "%", None),
                ("T10YIE", "10Y breakeven inflation", None, "%", 2.0)]
        for sid, name, fn, unit, target in spec:
            s = S.get(sid)
            if s is None:
                continue
            s = fn(s) if fn else s
            if sid == "T10YIE":
                s = s.resample("MS").last().dropna()
            if not len(s):
                continue
            prev = s.iloc[-2] if len(s) > 1 else None
            ago3 = s.iloc[-4] if len(s) > 3 else None
            ago12 = s.iloc[-13] if len(s) > 12 else None
            macro.append({"id": sid, "name": name, "unit": unit, "target": target, "val": r2(s.iloc[-1]),
                          "date": s.index[-1].strftime("%b %Y"), "prev": r2(prev), "ago3": r2(ago3), "ago12": r2(ago12),
                          "spark": [r2(v) for v in s.iloc[-36:]]})
        out["macro"] = macro

        # ---- what rates are moving
        impact = []
        for sid, name, unit in (("MORTGAGE30US", "30-yr mortgage rate", "%"), ("DTWEXBGS", "US dollar index (broad)", ""),
                                ("BAMLH0A0HYM2", "High-yield credit spread", "%")):
            s = S.get(sid)
            if s is None:
                continue
            last = s.index[-1]
            y1 = at_or_before(s, last - pd.Timedelta(days=365))
            m1 = at_or_before(s, last - pd.Timedelta(days=30))
            impact.append({"name": name, "val": r2(s.iloc[-1]), "unit": unit, "date": last.strftime("%Y-%m-%d"),
                           "m1": r2(s.iloc[-1] - m1) if m1 is not None else None,
                           "y1": r2(s.iloc[-1] - y1) if y1 is not None else None,
                           "pct": sid == "DTWEXBGS",
                           "m1_pct": r2((s.iloc[-1] / m1 - 1) * 100) if m1 else None,
                           "y1_pct": r2((s.iloc[-1] / y1 - 1) * 100) if y1 else None})
        out["impact"] = impact
        out["sensitivity"] = cached("fed:sens", lambda: sensitivity(fetch_many), ttl=3600)
        out["read"] = fed_read(out)
        return out

    @router.get("/api/fed/news")
    def fed_news():
        return cached("fed:news", load_news, ttl=900)

    return router


def sensitivity(fetch_many):
    syms = [s for s, _ in SENSITIVE] + ["^TNX"]
    data, demo = fetch_many(syms, "2y")
    if "^TNX" not in data:
        return {"demo": demo, "rows": []}
    tnx = data["^TNX"]["Close"].resample("W-FRI").last()
    dy = tnx.diff()  # weekly change in 10Y yield, percentage points
    rows = []
    for sym, name in SENSITIVE:
        if sym not in data:
            continue
        c = data[sym]["Close"]
        wk = c.resample("W-FRI").last().pct_change() * 100
        j = pd.concat([wk, dy], axis=1).dropna()
        j.columns = ["r", "dy"]
        beta = None
        if len(j) > 20 and j["dy"].var() > 0:
            beta = np.cov(j["r"], j["dy"])[0, 1] / j["dy"].var()  # % move per +1.00pt in 10Y
        m1 = (c.iloc[-1] / c.iloc[-22] - 1) * 100 if len(c) > 22 else None
        rows.append({"sym": sym, "name": name, "ret_1m": r2(m1),
                     "per_25bp": r2(beta * 0.25 if beta is not None else None),
                     "corr": r2(j["r"].corr(j["dy"]) if len(j) > 20 else None)})
    rows.sort(key=lambda r: (r["per_25bp"] if r["per_25bp"] is not None else 0))
    t = data["^TNX"]["Close"]
    return {"demo": demo, "rows": rows,
            "tnx_1m_bps": r2((t.iloc[-1] - t.iloc[-22]) * 100, 0) if len(t) > 22 else None}


def fed_read(o: dict) -> list[str]:
    """Plain-English summary built from the numbers."""
    out = []
    p = o.get("policy")
    if p:
        lc = p.get("last_change")
        verb = ""
        if lc and lc["bps"]:
            verb = f" The last move was a {abs(int(lc['bps']))}bp {'cut' if lc['bps'] < 0 else 'hike'} on {lc['date']}."
        out.append(f"Fed funds target is {p['lower']:.2f}–{p['upper']:.2f}%.{verb}")
    imp = {r["months"]: r for r in o.get("implied", [])}
    if 12 in imp:
        c = imp[12]["cuts"]
        if c is not None:
            if c >= 0.5:
                out.append(f"Treasury bills imply roughly {c:.1f} quarter-point cuts over the next 12 months.")
            elif c <= -0.5:
                out.append(f"Treasury bills imply roughly {-c:.1f} quarter-point hikes over the next 12 months.")
            else:
                out.append("Treasury bills imply little change in the policy rate over the next 12 months.")
    sp = o.get("spreads", {}).get("2s10s")
    if sp and sp["bps"] is not None:
        shape = "inverted (2Y above 10Y), a classic recession warning" if sp["bps"] < 0 else \
            "flat" if sp["bps"] < 25 else "upward-sloping (normal)"
        out.append(f"The yield curve is {shape}: 2s10s at {int(sp['bps']):+d}bp.")
    m = {r["id"]: r for r in o.get("macro", [])}
    if "PCEPILFE" in m and m["PCEPILFE"]["val"] is not None:
        v = m["PCEPILFE"]["val"]
        trend = "" if m["PCEPILFE"]["ago3"] is None else (" and falling" if v < m["PCEPILFE"]["ago3"] else " and rising")
        out.append(f"Core PCE inflation is {v:.1f}% vs the Fed's 2% target{trend}.")
    if "UNRATE" in m and m["UNRATE"]["val"] is not None:
        u = m["UNRATE"]
        d12 = None if u["ago12"] is None else u["val"] - u["ago12"]
        out.append(f"Unemployment is {u['val']:.1f}%" + (f", {d12:+.1f}pt vs a year ago." if d12 is not None else "."))
    imp2 = {r["name"]: r for r in o.get("impact", [])}
    mort = imp2.get("30-yr mortgage rate")
    if mort:
        out.append(f"30-year mortgages are at {mort['val']:.2f}%" +
                   (f" ({mort['y1']:+.2f}pt over the year)." if mort["y1"] is not None else "."))
    return out


def load_news():
    items = []
    try:
        r = requests.get(FED_RSS, headers=UA, timeout=15)
        root = ET.fromstring(r.content)
        for it in root.iter("item"):
            items.append({"title": (it.findtext("title") or "").strip(), "url": it.findtext("link"),
                          "source": "Federal Reserve (official)", "time": it.findtext("pubDate"), "official": True})
            if len(items) >= 6:
                break
    except Exception as e:
        print("[fed rss]", e)
    try:
        for q in ("Federal Reserve interest rates", "Treasury yields"):
            for a in yf.Search(q, news_count=10, max_results=0, raise_errors=False).news or []:
                c = a.get("content", a)
                prov = c.get("provider") or {}
                t = c.get("providerPublishTime") or c.get("pubDate")
                if isinstance(t, (int, float)):
                    t = pd.Timestamp(t, unit="s", tz="UTC").isoformat()
                items.append({"title": c.get("title"), "url": c.get("link") or (c.get("canonicalUrl") or {}).get("url"),
                              "source": c.get("publisher") or (prov.get("displayName") if isinstance(prov, dict) else ""),
                              "time": t, "official": False})
    except Exception as e:
        print("[fed news]", e)
    seen, out = set(), []
    for i in items:
        if i["title"] and i["title"] not in seen:
            seen.add(i["title"])
            out.append(i)
    return {"items": out[:24]}
