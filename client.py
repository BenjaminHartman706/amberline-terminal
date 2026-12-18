"""Client screens.

RADAR  - Client News Radar: for the stocks and funds a client holds, the news, price moves and
         earnings dates that touch those names (looking through funds to their top holdings),
         ranked by how much they matter to *this* portfolio, each with a plain-English line on why.
STRESS - Portfolio stress test: how the same portfolio would have done in past market drops
         (2008, 2022, 2020, 2000-02, late 2018), using real historical prices, with stand-ins
         ("proxies") for funds and stocks that did not exist yet. The tax estimate is worked out
         in the browser from these numbers.

Everything is rule-based: no paid data, no AI service, no API keys. News comes from public RSS feeds
(Yahoo Finance per-ticker headlines and the outlets on the TOP screen) plus Yahoo's news API.
Sample portfolios only; all output is illustrative and not investment or tax advice.
"""
from __future__ import annotations

import json
import math
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import yfinance as yf
from fastapi import APIRouter, HTTPException

import news as N

HERE = Path(__file__).parent
SNAPSHOT = HERE / "data" / "client_snapshot.json"

# ------------------------------------------------------------------ sample portfolios (fictional)
SAMPLES = [
    {"key": "founder", "name": "Sample A · Tech founder, concentrated", "note": "Large single-stock position from a company sale or early equity, low cost basis.",
     "holdings": [{"sym": "NVDA", "amt": 9_000_000, "basis": 600_000}, {"sym": "GOOGL", "amt": 3_000_000, "basis": 1_200_000},
                  {"sym": "MSFT", "amt": 2_500_000, "basis": 1_400_000}, {"sym": "QQQ", "amt": 3_500_000, "basis": 2_100_000},
                  {"sym": "VOO", "amt": 4_000_000, "basis": 2_900_000}, {"sym": "SGOV", "amt": 3_000_000, "basis": 3_000_000}]},
    {"key": "exec", "name": "Sample B · Executive, balanced", "note": "Company stock from equity awards plus a 60/40-style core.",
     "holdings": [{"sym": "JPM", "amt": 1_400_000, "basis": 500_000}, {"sym": "VOO", "amt": 2_400_000, "basis": 1_500_000},
                  {"sym": "AAPL", "amt": 600_000, "basis": 250_000}, {"sym": "VEA", "amt": 900_000, "basis": 800_000},
                  {"sym": "BND", "amt": 1_600_000, "basis": 1_700_000}, {"sym": "VTEB", "amt": 1_200_000, "basis": 1_220_000},
                  {"sym": "SGOV", "amt": 400_000, "basis": 400_000}]},
    {"key": "family", "name": "Sample C · Family office, diversified", "note": "Multi-generational wealth: broad funds, municipal bonds, real assets, income stocks.",
     "holdings": [{"sym": "VTI", "amt": 14_000_000, "basis": 7_000_000}, {"sym": "VXUS", "amt": 7_000_000, "basis": 6_000_000},
                  {"sym": "BRK-B", "amt": 5_000_000, "basis": 2_000_000}, {"sym": "SCHD", "amt": 4_000_000, "basis": 3_100_000},
                  {"sym": "JNJ", "amt": 2_000_000, "basis": 1_500_000}, {"sym": "XOM", "amt": 2_000_000, "basis": 1_300_000},
                  {"sym": "MUB", "amt": 9_000_000, "basis": 9_300_000}, {"sym": "AGG", "amt": 6_000_000, "basis": 6_400_000},
                  {"sym": "VNQ", "amt": 3_000_000, "basis": 2_800_000}, {"sym": "GLD", "amt": 3_000_000, "basis": 1_600_000},
                  {"sym": "BIL", "amt": 5_000_000, "basis": 5_000_000}]},
]

# ------------------------------------------------------------------ fallbacks when Yahoo's detail pages can't be reached
STATIC_INFO = {  # sym: (name, type, sector or asset class)
    "NVDA": ("NVIDIA", "EQUITY", "Technology"), "GOOGL": ("Alphabet", "EQUITY", "Communication Services"),
    "GOOG": ("Alphabet", "EQUITY", "Communication Services"), "MSFT": ("Microsoft", "EQUITY", "Technology"),
    "AAPL": ("Apple", "EQUITY", "Technology"), "AMZN": ("Amazon", "EQUITY", "Consumer Cyclical"), "META": ("Meta Platforms", "EQUITY", "Communication Services"),
    "AVGO": ("Broadcom", "EQUITY", "Technology"), "TSLA": ("Tesla", "EQUITY", "Consumer Cyclical"), "LLY": ("Eli Lilly", "EQUITY", "Healthcare"),
    "JPM": ("JPMorgan Chase", "EQUITY", "Financial Services"), "BRK-B": ("Berkshire Hathaway", "EQUITY", "Financial Services"),
    "JNJ": ("Johnson & Johnson", "EQUITY", "Healthcare"), "XOM": ("Exxon Mobil", "EQUITY", "Energy"), "V": ("Visa", "EQUITY", "Financial Services"),
    "NFLX": ("Netflix", "EQUITY", "Communication Services"), "COST": ("Costco", "EQUITY", "Consumer Defensive"), "WMT": ("Walmart", "EQUITY", "Consumer Defensive"),
    "PLTR": ("Palantir", "EQUITY", "Technology"), "AMD": ("AMD", "EQUITY", "Technology"), "CVX": ("Chevron", "EQUITY", "Energy"),
    "PEP": ("PepsiCo", "EQUITY", "Consumer Defensive"), "KO": ("Coca-Cola", "EQUITY", "Consumer Defensive"), "ABBV": ("AbbVie", "EQUITY", "Healthcare"),
    "VOO": ("Vanguard S&P 500 ETF", "ETF", "US large-cap stocks"), "SPY": ("SPDR S&P 500 ETF", "ETF", "US large-cap stocks"),
    "IVV": ("iShares Core S&P 500 ETF", "ETF", "US large-cap stocks"), "VTI": ("Vanguard Total Stock Market ETF", "ETF", "US stocks"),
    "QQQ": ("Invesco QQQ (Nasdaq-100)", "ETF", "US large-cap growth"), "SCHD": ("Schwab US Dividend Equity ETF", "ETF", "US dividend stocks"),
    "VEA": ("Vanguard Developed Markets ETF", "ETF", "International stocks"), "VXUS": ("Vanguard Total International Stock ETF", "ETF", "International stocks"),
    "VWO": ("Vanguard Emerging Markets ETF", "ETF", "Emerging-market stocks"), "BND": ("Vanguard Total Bond Market ETF", "ETF", "US bonds"),
    "AGG": ("iShares Core US Aggregate Bond ETF", "ETF", "US bonds"), "VTEB": ("Vanguard Tax-Exempt Bond ETF", "ETF", "Municipal bonds"),
    "MUB": ("iShares National Muni Bond ETF", "ETF", "Municipal bonds"), "SGOV": ("iShares 0-3 Month Treasury Bond ETF", "ETF", "Treasury bills (cash-like)"),
    "BIL": ("SPDR 1-3 Month T-Bill ETF", "ETF", "Treasury bills (cash-like)"), "TLT": ("iShares 20+ Year Treasury Bond ETF", "ETF", "Long-term Treasuries"),
    "VNQ": ("Vanguard Real Estate ETF", "ETF", "Real estate (REITs)"), "GLD": ("SPDR Gold Shares", "ETF", "Gold"),
    "IBIT": ("iShares Bitcoin Trust", "ETF", "Bitcoin"), "BTC-USD": ("Bitcoin", "CRYPTOCURRENCY", "Bitcoin"), "CASH": ("Cash", "CASH", "Cash"),
}
BOND_LIKE = {"BND", "AGG", "VTEB", "MUB", "SGOV", "BIL", "SHV", "TLT", "IEF", "SHY", "LQD", "HYG", "JNK", "TFI", "SCHZ", "IUSB",
             "VGLT", "VGIT", "VGSH", "USFR", "TFLO", "BSV", "VCIT", "VCSH", "EDV", "GOVT", "FLOT", "JPST", "MINT"}

