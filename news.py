"""TOP news screen: today's market headlines from several outlets, grouped into themes.

Sources are each outlet's own public RSS feed. Summaries are the outlet's own feed description
(paywalled sites like WSJ, FT and Bloomberg only publish a teaser there; we never scrape article pages).
Every headline links to the original article.
"""
from __future__ import annotations

import csv
import html
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests
from fastapi import APIRouter

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0 Safari/537.36 AmberlineTerminal/1.0",
      "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*"}

# code, outlet, section, candidate URLs (first one that answers wins), paywalled?
FEEDS = [
    ("WSJ", "Wall Street Journal", "Markets", ["https://feeds.content.dowjones.io/public/rss/RSSMarketsMain"], True),
    ("WSJ", "Wall Street Journal", "Business", ["https://feeds.content.dowjones.io/public/rss/WSJcomUSBusiness"], True),
    ("WSJ", "Wall Street Journal", "Economy", ["https://feeds.content.dowjones.io/public/rss/socialeconomyfeed"], True),
    ("FT", "Financial Times", "Markets", ["https://www.ft.com/markets?format=rss"], True),
    ("FT", "Financial Times", "Top stories", ["https://www.ft.com/rss/home", "https://www.ft.com/?format=rss"], True),
    ("BBG", "Bloomberg", "Markets", ["https://feeds.bloomberg.com/markets/news.rss", "https://www.bloomberg.com/feeds/markets/news.rss"], True),
    ("BBG", "Bloomberg", "Economics", ["https://feeds.bloomberg.com/economics/news.rss", "https://www.bloomberg.com/feeds/economics/news.rss"], True),
    ("BBG", "Bloomberg", "Technology", ["https://feeds.bloomberg.com/technology/news.rss", "https://www.bloomberg.com/feeds/technology/news.rss"], True),
    ("CNBC", "CNBC", "Top news", ["https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=100003114",
                                  "https://www.cnbc.com/id/100003114/device/rss/rss.html"], False),
    ("CNBC", "CNBC", "Markets", ["https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258",
                                "https://www.cnbc.com/id/20910258/device/rss/rss.html"], False),
    ("MW", "MarketWatch", "Top stories", ["https://feeds.content.dowjones.io/public/rss/mw_topstories"], False),
    ("MW", "MarketWatch", "Market pulse", ["https://feeds.content.dowjones.io/public/rss/mw_marketpulse"], False),
    ("YF", "Yahoo Finance", "News", ["https://finance.yahoo.com/rss/topstories", "https://feeds.finance.yahoo.com/rss/2.0/headline?s=%5EGSPC,%5EDJI,%5EIXIC&region=US&lang=en-US", "https://finance.yahoo.com/news/rssindex"], False),
    ("NYT", "New York Times", "Business", ["https://rss.nytimes.com/services/xml/rss/nyt/Business.xml"], True),
    ("ECON", "The Economist", "Finance & economics", ["https://www.economist.com/finance-and-economics/rss.xml"], True),
]
OUTLETS = {c: (name, pw) for c, name, _s, _u, pw in FEEDS}
HOMEPAGES = {"WSJ": "https://www.wsj.com/finance", "FT": "https://www.ft.com/markets", "BBG": "https://www.bloomberg.com/markets",
             "CNBC": "https://www.cnbc.com/markets/", "MW": "https://www.marketwatch.com/markets", "YF": "https://finance.yahoo.com/news/",
             "NYT": "https://www.nytimes.com/section/business", "ECON": "https://www.economist.com/finance-and-economics"}

