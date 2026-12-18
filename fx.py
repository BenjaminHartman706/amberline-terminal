"""FX screen: US Dollar Index, USD vs world currencies, cross-rates matrix. Data: Yahoo Finance."""
from __future__ import annotations

import math

import pandas as pd
from fastapi import APIRouter

# (ISO code, name, region, group). Pairs are quoted the market way: EUR, GBP, AUD, NZD as XXXUSD; the rest as USDXXX.
CCY = [
    ("EUR", "Euro", "Eurozone", "G10"), ("JPY", "Japanese yen", "Japan", "G10"),
    ("GBP", "British pound", "United Kingdom", "G10"), ("CHF", "Swiss franc", "Switzerland", "G10"),
    ("CAD", "Canadian dollar", "Canada", "G10"), ("AUD", "Australian dollar", "Australia", "G10"),
    ("NZD", "New Zealand dollar", "New Zealand", "G10"), ("SEK", "Swedish krona", "Sweden", "G10"),
    ("NOK", "Norwegian krone", "Norway", "G10"),
    ("CNY", "Chinese yuan", "China", "EM"), ("HKD", "Hong Kong dollar", "Hong Kong", "EM"),
    ("SGD", "Singapore dollar", "Singapore", "EM"), ("KRW", "South Korean won", "South Korea", "EM"),
    ("INR", "Indian rupee", "India", "EM"), ("MXN", "Mexican peso", "Mexico", "EM"),
    ("BRL", "Brazilian real", "Brazil", "EM"), ("ZAR", "South African rand", "South Africa", "EM"),
    ("TRY", "Turkish lira", "Turkey", "EM"),
]
USD_QUOTE = {"EUR", "GBP", "AUD", "NZD"}  # quoted as XXXUSD
CODES = {c[0] for c in CCY} | {"USD"}
MATRIX = ["USD", "EUR", "JPY", "GBP", "CHF", "CAD", "AUD", "CNY", "MXN", "INR"]
DXY = "DX-Y.NYB"
DXY_WEIGHTS = [("EUR", 57.6), ("JPY", 13.6), ("GBP", 11.9), ("CAD", 9.1), ("SEK", 4.2), ("CHF", 3.6)]
DEMO_LEVEL = {"EUR": 1.08, "GBP": 1.27, "AUD": 0.66, "NZD": 0.60, "JPY": 150.0, "CHF": 0.88, "CAD": 1.37,
              "SEK": 10.5, "NOK": 10.7, "CNY": 7.2, "HKD": 7.8, "SGD": 1.34, "KRW": 1380, "INR": 84.0,
              "MXN": 18.5, "BRL": 5.6, "ZAR": 18.2, "TRY": 34.0}


def pair(code: str) -> tuple[str, str]:
    """Return (display pair, Yahoo symbol)."""
    p = f"{code}USD" if code in USD_QUOTE else f"USD{code}"
    return p, f"{p}=X"


def fx_symbol(text: str) -> str | None:
    """EURUSD / USDJPY / EUR / DXY -> Yahoo symbol."""
    t = text.upper().replace("/", "")
    if t in ("DXY", "USDX", "DOLLAR"):
        return DXY
    if len(t) == 6 and t[:3] in CODES and t[3:] in CODES:
        return f"{t}=X"
    return None


def r(x, n=4):
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else round(f, n)


def build_router(fetch_many, cached, demo_base: dict):
    for code, lvl in DEMO_LEVEL.items():  # plausible starting levels for simulated data
        demo_base.setdefault(pair(code)[1], lvl)
    demo_base.setdefault(DXY, 104.0)
    router = APIRouter()

    def chg(c: pd.Series, days: int):
        if len(c) <= days:
            return None
        return (c.iloc[-1] / c.iloc[-1 - days] - 1) * 100

    def ytd(c: pd.Series):
        prev = c[c.index.year < c.index[-1].year]
        return (c.iloc[-1] / prev.iloc[-1] - 1) * 100 if len(prev) else None

    @router.get("/api/fx")
    def fx():
        def load():
            syms = [pair(c[0])[1] for c in CCY] + [DXY]
            data, demo = fetch_many(syms, "2y")
            rows, usd_per, usd_per_prev = [], {"USD": 1.0}, {"USD": 1.0}
            for code, name, region, group in CCY:
                disp, sym = pair(code)
                df = data.get(sym)
                if df is None or len(df) < 3:
                    continue
                c = df["Close"].dropna()
                last, prev = float(c.iloc[-1]), float(c.iloc[-2])
                base_usd = code in USD_QUOTE  # XXXUSD: a rise = foreign currency stronger = dollar weaker
                sgn = -1 if base_usd else 1
                usd_per[code] = last if base_usd else 1 / last
                usd_per_prev[code] = prev if base_usd else 1 / prev
                ch = {"d1": chg(c, 1), "w1": chg(c, 5), "m1": chg(c, 21), "ytd": ytd(c), "y1": chg(c, 252)}
                rows.append({"code": code, "name": name, "region": region, "group": group, "pair": disp, "sym": sym,
                             "last": r(last), "chg": r(last - prev), **{k: r(v, 2) for k, v in ch.items()},
                             "usd": {k: r(sgn * v, 2) if v is not None else None for k, v in ch.items()},
                             "hi52": r(c.iloc[-252:].max()), "lo52": r(c.iloc[-252:].min()),
                             "spark": [r(x) for x in c.iloc[-30:]]})
            out = {"demo": demo, "rows": rows, "usd_per": {k: r(v, 8) for k, v in usd_per.items()},
                   "usd_per_prev": {k: r(v, 8) for k, v in usd_per_prev.items()}, "matrix": [m for m in MATRIX if m in usd_per],
                   "names": {c[0]: c[1] for c in CCY} | {"USD": "US dollar"}, "dxy_weights": DXY_WEIGHTS}
            d = data.get(DXY)
            if d is not None and len(d) > 2:
                c = d["Close"].dropna()
                out["dxy"] = {"last": r(c.iloc[-1], 3), "chg": r(c.iloc[-1] - c.iloc[-2], 3), "d1": r(chg(c, 1), 2),
                              "w1": r(chg(c, 5), 2), "m1": r(chg(c, 21), 2), "ytd": r(ytd(c), 2), "y1": r(chg(c, 252), 2),
                              "hi52": r(c.iloc[-252:].max(), 2), "lo52": r(c.iloc[-252:].min(), 2),
                              "sma200": r(c.rolling(200).mean().iloc[-1], 2)}
            return out
        return cached("fx", load, ttl=30)

    return router