# Stand-ins for the stress test when a holding has no prices for a past period. First one with data wins.
SECTOR_PROXY = {"Technology": ["XLK"], "Communication Services": ["XLC", "VOX", "XLK"], "Consumer Cyclical": ["XLY"],
                "Financial Services": ["XLF"], "Healthcare": ["XLV"], "Industrials": ["XLI"], "Consumer Defensive": ["XLP"],
                "Energy": ["XLE"], "Basic Materials": ["XLB"], "Utilities": ["XLU"], "Real Estate": ["XLRE", "VNQ", "VGSIX"]}
SYM_PROXY = {}
for group, chain in [
    (("SGOV", "BIL", "SHV", "USFR", "TFLO", "JPST", "MINT", "FLOT"), ["BIL", "SHY", "VFISX"]),
    (("BND", "AGG", "SCHZ", "IUSB", "GOVT"), ["AGG", "VBMFX"]),
    (("VTEB", "MUB", "TFI"), ["MUB", "VWITX"]),
    (("TLT", "VGLT", "EDV"), ["TLT", "VUSTX"]), (("IEF", "VGIT"), ["IEF", "VFITX"]), (("SHY", "VGSH", "BSV", "VCSH"), ["SHY", "VFISX"]),
    (("HYG", "JNK"), ["HYG", "VWEHX"]), (("LQD", "VCIT"), ["LQD", "VWESX"]),
    (("VNQ", "SCHH", "XLRE"), ["VNQ", "VGSIX"]), (("GLD", "IAU", "GLDM", "SGOL"), ["GLD", "GC=F"]),
    (("VXUS", "VEA", "IEFA", "EFA", "VEU", "IXUS", "SCHF"), ["EFA", "VGTSX"]), (("VWO", "EEM", "IEMG"), ["EEM", "VEIEX"]),
    (("VTI", "ITOT", "SCHB"), ["VTI", "VTSMX"]), (("VOO", "SPY", "IVV", "SPLG"), ["SPY", "VFINX"]),
    (("QQQ", "QQQM"), ["QQQ", "XLK"]), (("SCHD", "VYM", "DVY", "HDV", "VIG", "DGRO"), ["VYM", "VEIPX"]),
    (("BTC-USD", "IBIT", "FBTC", "GBTC", "ETH-USD", "ETHA"), ["BTC-USD", "QQQ"]),
]:
    for s in group:
        SYM_PROXY[s] = chain
PROXY_NAMES = {"XLK": "Technology sector fund", "XLC": "Communication sector fund", "VOX": "Vanguard Communication fund", "XLY": "Consumer sector fund",
               "XLF": "Financial sector fund", "XLV": "Health care sector fund", "XLI": "Industrial sector fund", "XLP": "Consumer staples fund",
               "XLE": "Energy sector fund", "XLB": "Materials sector fund", "XLU": "Utilities sector fund", "XLRE": "Real estate sector fund",
               "VNQ": "Vanguard Real Estate ETF", "VGSIX": "Vanguard REIT index fund", "BIL": "1-3 month T-bill ETF", "SHY": "1-3 year Treasury ETF",
               "VFISX": "Vanguard short-term Treasury fund", "AGG": "US aggregate bond ETF", "VBMFX": "Vanguard total bond index fund",
               "MUB": "national muni bond ETF", "VWITX": "Vanguard intermediate tax-exempt fund", "TLT": "20+ year Treasury ETF",
               "VUSTX": "Vanguard long-term Treasury fund", "IEF": "7-10 year Treasury ETF", "VFITX": "Vanguard intermediate Treasury fund",
               "HYG": "high-yield bond ETF", "VWEHX": "Vanguard high-yield fund", "LQD": "corporate bond ETF", "VWESX": "Vanguard long-term corporate fund",
               "GLD": "SPDR Gold Shares", "GC=F": "gold futures", "EFA": "developed international ETF", "VGTSX": "Vanguard total international fund",
               "EEM": "emerging markets ETF", "VEIEX": "Vanguard emerging markets fund", "VTI": "total US stock ETF", "VTSMX": "Vanguard total stock market fund",
               "SPY": "S&P 500 ETF", "VFINX": "Vanguard 500 index fund", "QQQ": "Nasdaq-100 ETF", "VYM": "high-dividend stock ETF",
               "VEIPX": "Vanguard equity income fund", "BTC-USD": "bitcoin", "CASH": "cash"}
BENCH = "VFINX"  # S&P 500 total return (Vanguard 500 Index fund, back to 1976)

SCENARIOS = [
    {"key": "gfc", "name": "2008 Financial crisis", "short": "2008", "start": "2007-10-09", "end": "2009-03-09",
     "what": "US housing bust and bank failures (Lehman Brothers) froze credit markets worldwide. Stocks fell for 17 months; high-quality bonds rose as investors fled to safety."},
    {"key": "rates", "name": "2022 Inflation & rate shock", "short": "2022", "start": "2022-01-03", "end": "2022-10-12",
     "what": "Inflation hit a 40-year high and the Fed raised rates at the fastest pace since the 1980s. Unusually, stocks and bonds fell together, so a classic 60/40 mix had nowhere to hide."},
    {"key": "covid", "name": "2020 COVID crash", "short": "2020", "start": "2020-02-19", "end": "2020-03-23",
     "what": "The fastest bear market on record: the S&P 500 fell about a third in five weeks as the economy shut down, then recovered within months on emergency Fed and government support."},
    {"key": "dotcom", "name": "2000-02 Dot-com bust", "short": "2000", "start": "2000-03-24", "end": "2002-10-09",
     "what": "Internet and tech stocks that had soared in the late 1990s collapsed; the Nasdaq lost almost 80%. Recession and 9/11 deepened the slide. Bonds did well."},
    {"key": "q4_2018", "name": "Late-2018 selloff", "short": "2018", "start": "2018-09-20", "end": "2018-12-24",
     "what": "Fed rate hikes and US-China trade-war fears pushed the S&P 500 down almost 20% in three months, ending on Christmas Eve."},
]

