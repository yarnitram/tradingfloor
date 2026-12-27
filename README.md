# Trading Floor · MEXC-first paper research

Open preview.html in a browser for a self-contained synthetic replay, or builder.html for the configuration editor. The demo uses invented prices, a fictional symbol and a deliberately constructed outcome. It is not a performance estimate.

## Windows launcher

With Docker Desktop running, double-click Start-TradingFloor.cmd from the extracted directory. It uses project tradingfloor and opens the local dashboard after a clean market scan. Refresh the dashboard to see new results. To stop it, run docker compose -p tradingfloor down in this directory. Discord is off in a clean install. No AI office is needed.

## Windows or Linux, Python 3.11+

From this folder run the following commands with your Python environment active.

    python -m pip install -r requirements.txt
    python -m unittest
    python app.py

Open data/demo/index.html. The demo requires the 4h profile and never uses exchange or Discord connections. Use the supplied default settings for the tests.

To test public market data once, run

    python app.py --market

Check the command output and data/market/index.html for errors. Use an accurate system clock. If your exchange is available, start ongoing scans with

    python app.py --market --watch

Refresh the HTML after a scan. Ctrl+C stops the process. The full journal is data/market/journal.csv. The dashboard embeds the latest 100 charts, with individual PNG and filtered JSON exports. SQLite stores closed candles and setup snapshots locally. Back up the data directory. Choose one running scanner per data directory.

## Docker Compose on a VM

With Docker running, execute from this folder

    docker compose -p tradingfloor up -d --build
    docker compose -p tradingfloor logs -f scanner

Open http://127.0.0.1:8787 on the host. For a remote VM forward its loopback port over SSH, for example ssh -L 8787:127.0.0.1:8787 user@vm-host. The dashboard has no login and serves the market data folder including the journal. Keep it private. Stop with docker compose -p tradingfloor down. Bind mounts keep the data. Docker and live feeds were not verified in the build environment.

## Alerts

No API keys or private exchange routes are used. Discord is disabled by default. To opt in, set DISCORD_WEBHOOK in the scanner environment to a private Discord channel webhook URL. For Compose use a local .env file containing DISCORD_WEBHOOK= followed by the URL, then recreate the scanner. Do not share this file. Enabling this sends new paper signals and chart images to that channel. Only watch mode sends. Historical backfill is suppressed. The latest state per setup per scan is posted, so several transitions in the same poll can collapse into one message. Failed deliveries retry for up to five minutes while current. Verify with a private test channel before relying on alerts.

## Strategy settings

Open builder.html to export a new settings.json, replace the file in this directory and restart. Keep existing versions in the list if you want their setups tracked. Config changes produce distinct strategy IDs. Start with MEXC BTC_USDT and ETH_USDT at 60-second intervals. Bybit is opt-in. Each venue runs independently. The editor supports variants of CRT. New strategy logic plugs into ENGINES in app.py. New data adapters plug into FEEDS in feeds.py and return chronological UTC-second Bar values. No AI credentials or agent runtime required.

CRT / optional confluence / entry profiles

- 1h / 5m / 1m
- 4h / 15m / 5m (default)
- 1d / 1h / 15m
- 1w / 4h / 1h

## Rules and assumptions to review

- Potential on a strict C2 sweep of the previous candle, detected on a poll. C3 must close strictly inside C1's body. If C2 already returned inside the body, C3 cannot break C2's swept-side wick. Two-sided C2 sweeps fail validation.
- Structure uses strict three-left, three-right pivots only after the third following close. Breaks through 15m use closing price and 1h or higher use wick extremes of completed candles. An initial directional break or reversal qualifies. A continuation updates protection only. The most recent confirmed opposite pivot becomes protected at a break. For classification only, a body over 60% of range is called MSS, otherwise CHoCH. Compare these conventions against marked charts.
- The earliest qualifying break from the sweep candle onward wins. Early signals touched on a subsequent bar before C3 closes are logged as missed and skipped. The signal candle cannot fill its own entry. One eligible setup per direction per CRT, no re-entry. A 4H Confirmed setup waits only through the next completed 4H candle for a break; Ready keeps the configured 24-hour entry window. Open trades have no time stop.
- Fib 1 is the confirmed origin pivot, 0 is the break candle wick. Entry .382, stop 1.05, target -2. Gross R assumes exact fills without fees, funding, gaps or slippage. A bar touching entry and target or both exits is flagged Ambiguous when event ordering is uncertain. Exits are evaluated on closed entry bars.
- Bias requires agreeing HH/HL or LH/LL, structure direction and intact protection. Otherwise Neutral. Bias covers downloaded timeframes. Optional gap tags use the most recent same-direction three-bar gap and inverted gap in the last 60 closed confluence bars. A close through the far edge flips a gap once, a second crossing retires it. These are context tags, no zone retest required. Snapshot at readiness or CRT close while waiting.
- This is a polling prototype. Intervals are approximate. Public feeds may be delayed, unsupported or unavailable. Initial history requests cover about 900 bars per interval. Replay uses up to 5000 saved bars per interval. Warm-up, long outages and exceptionally long trades can leave incomplete records. A gap in cached history stops scans for that symbol until resolved. Review feed errors, timestamps and the underlying exchange charts. No production uptime guarantees. Never use this for live execution.

## Files

engine.py implements strategy rules. feeds.py includes both public market adapters and a synthetic fixture. chart.py renders PNGs. app.py coordinates scans, persistence, dashboard generation and optional messages. dashboard.html is a template, open preview.html instead. The virtual AI office, other strategy families and fee-aware backtesting are outside this prototype.

## Public MEXC candle fallback

Each request starts at api.mexc.com. Network failures and selected server errors trigger a single attempt at api.mexc.co. The live scanner also checks candle freshness, continuity and prices. Inspect scanner logs for fallback use. Explicit API rejections, access denials, rate limits and certificate verification failures do not trigger a second host. The alternate endpoint was tested for public candles only. Never send account credentials to it.

## Private Debian deployment

Run the tracked release from /opt/tradingfloor/current using tradingfloor.service and a dedicated tradingfloor system account. Point the release data symlink to /var/lib/tradingfloor and install the Python requirements in /opt/tradingfloor/.venv. The service uses only public feeds and disables Discord. Access the loopback-only report with SSH local forwarding to 127.0.0.1:8787 on the server. Use only one scanner for the active journal. Stop the service before switching releases and back up SQLite first.