# Themes: (key, label, keyword regexes). Matched on headline + summary, case-insensitive.
THEMES = [
    ("fed", "Fed & interest rates", r"\bfed\b|federal reserve|powell|fomc|rate cut|rate hike|interest rate|central bank|policy rate|\becb\b|bank of (england|japan)|\bboj\b"),
    ("inflation", "Inflation & prices", r"inflation|\bcpi\b|\bpce\b|consumer prices|producer prices|\bppi\b|price pressures"),
    ("jobs", "Jobs & the economy", r"jobs report|payrolls|unemployment|jobless|labor market|hiring|layoffs|\bgdp\b|recession|retail sales|consumer spending|economy"),
    ("bonds", "Bonds & yields", r"treasur|yield|bond market|\bbonds?\b|10-year|two-year|2-year|debt sale"),
    ("earnings", "Earnings & guidance", r"earnings|quarterly|results|profit|revenue|guidance|outlook|forecast|beats|misses|eps"),
    ("ai", "AI & big tech", r"\bai\b|artificial intelligence|nvidia|chip|semiconductor|data cent|openai|anthropic|microsoft|alphabet|google|apple|meta\b|amazon"),
    ("energy", "Oil & energy", r"\boil\b|crude|opec|brent|natural gas|energy|gasoline|\blng\b"),
    ("trade", "Trade, tariffs & China", r"tariff|trade war|trade deal|export control|china|beijing|xi jinping|sanction"),
    ("deals", "Deals, M&A & IPOs", r"merger|acquisition|acquire|takeover|buyout|\bdeal\b|\bipo\b|go public|listing|private equity"),
    ("crypto", "Crypto", r"bitcoin|crypto|ether|stablecoin|coinbase|blockchain"),
    ("fx", "Dollar & currencies", r"dollar|\byen\b|\beuro\b|currenc|forex|\bfx\b|sterling|yuan"),
    ("gov", "Washington & policy", r"white house|congress|senate|trump|administration|regulator|\bsec\b|supreme court|shutdown|budget|deficit|tax"),
    ("geo", "Geopolitics", r"\bwar\b|ukraine|russia|israel|iran|middle east|gaza|taiwan|missile|ceasefire|conflict"),
    ("banks", "Banks & credit", r"\bbanks?\b|jpmorgan|goldman|morgan stanley|wells fargo|citigroup|credit|lender|private credit|default"),
    ("stocks", "Stock market moves", r"stocks?|s&p|dow\b|nasdaq|wall street|rally|sell-?off|record high|equities|shares"),
]
PHRASE = {"fed": "the Fed and interest rates", "inflation": "inflation", "jobs": "jobs and the economy", "bonds": "bonds and yields",
          "earnings": "company earnings", "ai": "AI and big tech", "energy": "oil and energy", "trade": "trade, tariffs and China",
          "deals": "deals and IPOs", "crypto": "crypto", "fx": "the dollar and currencies", "gov": "Washington and policy",
          "geo": "geopolitics", "banks": "banks and credit"}
THEME_RX = [(k, lab, re.compile(rx, re.I)) for k, lab, rx in THEMES]
UP_WORDS = re.compile(r"\b(rall(y|ies|ied)|surg(e|es|ed|ing)|soar(s|ed|ing)?|jump(s|ed)?|gain(s|ed)?|climb(s|ed)?|rebound(s|ed)?|record high|beat(s)?|"
                      r"boost(s|ed)?|rise(s)?|rose|up\b|higher|advance(s|d)?|optimis|upgrade|strong(er)?|tops?)\b", re.I)
DOWN_WORDS = re.compile(r"\b(fall(s|ing)?|fell|slump(s|ed)?|tumbl(e|es|ed)|plung(e|es|ed)|sink(s)?|sank|drop(s|ped)?|slid(e|es)?|sell-?off|"
                        r"loss(es)?|los(e|es|t)|fear(s)?|worr(y|ies|ied)|miss(es|ed)?|warn(s|ed|ing)?|cut(s)? (jobs|forecast|outlook)|"
                        r"downgrade|weak(er|ens|ness)?|slip(s|ped)?|dip(s|ped)?|sag(s|ged)?|lower\b|crash|recession|slowdown|down\b|retreat(s|ed)?|layoffs?)\b", re.I)

