# Amberline Terminal

A professional-style market terminal that runs in your web browser.
Free market data from Yahoo Finance (via the `yfinance` library). No accounts, no API keys.

## What's on screen

| Panel | What it shows |
|---|---|
| **S&P 500 Market Analyzer** | Index level, trend verdict (vs 50-day and 200-day averages), last golden/death cross, 1M/3M/YTD/1Y returns, distance from high, VIX fear gauge, sector breadth |
| **World Markets** | Dow, Nasdaq, Russell 2000, VIX, 10-year yield, FTSE, DAX, Nikkei, Hang Seng, gold, oil, bitcoin, with 30-day sparklines |
| **S&P Sectors** | The 11 sector funds ranked by 1D / 1M / YTD / 1Y performance |
| **Chart** | Price with 50-day and 200-day moving averages and volume. Line or candlesticks (toggle above the chart), hover for details, and **click and drag** across any stretch to see its $ and % change and how many days it covers |
| **S&P 500 + recent lookups** | The S&P 500, plus the last 8 tickers you looked up (remembered by your browser; CLEAR resets it) |
| **Key Stats** | Returns, volatility, max drawdown, 52-week range, Sharpe, market cap, P/E |
| **News** | Latest headlines for the selected ticker (click to open) |
| **Backtest** | "Own it while the fast average is above the slow average" strategy vs buy-and-hold: returns, CAGR, Sharpe, drawdown, trades, equity curve |

### FED & rates screen (type `FED` or press F2)

Fed funds target range and its history against the 2-year Treasury yield; the Treasury yield curve
(today vs 1 month and 1 year ago) with 2s10s and 3m10y spreads; a rough market-implied path for
rates from T-bill yields; the Fed's own projections (dot-plot medians for rates, unemployment,
inflation and GDP); CPI, core PCE, unemployment, payrolls, GDP; mortgage rates, the dollar and
credit spreads; how rate-sensitive assets move when the 10-year yield rises; official Fed press
releases and rate news. Economic data comes from FRED (St. Louis Fed), free with no key.

### Client screens: RADAR (F7) and STRESS (F8)

Built for client conversations. They use three fictional sample portfolios (a concentrated tech founder, an executive with company stock, a diversified family office), or holdings you type in (saved only in your browser). Everything is rule-based, with no paid data, AI service or API keys, and every screen is labeled illustrative, not investment or tax advice. Fund look-through uses Yahoo's top-10 holdings, with a saved copy in `data/client_snapshot.json` (refresh it with `python client.py`). Tax defaults: 20% federal long-term rate + 3.8% NIIT + 13.3% California, all editable.

## How to run it on a Mac

1. **Install Python** (one time only). Open the **Terminal** app and type `python3 --version`.
   If you see a version number like `Python 3.12.x`, skip ahead. Otherwise download and install
   Python from <https://www.python.org/downloads/>.
2. **Unzip** `amberline-terminal.zip` (double-click it in Downloads).
3. **Start it.** In Terminal, type the following and press Return:
   ```
   cd ~/Downloads/amberline-terminal
   bash start.command
   ```
   The first run takes about a minute to install its pieces. Your browser then opens to
   <http://127.0.0.1:8050>. If it doesn't, open that address yourself.
4. **Stop it** by clicking the Terminal window and pressing **Control + C**.

Next time, just repeat step 3. (You can also right-click `start.command` → **Open** to launch it
by double-clicking. macOS asks for confirmation the first time because the file is downloaded.)

Windows: double-click `start.bat`. Linux: `bash start.sh`.

## Using the command bar

Start typing anywhere and it goes into the command bar at the top. Press Enter.

| Type | Does |
|---|---|
| `AAPL` (any ticker) | Loads chart, stats, news, backtest for that stock |
| `SPX` or `MKT` | S&P 500 index |
| `TSLA 5Y` | Ticker with a chart period (1D 5D 1M 3M 6M 1Y 2Y 5Y 10Y). 1D shows today in 5-minute steps with a dotted line at yesterday's close |
| `LINE` / `CANDLE` | Switch the main chart between a line and candlesticks (also the buttons above the chart) |
| `BT 20 50` | Re-run the backtest as a 20-day / 50-day crossover (add a third number for years) |
| `FED` / F2 | Fed & rates screen (also `RATES`, `BONDS`, `MACRO`) |
| `MOST` / F3 | Biggest movers: top gainers, losers, most active, sector moves, unusual volume (S&P 500 or all US) |
| `ERN AAPL` / F4 | Earnings: next report date, consensus EPS & revenue, estimate trend, beat/miss history, stock reaction, calendar |
| `TSLA US EQUITY ERN` | Terminal-style syntax also works: ticker, optional `US EQUITY`, then a function (`ERN`, `EE`, `GP`) |
| `FX` / F5 | Currencies: US Dollar Index (DXY), USD vs 18 currencies, cross-rates matrix (`FXC`), converter. Type `EURUSD`, `USDJPY` or `DXY` to chart a pair |
| `TOP` / `N` / F6 | Top market news today from WSJ, FT, Bloomberg, CNBC, MarketWatch, Yahoo Finance, NYT and The Economist (their public RSS feeds): The Read (auto summary), market themes, stocks in the news, latest by outlet. Headlines open the original article. `TOP FED` filters by a word |
| `RADAR` / `CR` / F7 | Client News Radar for a portfolio of stocks and funds: news, unusual price moves and earnings dates touching those names (looking through funds to their top 10 holdings), ranked by importance to that portfolio, each with a plain-English "why it matters". `RADAR B` loads sample B; `RADAR NVDA 500000 VOO 1000000` sets your own holdings; EDIT HOLDINGS adds cost basis |
| `STRESS` / `SCEN` / F8 | Portfolio stress test: the same portfolio replayed through 2008, 2022, 2020, 2000-02 and late 2018 with real daily prices (stand-in funds for newer tickers), vs the S&P 500, time to get back to even, plus a simple tax-impact estimate (gains built in, tax-aware selling, concentration check, loss harvesting). `STRESS 2022` jumps to a scenario |
| `REFRESH` / F9 | Reload everything |
| `HELP` / F10 | Command list |

F1 S&P 500 · F2 FED · F3 MOST · F4 ERN · F5 FX · F6 TOP · F7 RADAR · F8 STRESS. (On a Mac laptop you may need to hold **fn**.)

## Notes

- Prices update on screen about every 30 seconds without reloading (Yahoo Finance: real-time for most US stocks, some indexes up to ~15 min delayed). Movers refresh every 1-2 minutes, news every 5.
- If the data feed can't be reached, the app shows an orange **DEMO DATA** banner and fills
  the screen with simulated prices so you can still see how it works. Check your internet and press F9.
- Backtests ignore trading costs, taxes and slippage. This is a learning tool, not investment advice.
- Port 8050 busy? Run `PORT=8060 bash start.command`.

## Running it online (Render)

The repo includes `render.yaml`, so it deploys as a free Render web service with no changes:
build `pip install -r requirements.txt`, start `uvicorn server:app --host 0.0.0.0 --port $PORT`.
On the free plan the site sleeps after about 15 minutes with no visitors, so the first visit
after that takes up to a minute to wake it.
