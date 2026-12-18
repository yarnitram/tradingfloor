## Market watch (separate paper research service)

Use Python 3.11+ with requirements-market.txt. Run python market_history.py once to seed a separate cache under data/market-v2, then python market_monitor.py from the same working directory. The seed is optional. Keep one writer per cache. Debian service settings are in tfmarket.service. Use SSH local forwarding to 127.0.0.1:8789. There is no public listener, webhook or order integration.

Discovery refreshes hourly. It retains the last valid inventory on errors and filters enabled USDT perpetual contracts. One MEXC public ticker stream merges partial updates. Reported sweeps are provisional and brief intrabar moves may only appear after candle reconciliation. The worker refreshes small candles in a paced queue after each five-minute boundary. It rolls closed five-minute bars into the larger frames, with native timeframe history for initialization and gap recovery. Check scan ages and unavailable rows. The server retains 900 bars per timeframe per contract. Newly listed symbols must warm up first.

The dashboard shows each current four-hour reference high and low, its range divided by the prior Wilder ATR(14), and current provisional sweeps. Filters change the view only. The scanner uses the first strategy in the release settings and the existing 4h CRT rules. It stores observed transitions for Confirmed, Ready and Open in signals.db. Long-running setups can roll out of the replay window. Do not combine this research feed with the BTC and ETH journal or treat this feed as an execution record.

## Phase 6 chart view

Select a paired market and choose a specific setup or the current range. The shaded blue and amber intervals represent the reference and sweep candles. Setup centers the selected event, Latest jumps to the right edge. OHLC comes from the cached bars and the quoted ticker is separate. Stage ranking puts Ready before Open and Confirmed. Entry distance uses the absolute relative price gap for Ready setups with ticks less than a minute old. No profitability score is implied.

Alerts start off. Enabling them watches the full market for new setup states while connected. Desktop alerts require browser permission. In-tab history keeps up to 30 recent changes. Alerts are best effort, reset on reload, and do not backfill long disconnections. Access the mobile layout through a private SSH tunnel on the viewing device. Do not expose the unauthenticated listener publicly.