# Company names -> tickers for "stocks in the news" (S&P 500 list, plus common short names).
COMMON = {"Apple": "AAPL", "Nvidia": "NVDA", "Tesla": "TSLA", "Microsoft": "MSFT", "Alphabet": "GOOGL", "Google": "GOOGL",
          "Amazon": "AMZN", "Meta": "META", "Facebook": "META", "Broadcom": "AVGO", "Netflix": "NFLX", "JPMorgan": "JPM",
          "Goldman": "GS", "Morgan Stanley": "MS", "Berkshire": "BRK-B", "Walmart": "WMT", "Costco": "COST", "Intel": "INTC",
          "AMD": "AMD", "Oracle": "ORCL", "Salesforce": "CRM", "Palantir": "PLTR", "Boeing": "BA", "Exxon": "XOM",
          "Chevron": "CVX", "Disney": "DIS", "Nike": "NKE", "Starbucks": "SBUX", "McDonald's": "MCD", "Pfizer": "PFE",
          "Eli Lilly": "LLY", "Lilly": "LLY", "Novo Nordisk": "NVO", "UnitedHealth": "UNH", "Coca-Cola": "KO", "PepsiCo": "PEP",
          "Micron": "MU", "Qualcomm": "QCOM", "Adobe": "ADBE", "IBM": "IBM", "Uber": "UBER", "Visa": "V", "Mastercard": "MA",
          "Bank of America": "BAC", "Citigroup": "C", "Citi": "C", "Wells Fargo": "WFC", "BlackRock": "BLK", "Coinbase": "COIN",
          "Super Micro": "SMCI", "CoreWeave": "CRWV", "IREN": "IREN", "Ford": "F", "General Motors": "GM", "Target": "TGT",
          "Home Depot": "HD", "FedEx": "FDX", "UPS": "UPS", "Caterpillar": "CAT", "Lockheed": "LMT", "Delta": "DAL", "Shopify": "SHOP",
          "Taiwan Semiconductor": "TSM", "TSMC": "TSM", "Alibaba": "BABA", "Arm": "ARM", "Dell": "DELL", "Strategy": "MSTR"}
SKIP_NAMES = {"Target", "Strategy", "Arm", "Delta", "Visa", "Citi", "Ford", "Meta", "Lilly", "Block", "Booking", "Carnival", "Dover",
              "Everest", "Hartford", "Progressive", "Southern", "Waters", "Coherent", "Mosaic", "Equity", "Public", "Global"}  # need extra care: match only as Name + context
_SUFFIX = re.compile(r"\s*(\(.*\)|,? Inc\.?|,? Corp(oration)?\.?|,? Co\.?|,? Company|,? plc|,? Ltd\.?|,? Holdings?|,? Group|"
                     r",? Incorporated|,? N\.V\.|,? S\.A\.|\.com|,? L\.P\.| Class [A-C])\s*$", re.I)


def _company_map() -> dict[str, str]:
    m: dict[str, str] = {}
    p = Path(__file__).parent / "data" / "sp500.csv"
    try:
        with open(p, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                name, sym = row.get("Security", ""), row.get("Symbol", "")
                for _ in range(3):
                    name = _SUFFIX.sub("", name).strip()
                if len(name) >= 5 and sym:
                    m.setdefault(name, sym.replace(".", "-"))
    except OSError:
        pass
    m.update(COMMON)
    for bad in ("Nasdaq", "News", "Fox"):  # index / media names, not stock stories
        m.pop(bad, None)
    return m


COMPANIES = _company_map()
_CO_RX = re.compile(r"(?<![\w$])(" + "|".join(sorted((re.escape(n) for n in COMPANIES), key=len, reverse=True)) + r")(?:'s)?(?![\w-])")
_TICK_RX = re.compile(r"\(([A-Z]{1,5})\)|\$([A-Z]{1,5})\b")
_AMBIG_CONTEXT = re.compile(r"\b(shares|stock|earnings|CEO|sales|results|chief|retailer|airline|bank|company|maker)\b", re.I)


def clean(text: str, n: int = 340) -> str:
    t = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) <= n:
        return t
    cut = t[:n]
    dot = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    return cut[:dot + 1] if dot > n * 0.5 else cut.rsplit(" ", 1)[0] + "…"


def parse_time(s: str | None) -> datetime | None:
    if not s:
        return None
    s = s.strip()
    try:
        d = parsedate_to_datetime(s)
    except (TypeError, ValueError, IndexError):
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def parse_feed(xml_bytes: bytes) -> list[dict]:
    root = ET.fromstring(xml_bytes)
    items = []
    for el in root.iter():
        if _local(el.tag) not in ("item", "entry"):
            continue
        d: dict = {}
        for ch in el:
            k = _local(ch.tag)
            if k == "title":
                d["title"] = clean(ch.text or "", 300)
            elif k == "link":
                href = ch.get("href") or (ch.text or "").strip()
                if href and (not d.get("link") or ch.get("rel") in (None, "alternate")):
                    d["link"] = href
            elif k in ("description", "summary", "content", "encoded") and not d.get("summary"):
                d["summary"] = clean(ch.text or "")
            elif k in ("pubdate", "published", "updated", "date") and not d.get("time"):
                d["time"] = parse_time(ch.text)
            elif k == "guid" and not d.get("link") and (ch.text or "").startswith("http"):
                d["link"] = ch.text.strip()
        if d.get("title") and d.get("link"):
            items.append(d)
    return items