# ------------------------------------------------------------------ radar rules
CATEGORIES = [  # key, label, base severity, regex, why it matters
    ("earnings", "EARNINGS", 3.0, r"earnings|quarterly (results|profit|revenue)|\bq[1-4]\b|results|beats|misses|eps\b|revenue (rose|fell|grew|jump)",
     "Earnings reports are the biggest scheduled driver of a stock's price."),
    ("guidance", "OUTLOOK", 3.0, r"guidance|outlook|forecast|raises (its )?(full-year|annual)|cuts (its )?(full-year|annual)|warns",
     "A change in what the company expects to earn often moves the stock more than the past quarter does."),
    ("legal", "LEGAL / REGULATORY", 3.0, r"lawsuit|sued|\bsues\b|probe|investigat|antitrust|\bdoj\b|\bftc\b|\bsec\b|fine[sd]?\b|penalt|recall|settle|indict|ban\b|export (control|curb|restriction)",
     "Legal or regulatory action can mean fines or forced changes to the business; how big it gets is what to watch."),
    ("deal", "DEAL / M&A", 3.0, r"merger|acquisition|acquire|takeover|buyout|to buy\b|agrees to buy|spin-?off|stake in|partnership|\bdeal\b",
     "Deals can move a stock sharply and change what the company owns and earns."),
    ("leadership", "LEADERSHIP", 3.0, r"\bceo\b.*(step|resign|retire|depart|exit|replace|succe|name)|(step|resign|retire)s? as|chief executive|succession|board",
     "A change at the top can signal a change in strategy."),
    ("analyst", "ANALYST CALL", 2.0, r"upgrade|downgrade|price target|outperform|underperform|overweight|underweight|initiat(es|ed) coverage|\brating\b",
     "Analyst rating changes can move sentiment for days, though they rarely change the long-term story."),
    ("capital", "DIVIDEND / BUYBACK", 2.0, r"dividend|buyback|repurchase|stock split|special payout",
     "Directly affects the cash paid to shareholders or the value of each share."),
    ("cuts", "RESTRUCTURING", 2.0, r"layoff|job cuts|cut(s|ting)? (jobs|staff|workforce)|restructur|cost cuts",
     "Cost cuts aim to protect profits but can also signal slowing demand."),
    ("product", "PRODUCT / AI", 1.5, r"launch|unveil|new (chip|model|product|drug|iphone)|\bai\b|approval|fda|contract|order",
     "New products, approvals and contracts shape expectations for future growth."),
    ("macro", "MARKET-WIDE", 1.5, r"\bfed\b|federal reserve|powell|rate cut|rate hike|interest rate|inflation|\bcpi\b|jobs report|payrolls|recession|tariff|treasury yields?",
     "Rates, inflation and economy news move almost every holding at once."),
]
CAT_RX = [(k, lab, sev, re.compile(rx, re.I), why) for k, lab, sev, rx, why in CATEGORIES]
GENERIC_RX = re.compile(r"\b(stocks? to (buy|watch)|should you buy|is it time to|top \d+ |\d+ (stocks|reasons)|millionaire|"
                        r"forever|motley|retire (rich|early)|better buy|vs\.|cathie wood|warren buffett.*(buy|own)|my favorite|i'm buying)\b", re.I)
US_MACRO = re.compile(r"\bfed\b|federal reserve|powell|fomc|treasur|\bu\.?s\.?\b|american|wall street|jobs|payroll|jobless|"
                      r"inflation|\bcpi\b|\bpce\b|s&p|nasdaq|dow\b|stocks|consumer|recession|tariff", re.I)
YF_RSS = "https://feeds.finance.yahoo.com/rss/2.0/headline?s={sym}&region=US&lang=en-US"


def r2(x, n=2):
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else round(f, n)


def money(v: float) -> str:
    a = abs(v)
    s = f"${a / 1e9:.2f}B" if a >= 1e9 else f"${a / 1e6:.1f}M" if a >= 1e6 else f"${a / 1e3:.0f}K" if a >= 1e3 else f"${a:,.0f}"
    return ("-" if v < 0 else "") + s


def _load_snapshot() -> dict:
    try:
        return json.loads(SNAPSHOT.read_text())
    except (OSError, ValueError):
        return {"info": {}, "etf": {}, "as_of": None}


def ysym(s) -> str:
    """Fund-holding symbols: BRK.B -> BRK-B (Yahoo style); foreign listings like 2330.TW stay as they are."""
    s = str(s)
    return s.replace(".", "-") if re.fullmatch(r"[A-Z]{1,5}\.[A-Z]", s) else s


US_SYM = re.compile(r"[A-Z]{1,5}(-[A-Z])?")
_NAME_SFX = re.compile(r"[,.]? (Inc|Corp|Corporation|Co|Company|plc|Ltd|Limited|Holdings|Group|N\.V|S\.A|Class [A-C]|Common Stock)\.?$", re.I)


def short_name(n: str) -> str:
    n = str(n or "")
    for _ in range(3):
        n = _NAME_SFX.sub("", n).strip()
    return n


def parse_holdings(h: str) -> list[dict]:
    """'NVDA:9000000:600000,VOO:4000000' -> [{sym, amt, basis}] (basis optional)."""
    out, seen = [], {}
    for part in (h or "").split(","):
        bits = [b.strip() for b in part.split(":")]
        if not bits or not bits[0]:
            continue
        sym = bits[0].upper()[:12]
        if not re.fullmatch(r"[A-Z0-9.\-=^]+", sym):
            continue
        try:
            amt = float(bits[1]) if len(bits) > 1 and bits[1] else 0.0
            basis = float(bits[2]) if len(bits) > 2 and bits[2] else None
        except ValueError:
            continue
        if amt <= 0:
            continue
        if sym in seen:
            seen[sym]["amt"] += amt
            continue
        seen[sym] = {"sym": sym, "amt": amt, "basis": basis}
        out.append(seen[sym])
    return out[:25]