def fetch_feed(feed) -> tuple[tuple, list[dict], str | None]:
    code, outlet, section, urls, paywall = feed
    err = None
    for u in urls:
        try:
            hdrs = {**UA, "User-Agent": "Mozilla/5.0"} if code == "YF" else UA  # Yahoo rate-limits browser-like agents
            r = requests.get(u, headers=hdrs, timeout=8)
            r.raise_for_status()
            items = parse_feed(r.content)
            if items:
                items = sorted(items, key=lambda it: it.get("time") or datetime.min.replace(tzinfo=timezone.utc), reverse=True)[:60]
                for it in items:
                    it.update(src=code, outlet=outlet, section=section, paywall=paywall)
                return feed, items, None
            err = "empty feed"
        except Exception as e:  # noqa: BLE001  (network, HTTP or XML problem: try the next URL)
            err = type(e).__name__ + (f" {e.response.status_code}" if getattr(e, "response", None) is not None else "")
    return feed, [], err


def _words(t: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9']+", t.lower()) if len(w) > 3 and w not in
            {"says", "said", "with", "from", "that", "this", "their", "after", "over", "into", "what", "will", "about", "more", "than", "have"}}


def tone(text: str) -> int:
    return len(UP_WORDS.findall(text)) - len(DOWN_WORDS.findall(text))


def tickers_in(text: str) -> list[str]:
    out = []
    for m in _TICK_RX.finditer(text):
        t = m.group(1) or m.group(2)
        if t not in ("CEO", "AI", "US", "UK", "EU", "IPO", "GDP", "CPI", "ETF", "SEC", "FED", "ECB", "IMF", "USD"):
            out.append(t)
    for m in _CO_RX.finditer(text):
        name = m.group(1)
        if name in SKIP_NAMES and not _AMBIG_CONTEXT.search(text[max(0, m.start() - 40):m.end() + 40]):
            continue
        out.append(COMPANIES[name])
    seen, res = set(), []
    for t in out:
        if t not in seen:
            seen.add(t)
            res.append(t)
    return res[:5]


def build(raw: list[dict], hours: int) -> list[dict]:
    """Dedupe, cluster the same story across outlets, tag themes/tickers/tone and rank."""
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=hours)
    fresh = [it for it in raw if it.get("time") is None or it["time"] >= cutoff]
    if len(fresh) < 20:  # quiet day / weekend: fall back to the latest stories
        fresh = sorted(raw, key=lambda it: it.get("time") or cutoff, reverse=True)[:150]
    seen_links, stories = set(), []
    for it in sorted(fresh, key=lambda it: it.get("time") or cutoff, reverse=True):
        link = it["link"].split("?")[0] if it["src"] not in ("CNBC",) else it["link"]
        key = re.sub(r"\W+", "", it["title"].lower())
        if link in seen_links or key in seen_links:
            continue
        seen_links.update((link, key))
        stories.append(it)
    # cluster: same story covered by several outlets (headline word overlap)
    clusters: list[dict] = []
    for it in stories:
        w = _words(it["title"])
        it["_w"] = w
        best = None
        for c in clusters:
            inter = len(w & c["_w"])
            if inter >= 3 and inter / max(1, min(len(w), len(c["_w"]))) >= 0.5:
                best = c
                break
        if best and it["src"] not in best["sources"]:
            best["also"].append({"src": it["src"], "title": it["title"], "link": it["link"]})
            best["sources"].append(it["src"])
            continue
        if best:
            continue
        it["also"], it["sources"] = [], [it["src"]]
        clusters.append(it)
    out = []
    for c in clusters:
        text = f'{c["title"]} {c.get("summary", "")}'
        th = [k for k, _lab, rx in THEME_RX if rx.search(text)]
        t = c.get("time")
        age_h = (now - t).total_seconds() / 3600 if t else hours
        mk = 1 if {"fed", "inflation", "jobs", "bonds", "earnings", "stocks", "energy", "trade"} & set(th) else 0
        score = 4 * (len(c["sources"]) - 1) + 2 * mk + max(0, 3 - age_h / 4) + (1 if c["section"] in ("Markets", "Top news", "Top stories") else 0)
        out.append({"title": c["title"], "link": c["link"], "summary": c.get("summary", ""), "src": c["src"], "outlet": c["outlet"],
                    "section": c["section"], "paywall": c["paywall"], "time": t.isoformat() if t else None,
                    "themes": th, "tickers": tickers_in(text), "tone": tone(c["title"]),
                    "also": c["also"], "score": round(score, 2)})
    return out


def summarize(stories: list[dict], snap: list[dict]) -> dict:
    """Theme counts, tone, and a plain-English brief built from headlines and market numbers."""
    labels = {k: lab for k, lab, _ in THEMES}
    themes = []
    for k, lab, _ in THEMES:
        st = [s for s in stories if k in s["themes"]]
        if not st:
            continue
        tn = sum(1 if s["tone"] > 0 else -1 if s["tone"] < 0 else 0 for s in st)
        outlets = sorted({x for s in st for x in [s["src"]] + [a["src"] for a in s["also"]]})
        top = sorted(st, key=lambda s: s["score"], reverse=True)[:3]
        themes.append({"key": k, "label": lab, "count": len(st), "outlets": outlets, "tone": tn,
                       "heat": len(st) + 2 * sum(len(s["also"]) for s in st),
                       "top": [{"title": s["title"], "link": s["link"], "src": s["src"]} for s in top]})
    themes.sort(key=lambda t: t["heat"], reverse=True)
    pos = sum(1 for s in stories if s["tone"] > 0)
    neg = sum(1 for s in stories if s["tone"] < 0)
    mood = "mostly upbeat" if pos > neg * 1.4 else "mostly downbeat" if neg > pos * 1.4 else "mixed"
    lines = []
    sp = next((x for x in snap if x["sym"] == "^GSPC"), None)
    if sp and sp.get("pct") is not None:
        movers = ", ".join(f'{x["label"]} {x["pct"]:+.2f}%' for x in snap if x["sym"] in ("^IXIC", "^DJI", "^RUT") and x.get("pct") is not None)
        lines.append(f'The S&P 500 is {"up" if sp["pct"] >= 0 else "down"} {abs(sp["pct"]):.2f}% today' + (f" ({movers})." if movers else "."))
    other = []
    for sym, word in (("^TNX", "the 10-year Treasury yield"), ("DX-Y.NYB", "the dollar index"), ("CL=F", "oil"), ("GC=F", "gold"),
                      ("BTC-USD", "bitcoin"), ("^VIX", "the VIX fear gauge")):
        x = next((y for y in snap if y["sym"] == sym), None)
        if not x or x.get("pct") is None:
            continue
        if sym == "^TNX" and x.get("chg") is not None and abs(x["chg"]) >= 0.04:
            other.append(f'{word} {"up" if x["chg"] > 0 else "down"} {abs(x["chg"]) * 100:.0f} basis points to {x["last"]:.2f}%')
        elif sym != "^TNX" and abs(x["pct"]) >= {"DX-Y.NYB": 0.3, "^VIX": 5.0}.get(sym, 1.0):
            other.append(f'{word} {"up" if x["pct"] > 0 else "down"} {abs(x["pct"]):.1f}%')
    if other:
        lines.append("Notable moves: " + ", ".join(other) + ".")
    if themes:
        top3 = [PHRASE.get(t["key"], t["label"].lower()) for t in themes if t["key"] != "stocks"][:3]
        if top3:
            lines.append("Biggest stories today: " + "; ".join(top3) + ".")
    multi = sorted([s for s in stories if s["also"]], key=lambda s: (len(s["also"]), s["score"]), reverse=True)
    if multi:
        s = multi[0]
        lines.append(f'Most-covered story ({len(s["also"]) + 1} outlets): "{s["title"]}"')
    lines.append(f"Headline tone across {len(stories)} stories is {mood} ({pos} positive, {neg} negative).")
    tick: dict[str, int] = {}
    for s in stories:
        for t in s["tickers"]:
            tick[t] = tick.get(t, 0) + 1 + len(s["also"])
    hot = sorted(tick.items(), key=lambda kv: kv[1], reverse=True)[:12]
    if hot:
        lines.append("Companies in the headlines most: " + ", ".join(t for t, _ in hot[:5]) + ".")
    return {"themes": themes, "brief": lines, "mood": mood, "pos": pos, "neg": neg,
            "hot_tickers": [{"sym": t, "n": n} for t, n in hot], "labels": labels}