def build_router(fetch_many, cached, norm, yf_lock):
    router = APIRouter()
    snap = _load_snapshot()

    # -------------------------------------------------------------- reference data
    def info(sym: str) -> dict:
        if sym == "CASH":
            return {"name": "Cash", "type": "CASH", "sector": "Cash"}

        def load():
            try:
                i = yf.Ticker(sym).info or {}
                if i.get("quoteType"):
                    return {"name": i.get("shortName") or i.get("longName") or sym, "type": i.get("quoteType"),
                            "sector": i.get("sector") or i.get("category") or ""}
            except Exception as e:  # noqa: BLE001
                print("[client info]", sym, e)
            s = snap["info"].get(sym)
            if s:
                return s
            st = STATIC_INFO.get(sym)
            return {"name": st[0], "type": st[1], "sector": st[2]} if st else {"name": sym, "type": "EQUITY", "sector": ""}
        res = dict(cached(f"cinfo:{sym}", load, ttl=86400))
        st = STATIC_INFO.get(sym)
        res["name"] = st[0] if st else short_name(res["name"])  # friendlier short names
        if sym in BOND_LIKE:
            res["bond"] = True
        return res

    def top_holdings(sym: str) -> tuple[list[dict], str]:
        """Top 10 holdings of a stock fund: live from Yahoo, else the saved snapshot. Bond funds: none."""
        if sym in BOND_LIKE:
            return [], "bond fund"

        def load():
            try:
                th = yf.Ticker(sym).funds_data.top_holdings
                if th is not None and len(th):
                    pc = [c for c in th.columns if "percent" in c.lower()][0]
                    rows = [{"sym": ysym(s), "name": str(row.get("Name", s)), "pct": float(row[pc])}
                            for s, row in th.iterrows() if float(row[pc] or 0) > 0]
                    return rows, "live"
            except Exception as e:  # noqa: BLE001
                print("[client etf]", sym, e)
            s = snap["etf"].get(sym)
            return (s, f"saved {snap.get('as_of')}") if s else ([], "none")
        return cached(f"cetf:{sym}", load, ttl=86400)

    # -------------------------------------------------------------- news sources
    def yahoo_rss(sym: str) -> list[dict]:
        def load():
            try:
                r = requests.get(YF_RSS.format(sym=sym), headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
                r.raise_for_status()
                items = N.parse_feed(r.content)
                for it in items:
                    it.update(src="YF", outlet="Yahoo Finance")
                return items
            except Exception as e:  # noqa: BLE001
                print("[client rss]", sym, type(e).__name__)
                return []
        return cached(f"crss:{sym}", load, ttl=600)

    def yahoo_news(sym: str) -> list[dict]:
        def load():
            out = []
            try:
                for a in yf.Ticker(sym).get_news(count=12):
                    c = a.get("content", a)
                    prov = c.get("provider") or {}
                    url = (c.get("clickThroughUrl") or {}).get("url") or (c.get("canonicalUrl") or {}).get("url") or c.get("link")
                    if c.get("title") and url:
                        out.append({"title": N.clean(c["title"], 300), "link": url, "summary": N.clean(c.get("summary") or ""),
                                    "time": N.parse_time(c.get("pubDate") or c.get("displayTime")), "src": "YF",
                                    "outlet": prov.get("displayName") if isinstance(prov, dict) and prov.get("displayName") else "Yahoo Finance"})
            except Exception as e:  # noqa: BLE001
                print("[client news]", sym, type(e).__name__)
            return out
        return cached(f"cnews:{sym}", load, ttl=600)

    def outlet_stories() -> list[dict]:
        """Headlines from the TOP screen's outlets (WSJ, FT, CNBC, ...), clustered and tagged."""
        def load():
            with ThreadPoolExecutor(max_workers=len(N.FEEDS)) as ex:
                res = list(ex.map(N.fetch_feed, N.FEEDS))
            raw = [it for _f, items, _e in res for it in items]
            return N.build(raw, 48) if raw else []
        return cached("coutlets", load, ttl=600)

    # -------------------------------------------------------------- earnings
    def earnings_info(sym: str, close: pd.Series | None) -> dict | None:
        def load():
            out = {"date": None, "timing": None, "moves": []}
            t = yf.Ticker(sym)
            try:
                cal = t.calendar or {}
                ed = cal.get("Earnings Date") or []
                if ed:
                    out["date"] = str(ed[0])
            except Exception as e:  # noqa: BLE001
                print("[client cal]", sym, type(e).__name__)
            try:
                ed = t.get_earnings_dates(limit=12)
                if ed is not None and len(ed):
                    now = pd.Timestamp.now(tz=ed.index.tz)
                    fut = ed[ed.index > now]
                    if len(fut):
                        d = fut.index[-1]
                        out["date"] = out["date"] or d.strftime("%Y-%m-%d")
                        out["timing"] = "before the open" if d.hour < 12 else "after the close"
                    out["past"] = [(d.strftime("%Y-%m-%d"), d.hour >= 12) for d in ed[ed.index <= now].index[:8]]
            except Exception as e:  # noqa: BLE001
                print("[client ern]", sym, type(e).__name__)
            return out
        e = dict(cached(f"cern:{sym}", load, ttl=6 * 3600))
        if close is not None and e.get("past"):
            moves = []
            for d, amc in e["past"]:
                d = pd.Timestamp(d)
                before = close[close.index <= d] if amc else close[close.index < d]
                after = close[close.index > d] if amc else close[close.index >= d]
                if len(before) and len(after):
                    moves.append(abs(after.iloc[0] / before.iloc[-1] - 1) * 100)
            e["avg_move"] = r2(np.mean(moves), 1) if moves else None
        if e.get("past"):
            e["last"] = e["past"][0][0]
        e.pop("past", None)
        if e.get("date"):
            e["days_to"] = (date.fromisoformat(e["date"][:10]) - date.today()).days
        return e if e.get("date") else None

    # -------------------------------------------------------------- RADAR
    def radar(holdings: list[dict]) -> dict:
        t0 = time.time()
        total = sum(h["amt"] for h in holdings)
        syms = [h["sym"] for h in holdings]
        with ThreadPoolExecutor(max_workers=8) as ex:
            infos = dict(zip(syms, ex.map(info, syms)))
        # look-through: what the client really owns, combining direct stocks and fund holdings
        expo: dict[str, dict] = {}
        lt_src = {}
        fund_syms = [s for s in syms if infos[s]["type"] in ("ETF", "MUTUALFUND")]
        with ThreadPoolExecutor(max_workers=6) as ex:
            tops = dict(zip(fund_syms, ex.map(top_holdings, fund_syms)))
        for h in holdings:
            s, w = h["sym"], h["amt"] / total
            inf = infos[s]
            if inf["type"] in ("ETF", "MUTUALFUND"):
                rows, src = tops[s]
                lt_src[s] = src
                for row in rows:
                    u = row["sym"]
                    u = "GOOGL" if u == "GOOG" else u  # two share classes, one company
                    e = expo.setdefault(u, {"sym": u, "name": STATIC_INFO.get(u, (short_name(row["name"]),))[0], "w": 0.0, "via": [], "us": bool(US_SYM.fullmatch(u))})
                    e["w"] += w * row["pct"]
                    v = next((v for v in e["via"] if v["sym"] == s), None)
                    if v:
                        v["w"] += w * row["pct"]
                    else:
                        e["via"].append({"sym": s, "w": w * row["pct"]})
            elif inf["type"] in ("EQUITY",):
                e = expo.setdefault(s, {"sym": s, "name": short_name(inf["name"]), "w": 0.0, "via": [], "us": True})
                e["w"] += w
                e["via"].insert(0, {"sym": "direct", "w": w})
        exposure = sorted(expo.values(), key=lambda e: -e["w"])
        for e in exposure:
            e["amt"] = e["w"] * total
        watch = [e["sym"] for e in exposure if e["w"] >= 0.004 and e["us"]][:14]  # names big enough to matter
        price_syms = list(dict.fromkeys([s for s in syms if s != "CASH"] + watch))
        data, demo = fetch_many(price_syms, "2y") if price_syms else ({}, False)

        def move_stats(s):
            df = data.get(s)
            if df is None or len(df) < 30:
                return None
            c = df["Close"].dropna()
            r = c.pct_change().dropna()
            sd = float(r.iloc[-64:-1].std()) or 0.01
            d1 = float(r.iloc[-1])
            last63 = r.iloc[-63:]
            rank_dn = int((last63 <= d1).sum()) if d1 < 0 else None
            rank_up = int((last63 >= d1).sum()) if d1 > 0 else None
            yr = c.iloc[-252:]
            this_year = c[c.index.year == c.index[-1].year]
            prev = c[c.index < this_year.index[0]]
            return {"last": r2(c.iloc[-1]), "d1": d1 * 100, "z": d1 / sd, "sd": sd * 100,
                    "d5": (c.iloc[-1] / c.iloc[-6] - 1) * 100 if len(c) > 6 else None,
                    "z5": ((c.iloc[-1] / c.iloc[-6] - 1) / (sd * math.sqrt(5))) if len(c) > 6 else 0,
                    "m1": (c.iloc[-1] / c.iloc[-22] - 1) * 100 if len(c) > 22 else None,
                    "ytd": (c.iloc[-1] / (prev.iloc[-1] if len(prev) else this_year.iloc[0]) - 1) * 100,
                    "hi": float(yr.max()), "lo": float(yr.min()), "rank_dn": rank_dn, "rank_up": rank_up,
                    "day": c.index[-1].strftime("%Y-%m-%d")}
        mv = {s: move_stats(s) for s in price_syms}
        lab_ = lambda s: names.get(s, s) if s in names.get(s, s) else f"{names.get(s, s)} ({s})"

        # earnings: direct stocks and the biggest names inside funds
        ern_syms = [s for s in watch if infos.get(s, {"type": "EQUITY"})["type"] == "EQUITY"][:12]
        with ThreadPoolExecutor(max_workers=6) as ex:
            erns = dict(zip(ern_syms, ex.map(lambda s: earnings_info(s, data[s]["Close"] if s in data else None), ern_syms)))

        names = {s: infos[s]["name"] for s in syms}
        names.update({e["sym"]: e["name"] for e in exposure})

        def held_line(s) -> tuple[str, float]:
            """'You hold 29% of the portfolio in NVIDIA ($9.0M), directly' etc. Returns (text, weight)."""
            if s in expo:
                e = expo[s]
                direct = sum(v["w"] for v in e["via"] if v["sym"] == "direct")
                funds = [v for v in e["via"] if v["sym"] != "direct"]
                parts = []
                if direct:
                    parts.append("directly")
                if funds:
                    parts.append("through " + " and ".join(v["sym"] for v in sorted(funds, key=lambda v: -v["w"])[:3]))
                w = e["w"]
                return (f"You hold about {w * 100:.1f}% of the portfolio in {e['name']} ({money(w * total)}), {', plus '.join(parts)}.", w)
            h = next((x for x in holdings if x["sym"] == s), None)
            if h:
                w = h["amt"] / total
                return (f"{names.get(s, s)} is {w * 100:.1f}% of the portfolio ({money(h['amt'])}).", w)
            return ("", 0.0)

        def impact_line(s, w) -> str:
            return f"Every 1% move in {s} moves the portfolio about {money(w * total * 0.01)}." if w >= 0.005 else ""

        events = []
        now = datetime.now(timezone.utc)

        def add(kind, cat, sev, s_list, title, why, link=None, src=None, t=None, extra=None):
            w = held_line(s_list[0])[1] if s_list else 0.0
            if kind == "market":
                w = extra.get("w", 0.5)
            age_h = (now - t).total_seconds() / 3600 if t else 0
            rec = max(0.35, 1 - age_h / 96)
            score = sev * (0.45 + 2.6 * math.sqrt(max(w, 0))) * rec
            main = s_list[0] if s_list else None
            hl = held_line(main)[0] if main and kind != "market" else (extra or {}).get("held", "")
            events.append({"kind": kind, "cat": cat, "title": title, "why": why, "held": hl,
                           "impact": impact_line(main, w) if main and kind != "market" else "",
                           "syms": s_list, "link": link, "src": src, "time": t.isoformat() if t else None,
                           "score": round(score, 2), "w": round(w * 100, 2)})

        # 1) price moves (funds moving together on a broad market day become one item)
        fund_moves = []
        for s in price_syms:
            m = mv.get(s)
            if not m:
                continue
            nm = names.get(s, s)
            if abs(m["z"]) >= 1.8 or abs(m["d1"]) >= 3:
                big = "drop" if m["d1"] < 0 else "gain"
                rk = m["rank_dn"] if m["d1"] < 0 else m["rank_up"]
                rare = f", its biggest one-day {big} in 3 months" if rk == 1 else ""
                w = held_line(s)[1]
                if infos.get(s, {}).get("type") in ("ETF", "MUTUALFUND") and not infos[s].get("bond"):
                    fund_moves.append((s, m, w))
                    continue
                title = f"{lab_(s)} {'fell' if m['d1'] < 0 else 'rose'} {abs(m['d1']):.1f}% in the latest session{rare}"
                why = (f"That is about {abs(m['z']):.1f}x its normal daily swing. "
                       f"On your position that is roughly {money(w * total * m['d1'] / 100)}.")
                add("move", "PRICE MOVE", (min(6.5, 1.6 + abs(m["z"]) * 0.8) + min(2.5, abs(w * m["d1"]) * 0.6)) * (1.2 if rare else 1), [s], title, why,
                    t=now - timedelta(hours=2))
            elif m["d5"] is not None and abs(m["z5"]) >= 2.0 and abs(m["d5"]) >= 4:
                w = held_line(s)[1]
                add("move", "PRICE MOVE", min(3.5, 1 + abs(m["z5"]) * 0.6), [s],
                    f"{lab_(s)} is {'down' if m['d5'] < 0 else 'up'} {abs(m['d5']):.1f}% over the past week",
                    f"A bigger-than-usual weekly swing; about {money(w * total * m['d5'] / 100)} on your position.", t=now - timedelta(hours=6))
            if s in BOND_LIKE:
                continue  # T-bill and bond funds drift to new highs all the time; not news
            if m["last"] and m["hi"] and m["last"] >= m["hi"] * 0.995:
                add("level", "52-WEEK HIGH", 1.6, [s], f"{lab_(s)} is at a 52-week high",
                    "Strong run. For a large or low-basis position this is often when advisors revisit trimming or hedging.", t=now - timedelta(hours=3))
            elif m["last"] and m["lo"] and m["last"] <= m["lo"] * 1.005:
                add("level", "52-WEEK LOW", 1.8, [s], f"{lab_(s)} is at a 52-week low",
                    "Weak run. If it sits below what was paid, this can be a chance to harvest a tax loss.", t=now - timedelta(hours=3))

        if len(fund_moves) >= 2:
            fw = sum(w for _s, _m, w in fund_moves)
            amt = sum(w * total * m["d1"] / 100 for _s, m, w in fund_moves)
            up = amt > 0
            lst = ", ".join(f"{s} {m['d1']:+.1f}%" for s, m, _w in sorted(fund_moves, key=lambda x: -abs(x[1]["d1"])))
            add("market", "BROAD MARKET MOVE", min(5.5, 2 + max(abs(m["z"]) for _s, m, _w in fund_moves)), [],
                f"Broad market {'rally' if up else 'selloff'}: your stock funds {'rose' if up else 'fell'} ({lst})",
                f"A market-wide move rather than news about one company. Together these funds {'added' if up else 'lost'} about {money(abs(amt))} today.",
                t=now - timedelta(hours=2), extra={"w": fw, "held": f"These funds are {fw * 100:.0f}% of the portfolio."})
        else:
            for s, m, w in fund_moves:
                add("move", "PRICE MOVE", min(6.5, 1.6 + abs(m["z"]) * 0.8), [s],
                    f"{lab_(s)} {'fell' if m['d1'] < 0 else 'rose'} {abs(m['d1']):.1f}% in the latest session",
                    f"That is about {abs(m['z']):.1f}x its normal daily swing; roughly {money(w * total * m['d1'] / 100)} on your position.", t=now - timedelta(hours=2))

        # 2) earnings dates
        for s, e in erns.items():
            if not e or e.get("days_to") is None or e["days_to"] < 0 or e["days_to"] > 30:
                continue
            d = date.fromisoformat(e["date"][:10])
            when = "today" if e["days_to"] == 0 else "tomorrow" if e["days_to"] == 1 else f"in {e['days_to']} days"
            title = f"{names.get(s, s)} ({s}) reports earnings {d.strftime('%a %b')} {d.day} ({when}{', ' + e['timing'] if e.get('timing') else ''})"
            why = "Earnings are the biggest scheduled event for a stock."
            if e.get("avg_move"):
                w = held_line(s)[1]
                why += f" Over recent reports {s} moved about {e['avg_move']:.1f}% the next day on average, about {money(w * total * e['avg_move'] / 100)} on your exposure."
            add("earnings", "EARNINGS DATE", max(1.2, 3.4 - e["days_to"] / 8), [s], title, why,
                t=now - timedelta(hours=max(0, 24 - e["days_to"] * 2)))

        # 3) company news
        news_syms = [s for s in dict.fromkeys(syms + watch) if s != "CASH" and infos.get(s, {"type": "EQUITY"})["type"] == "EQUITY"][:14]
        fund_news = [s for s in syms if infos[s]["type"] in ("ETF", "MUTUALFUND")]
        with ThreadPoolExecutor(max_workers=8) as ex:
            rss = dict(zip(news_syms + fund_news, ex.map(yahoo_rss, news_syms + fund_news)))
            api = dict(zip(news_syms, ex.map(yahoo_news, news_syms)))
            outlets_f = ex.submit(outlet_stories)
            stories = outlets_f.result()

        def name_rx(s):
            nm = re.sub(r"\s*\(.*\)|,? (Inc|Corp|Corporation|Co|Company|plc|Ltd|Holdings|Group|Platforms|Class [A-C])\.?$", "", names.get(s, s)).strip()
            alts = {nm, s.split("-")[0]} | ({"Google"} if s in ("GOOGL", "GOOG") else set()) | ({"Berkshire"} if s.startswith("BRK") else set()) \
                | ({"JPMorgan"} if s == "JPM" else set()) | ({"Exxon"} if s == "XOM" else set()) | ({"J&J"} if s == "JNJ" else set())
            first = nm.split(" ")[0]
            if len(first) >= 5 and first.lower() not in ("first", "american", "general", "united", "vanguard", "ishares", "spdr"):
                alts.add(first)
            return re.compile(r"(?<![\w$])(" + "|".join(re.escape(a) for a in alts if a) + r")(?![\w])", re.I)

        def near_report(s):
            e = erns.get(s) or {}
            if e.get("days_to") is not None and -1 <= e["days_to"] <= 3:
                return True
            return bool(e.get("last")) and 0 <= (date.today() - date.fromisoformat(e["last"])).days <= 5

        seen = set()
        cand: list[tuple] = []
        for s in news_syms:
            rx = name_rx(s)
            for it in api.get(s, []) + rss.get(s, []):
                cand.append((s, rx, it))
        for s in fund_news:
            for it in rss.get(s, []):
                cand.append((s, None, it))
        for s, rx, it in cand:
            key = re.sub(r"\W+", "", it["title"].lower())[:80]
            if key in seen:
                continue
            t = it.get("time")
            if t and (now - t).days > 7:
                continue
            title, summ = it["title"], it.get("summary", "")
            if rx is not None:
                if rx.search(title):
                    rel = 1.0
                elif rx.search(summ):
                    rel = 0.55
                else:
                    continue
            else:  # fund feed: only keep fund-specific or market-wide stories
                rel = 0.6
            if GENERIC_RX.search(title):
                rel *= 0.45  # listicles and "should you buy" pieces matter less than real news
            text = f"{title} {summ}"
            cat = next(((k, lab, sev, why) for k, lab, sev, crx, why in CAT_RX if crx.search(title)), None) \
                or next(((k, lab, sev * 0.8, why) for k, lab, sev, crx, why in CAT_RX if crx.search(summ)), None)
            if rx is None and (not cat or cat[0] != "macro"):
                continue
            seen.add(key)
            k, lab, sev, why = cat or ("news", "IN THE NEWS", 1.2, "In the news about a company you own.")
            if k == "earnings" and not near_report(s):  # "earnings" talk only matters around the company's own report
                k, lab, sev, why = "news", "IN THE NEWS", 1.2, "In the news about a company you own."
            also = [x for x in N.tickers_in(text) if x in expo and x != s][:3]
            add("news", lab, sev * rel, [s] + also, title, why, link=it["link"], src=it.get("outlet") or "Yahoo Finance", t=t)

        # stories from major outlets (WSJ, FT, Bloomberg, CNBC...) that name a holding
        stock_expo = sum(e["w"] for e in exposure)
        equity_w = sum(h["amt"] for h in holdings if infos[h["sym"]]["type"] in ("EQUITY", "ETF", "MUTUALFUND") and not infos[h["sym"]].get("bond")) / total
        bond_w = sum(h["amt"] for h in holdings if infos[h["sym"]].get("bond")) / total
        mkt_n = 0
        for st in stories:
            key = re.sub(r"\W+", "", st["title"].lower())[:80]
            if key in seen:
                continue
            hit = [x for x in st["tickers"] if x in expo]
            t = N.parse_time(st["time"]) if st.get("time") else None
            cov = 1 + 0.35 * len(st.get("also", []))
            text = f"{st['title']} {st.get('summary', '')}"
            if hit:
                in_title = [x for x in hit if name_rx(x).search(st["title"])]
                hit = sorted(in_title, key=lambda x: -expo[x]["w"]) + [x for x in hit if x not in in_title]
                if not in_title:
                    cov *= 0.55  # named only in the summary
                cat = next(((k, lab, sev, why) for k, lab, sev, crx, why in CAT_RX if crx.search(text)), ("news", "IN THE NEWS", 1.3, "Major-outlet coverage of a company you own."))
                if cat[0] == "earnings" and not near_report(hit[0]):
                    cat = ("news", "IN THE NEWS", 1.3, "Major-outlet coverage of a company you own.")
                seen.add(key)
                add("news", cat[1], cat[2] * cov, hit, st["title"], cat[3], link=st["link"], src=st["outlet"], t=t)
            elif mkt_n < 4 and set(st["themes"]) & {"fed", "inflation", "jobs", "bonds"} and (st.get("also") or st["score"] >= 6) \
                    and US_MACRO.search(text):
                mkt_n += 1
                seen.add(key)
                bonds_hit = "bonds" in st["themes"] or "fed" in st["themes"]
                w = equity_w * 0.6 + (bond_w if bonds_hit else 0)
                held = (f"Touches your whole portfolio: {equity_w * 100:.0f}% in stocks and stock funds"
                        + (f" and {bond_w * 100:.0f}% in bonds, which react directly to interest rates." if bonds_hit and bond_w > 0.02 else "."))
                add("market", "MARKET-WIDE", 1.6 * cov, [], st["title"], "Rates, inflation and economy news move almost every holding at once.",
                    link=st["link"], src=st["outlet"], t=t, extra={"w": w, "held": held})

        # merge near-duplicate headlines (same story from several places) and keep one name from crowding out the rest
        events.sort(key=lambda e: -e["score"])
        merged, per_sym = [], {}
        for e in events:
            w = N._words(e["title"])
            dup = next((m for m in merged if e["kind"] == "news" and m["kind"] == e["kind"] and len(w & m["_w"]) >= 3
                        and len(w & m["_w"]) / max(1, min(len(w), len(m["_w"]))) >= 0.6), None)
            if dup:
                dup["also"].append({"src": e["src"], "link": e["link"], "title": e["title"]})
                dup["score"] = round(dup["score"] * 1.08, 2)
                continue
            main = e["syms"][0] if e["syms"] else "_mkt"
            n = per_sym.get(main, 0)
            per_sym[main] = n + 1
            if e["kind"] in ("news", "market"):
                e["score"] = round(e["score"] * (0.86 ** n), 2)
            e["_w"], e["also"] = w, []
            merged.append(e)
        for e in merged:
            e.pop("_w", None)
        events = sorted(merged, key=lambda e: -e["score"])
        if events:
            top = events[0]["score"]
            for e in events:
                e["level"] = "HIGH" if e["score"] >= max(3.2, top * 0.55) else "MED" if e["score"] >= 1.6 else "LOW"

        # holdings table
        rows, day_chg = [], 0.0
        for h in holdings:
            s, inf, m = h["sym"], infos[h["sym"]], mv.get(h["sym"])
            chg = h["amt"] * (m["d1"] / 100) / (1 + m["d1"] / 100) if m else 0.0  # today's $ change on today's value
            day_chg += chg
            e = erns.get(s)
            rows.append({"sym": s, "name": inf["name"], "type": inf["type"], "sector": inf.get("sector"), "amt": h["amt"], "basis": h.get("basis"),
                         "w": r2(h["amt"] / total * 100), "last": m["last"] if m else None, "d1": r2(m["d1"]) if m else None,
                         "d5": r2(m["d5"]) if m else None, "m1": r2(m["m1"]) if m else None, "ytd": r2(m["ytd"]) if m else None,
                         "chg": r2(chg, 0), "ern": e["date"] if e else None, "ern_days": e.get("days_to") if e else None,
                         "lookthrough": lt_src.get(s)})
        cal = []
        for s, e in erns.items():
            if e and e.get("days_to") is not None and 0 <= e["days_to"] <= 60:
                hl, w = held_line(s)
                via = expo[s]["via"] if s in expo else []
                cal.append({"sym": s, "name": names.get(s, s), "date": e["date"][:10], "days_to": e["days_to"], "timing": e.get("timing"),
                            "avg_move": e.get("avg_move"), "w": r2(w * 100), "via": [v["sym"] for v in via]})
        cal.sort(key=lambda c: c["date"])
        print(f"[radar] {len(holdings)} holdings, {len(events)} events in {time.time() - t0:.1f}s")
        return {"total": total, "day_chg": r2(day_chg, 0), "day_pct": r2(day_chg / (total - day_chg) * 100) if total else None,
                "demo": demo, "holdings": rows, "events": events[:60], "earnings": cal,
                "exposure": [{"sym": e["sym"], "name": e["name"], "w": r2(e["w"] * 100), "amt": r2(e["amt"], 0),
                              "via": [{"sym": v["sym"], "w": r2(v["w"] * 100)} for v in e["via"]],
                              "d1": r2(mv[e["sym"]]["d1"]) if mv.get(e["sym"]) else None} for e in exposure[:20]],
                "covered": r2(stock_expo * 100), "equity_w": r2(equity_w * 100), "bond_w": r2(bond_w * 100),
                "updated": datetime.now(timezone.utc).isoformat()}

    @router.get("/api/client/samples")
    def samples():
        return {"samples": SAMPLES, "scenarios": [{k: s[k] for k in ("key", "name", "short", "start", "end", "what")} for s in SCENARIOS]}

    @router.get("/api/radar")
    def radar_api(h: str):
        hs = parse_holdings(h)
        if not hs:
            raise HTTPException(400, "Add at least one holding, e.g. RADAR NVDA 500000 VOO 1000000")
        key = ",".join(f"{x['sym']}:{x['amt']:.0f}" for x in hs)
        return cached(f"radar:{key}", lambda: radar(hs), ttl=300)

    # -------------------------------------------------------------- STRESS
    def long_history(syms: list[str]) -> dict[str, pd.Series]:
        def load():
            out = {}
            try:
                with yf_lock:
                    raw = yf.download(syms, start="1999-12-01", interval="1d", auto_adjust=True, group_by="ticker",
                                      progress=False, threads=8 if os.environ.get("RENDER") else True, timeout=30)
                for s in syms:
                    try:
                        c = (raw[s] if isinstance(raw.columns, pd.MultiIndex) else raw)["Close"].dropna()
                        if len(c):
                            c.index = pd.to_datetime(c.index).tz_localize(None)
                            out[s] = c
                    except KeyError:
                        pass
            except Exception as e:  # noqa: BLE001
                print("[stress] download failed:", e)
            return out
        return cached("clong:" + ",".join(sorted(syms)), load, ttl=12 * 3600)

    def stress(holdings: list[dict]) -> dict:
        t0 = time.time()
        total = sum(h["amt"] for h in holdings)
        infos = {h["sym"]: info(h["sym"]) for h in holdings}
        chains = {}
        for h in holdings:
            s, inf = h["sym"], infos[h["sym"]]
            if s == "CASH":
                chains[s] = ["CASH"]
                continue
            ch = SYM_PROXY.get(s) or (SECTOR_PROXY.get(inf.get("sector") or "") if inf["type"] == "EQUITY" else None) or ["SPY"]
            chains[s] = [s] + [c for c in ch if c != s] + ([] if "VFINX" in ch else ["VFINX"])
        need = sorted({c for ch in chains.values() for c in ch if c != "CASH"} | {BENCH})
        hist = long_history(need)
        if BENCH not in hist:
            raise HTTPException(503, "Historical prices could not be loaded right now. Try again in a minute (F9).")
        bench = hist[BENCH]
        out = []
        for sc in SCENARIOS:
            s0, s1 = pd.Timestamp(sc["start"]), pd.Timestamp(sc["end"])
            idx = bench.index[bench.index >= s0]
            if not len(idx):
                continue
            horizon = idx[idx <= s1 + pd.Timedelta(days=365 * 6)]
            paths, used = {}, {}
            for h in holdings:
                s = h["sym"]
                pick = None
                for c in chains[s]:
                    if c == "CASH":
                        pick = c
                        break
                    ser = hist.get(c)
                    if ser is not None and ser.index[0] <= s0 + pd.Timedelta(days=4):
                        pick = c
                        break
                if pick is None:
                    paths[s] = pd.Series(1.0, index=horizon)
                    used[s] = {"proxy": None, "note": "no comparable history: held flat"}
                    continue
                if pick == "CASH":
                    paths[s] = pd.Series(1.0, index=horizon)
                else:
                    ser = hist[pick].reindex(horizon.union(hist[pick].index)).ffill().reindex(horizon)
                    base = ser.iloc[0]
                    paths[s] = ser / base
                used[s] = {"proxy": None if pick == s else pick,
                           "note": None if pick == s else f"{s} didn't trade then; uses {pick} ({PROXY_NAMES.get(pick, pick)})"}
            port = sum(paths[h["sym"]] * h["amt"] for h in holdings) / total
            b = bench.reindex(horizon) / bench.reindex(horizon).iloc[0]
            win = port[port.index <= s1]
            trough_d = win.idxmin()
            worst = float(win.min() - 1)
            dd = float((win / win.cummax() - 1).min())
            bwin = b[b.index <= s1]
            after = port[port.index > trough_d]
            rec = after[after >= 1.0]
            rec_d = rec.index[0] if len(rec) else None
            brec = b[(b.index > bwin.idxmin()) & (b >= 1.0)]
            months = lambda a, z: round((z - a).days / 30.44, 1)
            per = []
            for h in holdings:
                p = paths[h["sym"]]
                rr = float(p.loc[trough_d] - 1)
                per.append({"sym": h["sym"], "amt": h["amt"], "ret": r2(rr * 100, 1), "pnl": r2(h["amt"] * rr, 0),
                            "end_ret": r2(float(p[p.index <= s1].iloc[-1] - 1) * 100, 1), **used[h["sym"]]})
            end_plot = min(horizon[-1], (rec_d or s1) + pd.Timedelta(days=90), s0 + pd.Timedelta(days=365 * 5))
            pidx = port.index[port.index <= end_plot]
            step = max(1, len(pidx) // 320)
            sel = pidx[::step].append(pidx[-1:]) if pidx[-1] not in pidx[::step] else pidx[::step]
            out.append({**{k: sc[k] for k in ("key", "name", "short", "start", "end", "what")},
                        "worst": r2(worst * 100, 1), "worst_amt": r2(worst * total, 0), "worst_date": trough_d.strftime("%Y-%m-%d"),
                        "max_dd": r2(dd * 100, 1), "end_ret": r2(float(win.iloc[-1] - 1) * 100, 1),
                        "bench_worst": r2(float(bwin.min() - 1) * 100, 1), "bench_date": bwin.idxmin().strftime("%Y-%m-%d"),
                        "recovered": rec_d.strftime("%Y-%m-%d") if rec_d is not None else None,
                        "rec_months": months(s0, rec_d) if rec_d is not None else None,
                        "bench_rec_months": months(s0, brec.index[0]) if len(brec) else None,
                        "holdings": per, "proxied": sum(1 for v in used.values() if v["proxy"] or v["note"]),
                        "curve": [{"t": d.strftime("%Y-%m-%d"), "p": r2((port[d] - 1) * 100), "b": r2((b[d] - 1) * 100)} for d in sel]})
        print(f"[stress] {len(holdings)} holdings in {time.time() - t0:.1f}s")
        return {"total": total, "scenarios": out, "bench": "S&P 500 total return (Vanguard 500 Index Fund, VFINX)",
                "names": {s: infos[s]["name"] for s in infos}, "types": {s: infos[s]["type"] for s in infos}}

    @router.get("/api/stress")
    def stress_api(h: str):
        hs = parse_holdings(h)
        if not hs:
            raise HTTPException(400, "Add at least one holding, e.g. STRESS NVDA 500000 VOO 1000000")
        key = ",".join(f"{x['sym']}:{x['amt']:.0f}" for x in hs)
        return cached(f"stress:{key}", lambda: stress(hs), ttl=3600)

    def warm():  # pre-load history for the sample portfolios so the first STRESS opens fast
        time.sleep(150 if os.environ.get("RENDER") else 8)  # let the first visitor's page load first
        try:
            stress(SAMPLES[0]["holdings"])
        except Exception as e:  # noqa: BLE001
            print("[warm stress]", e)
    import threading
    threading.Thread(target=warm, daemon=True).start()
    return router


def save_snapshot():
    """Save fund top-holdings and ticker details so RADAR still works where Yahoo's detail pages are blocked."""
    etfs = sorted({h["sym"] for s in SAMPLES for h in s["holdings"]} | {k for k, v in STATIC_INFO.items() if v[1] == "ETF"})
    out = {"as_of": date.today().isoformat(), "etf": {}, "info": {}}
    for s in etfs:
        if s in BOND_LIKE:
            continue
        try:
            th = yf.Ticker(s).funds_data.top_holdings
            pc = [c for c in th.columns if "percent" in c.lower()][0]
            out["etf"][s] = [{"sym": ysym(k), "name": str(r.get("Name", k)), "pct": round(float(r[pc]), 5)} for k, r in th.iterrows()]
            print(s, len(out["etf"][s]))
        except Exception as e:  # noqa: BLE001
            print("skip", s, e)
    syms = {h["sym"] for smp in SAMPLES for h in smp["holdings"]} | {x["sym"] for v in out["etf"].values() for x in v}
    for s in sorted(syms):
        try:
            i = yf.Ticker(s).info or {}
            if i.get("quoteType"):
                out["info"][s] = {"name": i.get("shortName") or s, "type": i["quoteType"], "sector": i.get("sector") or i.get("category") or ""}
        except Exception as e:  # noqa: BLE001
            print("info skip", s, e)
    SNAPSHOT.write_text(json.dumps(out, indent=1))
    print("saved", SNAPSHOT)


if __name__ == "__main__":
    save_snapshot()