SNAP = [("^GSPC", "S&P 500"), ("^IXIC", "Nasdaq"), ("^DJI", "Dow"), ("^RUT", "Russell 2000"), ("^TNX", "10Y yield"),
        ("DX-Y.NYB", "Dollar (DXY)"), ("CL=F", "Oil (WTI)"), ("GC=F", "Gold"), ("BTC-USD", "Bitcoin"), ("^VIX", "VIX")]

DEMO = [
    ("BBG", "Markets", "Stocks edge higher as traders weigh the Fed's next move", ["fed", "stocks"]),
    ("WSJ", "Markets", "Treasury yields climb ahead of key inflation data", ["bonds", "inflation"]),
    ("CNBC", "Top news", "Chipmakers lead tech rally on AI spending outlook", ["ai", "stocks"]),
    ("FT", "Markets", "Dollar slips against the yen as rate gap narrows", ["fx"]),
    ("MW", "Top stories", "Oil prices fall as OPEC+ supply worries ease", ["energy"]),
    ("YF", "News", "Retailer shares slide after weaker holiday guidance", ["earnings"]),
    ("NYT", "Business", "Hiring slows but unemployment stays low, report shows", ["jobs"]),
    ("BBG", "Economics", "Central banks signal a slower pace of rate cuts next year", ["fed"]),
    ("WSJ", "Business", "Tech giant agrees to buy software maker in multibillion-dollar deal", ["deals", "ai"]),
    ("CNBC", "Markets", "Bitcoin rebounds as crypto funds see fresh inflows", ["crypto"]),
]


def demo_payload() -> dict:
    now = datetime.now(timezone.utc)
    stories = []
    for i, (src, sec, title, th) in enumerate(DEMO):
        stories.append({"title": title, "link": HOMEPAGES[src], "src": src, "outlet": OUTLETS[src][0], "section": sec,
                        "paywall": OUTLETS[src][1], "summary": "Sample headline. Live headlines appear when the news feeds can be reached.",
                        "time": (now - timedelta(minutes=25 * i + 5)).isoformat(), "themes": th, "tickers": [], "tone": tone(title),
                        "also": [], "score": 10 - i})
    return stories


def build_router(fetch_many, cached):
    router = APIRouter()

    def snapshot() -> tuple[list[dict], bool]:
        data, demo = fetch_many([s for s, _ in SNAP], period="1mo")
        out = []
        for sym, label in SNAP:
            df = data.get(sym)
            if df is None or len(df) < 2:
                continue
            c = df["Close"].dropna()
            last, prev = float(c.iloc[-1]), float(c.iloc[-2])
            out.append({"sym": sym, "label": label, "last": round(last, 3), "chg": round(last - prev, 4),
                        "pct": round((last / prev - 1) * 100, 2) if prev else None})
        return out, demo

    def load(hours: int) -> dict:
        t0 = time.time()
        with ThreadPoolExecutor(max_workers=len(FEEDS)) as ex:
            results = list(ex.map(fetch_feed, FEEDS))
        raw = [it for _f, items, _e in results for it in items]
        status: dict[str, dict] = {}
        for (code, outlet, section, _u, _p), items, err in results:
            s = status.setdefault(code, {"src": code, "outlet": outlet, "ok": 0, "failed": [], "items": 0})
            if items:
                s["ok"] += 1
                s["items"] += len(items)
            else:
                s["failed"].append(f"{section}: {err}")
        demo = not raw
        stories = demo_payload() if demo else build(raw, hours)
        stories.sort(key=lambda s: s["score"], reverse=True)
        try:
            snap, snap_demo = snapshot()
        except Exception as e:  # noqa: BLE001
            print("[news] snapshot failed:", e)
            snap, snap_demo = [], True
        summ = summarize(stories, [] if snap_demo else snap)
        print(f"[news] {len(raw)} items from {sum(1 for s in status.values() if s['ok'])} outlets in {time.time() - t0:.1f}s")
        return {"demo": demo, "stories": stories, "status": list(status.values()), "snapshot": snap, "snap_demo": snap_demo,
                "outlets": {c: {"name": n, "paywall": p, "home": HOMEPAGES.get(c)} for c, (n, p) in OUTLETS.items()},
                "updated": datetime.now(timezone.utc).isoformat(), "hours": hours, **summ}

    @router.get("/api/topnews")
    def topnews(hours: int = 24):
        hours = max(6, min(72, hours))
        return cached(f"topnews:{hours}", lambda: load(hours), ttl=300)

    return router
