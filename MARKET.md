## Market watch (separate paper research service)

### Separate 1D CRT paper strategy

Market Watch also scans a separate daily CRT across the futures universe. Open `/daily` on the same dashboard to see its current Confirmed, Ready and Open setups and recent paper outcomes. C1 is the daily reference with body at least 1× prior daily Wilder ATR(14). C2 sweeps one C1 extreme and closes strictly inside C1 body; fully closed C3 must also close strictly inside that body. A live daily candle never qualifies, and a sweep of the opposite C1 extreme before entry rejects the setup. The scanner searches closed 15m CHoCH or MSS breaks from the C1 sweep onward. An early break activates Ready only when C3 closes validly and its 0.382 limit has not been touched meanwhile; a later break can also activate Ready. Entry, SL and TP1 use logarithmic fib interpolation. TP1 at −2 remains the full paper exit; TP2 is the opposite C1 boundary (CRH for long, CRL for short) and a touch after fill is a milestone, not an exit. A 1h FVG or iFVG is recorded as context and does not block the trigger. The daily entry window lasts 48 hours from C3 close. Daily paper records use a separate journal cohort, while alerts use the existing CRT and results webhooks; the Discord text and charts identify the 1D timeframe. Daily candle history is cached from MEXC and rolled from 15m bars when available. Missing daily history is reported on the daily page without stopping the existing 4H scan. The updated daily settings start a new forward paper cohort; older trades retain their stored levels.

The `/daily` page shares the 4H dashboard layout and controls. It has the same pair list, search and stage filters, interactive CRT range chart, browser alerts, scan health, paper journal, performance tables and trade timeline. Its chart tabs are 1D, 1H and 15M. Daily rows, totals, notifications and journal data are drawn only from the daily CRT cohort; the historical 4H strategy lab is hidden there because its snapshots are not daily results.

Use Python 3.11+ with requirements-market.txt. Run python market_history.py once to seed a separate cache under data/market-v2, then python market_monitor.py from the same working directory. The seed is optional. Keep one writer per cache. Debian service settings are in tfmarket.service. Use SSH local forwarding to 127.0.0.1:8789. The scanner itself has no public listener or order integration.

## Dark System paper strategy

Market Watch also runs a separate forward paper journal for 1H, 2H and 4H Point A setups. The higher candles are assembled from already cached closed 5m bars, so this adds no exchange requests. An old high or low is a strict swing with five full candles on either side; the swing becomes available only when the five right-hand candles close. Point A first wicks beyond the latest confirmed swing. A later closed 5m candle can confirm CHoCH by wick or close beyond the latest confirmed opposite swing. The Point A extreme is updated until CHoCH; if a new extreme and CHoCH happen within the same 5m candle, the setup is skipped because their order is unknown.

The paper limit is the 0.382 retracement from the broken swing toward Point A. The stop is one observed price tick beyond Point A and the target is 2.85 times initial risk. Price precision is inferred from the latest 200 closed 5m bars. CHoCH must occur within 24 hours of Point A, and an unfilled limit expires 24 hours after CHoCH. Filling starts with the next 5m candle. The separate journal starts forward when this release first runs; earlier cached candles supply swing context but do not create past paper entries. Its Discord routing is separate from CRT rules and channels.
The strategy has its own dashboard at `/sweep`, linked from Market Watch. The page shows all-time forward paper counts by timeframe and matches from the last complete search. Its pair, timeframe and status filters query the full forward journal, returning the latest 100 matches and a total count. The setup chart spans Point A through CHoCH instead of centering on Ready alone. `/sweep.json` returns the separate paper summary; `/sweep/trades.json` performs the filtered journal search. CRT alerts and their journal stay on the Market Watch page. Optional `TFMARKET_DARK_WEBHOOK` receives Ready and Open paper transitions; `TFMARKET_DARK_JOURNAL_WEBHOOK` receives TP, SL, Expired, Ambiguous and Gap. Store these only in the private VPS environment file. Each channel has its own durable delivery scope and the existing ten-minute freshness window. Dark System alerts include the setup levels and an image from closed cached candles. If the cache is unavailable, the alert falls back to text. The dashboard provides the selectable 5m chart.

The live scanner searches 1H, 2H and 4H on every successful futures-pair cycle. It uses cached native 1H and 4H history for confirmed five-candle swings, and builds 2H from complete 1H candles; 5m candles still determine the sweep, CHoCH and paper lifecycle. If optional 1H history is unavailable, 1H and 2H fall back to the shorter 5m context. A zero last-scan match means the rules found no setup in the available window, while the separate forward totals count only setups recorded since activation.

Run `python sweep_audit.py --root data/market-v2` for a read-only replay of the cached 5m window across the discovered futures markets. The audit reports separate setup counts and realized gross and estimated net R. It does not write to either paper journal or send alerts. Its short cached window is not a performance estimate for future trades.

## Optional public IP dashboard access

Keep the scanner bound to `127.0.0.1:8789`. A separate Caddy reverse proxy serves the dashboard publicly on HTTPS port 443 without a login. The template in `deploy/Caddyfile.public-ip.example` uses a Let's Encrypt short-lived certificate for a public IP address. Replace the public IP in the private VPS Caddyfile. Open TCP 443 in the Lightsail IPv4 firewall; do not expose 8789. Confirm the public URL returns 200 over verified HTTPS. Anyone with the address can view the dashboard. A static Lightsail IP avoids losing the address and certificate after a stop/start. SSH forwarding remains an alternative.

Discovery refreshes hourly. It retains the last valid inventory on errors and filters enabled USDT perpetual contracts. One MEXC public ticker stream merges partial updates. Reported sweeps are provisional and brief intrabar moves may only appear after candle reconciliation. The worker refreshes small candles in a paced queue after each five-minute boundary. It rolls closed five-minute bars into the larger frames, with native timeframe history for initialization and gap recovery. Check scan ages and unavailable rows. The server retains 900 bars per timeframe per contract. Newly listed symbols must warm up first.

The dashboard shows each current four-hour reference high and low, its range divided by the prior Wilder ATR(14), and current provisional sweeps. Filters change the view only. The scanner uses the first strategy in the release settings and the existing 4h CRT rules. It stores observed transitions for Confirmed, Ready and Open in signals.db. Long-running setups can roll out of the replay window. Do not combine this research feed with the BTC and ETH journal or treat this feed as an execution record.

The 4H scanner now starts searching closed 5m CHoCH/MSS breaks at the C1 sweep. C2 and C3 must both close strictly inside the C1 body before the setup becomes Confirmed or Ready. An earlier break is saved until C3 validation, and its 0.382 limit is considered missed if a later closed 5m candle touched it before validation; a later qualifying break may still be used. Ready is stamped at C3 close or the later break close, whichever comes last. The 4H entry, stop, target and displayed 0.618 reference use logarithmic price interpolation between the break origin and wick. The Market Watch chart and Discord CRT panels use logarithmic vertical price spacing for positive prices. This changed the 4H setup levels and started a new paper cohort; earlier journal trades keep their original levels.

For current 4H and 1D CRT setups, TP1 remains the full paper exit at logarithmic fib −2. TP2 is the opposite C1 boundary: CRH for longs, CRL for shorts. Both levels appear on the dashboard and Discord cards. A post-fill TP2 touch is saved and sent as a milestone to the results channel; the paper position remains Open until TP1 or SL. The journal records which target was touched first. If both are touched in one 5m candle and their order cannot be inferred from price geometry, it says order unknown. TP2 can lie behind entry or on either side of TP1; it is a reference boundary, not a guaranteed second profit exit. Older cohorts retain their stored target rules.

## Phase 6 chart view

Select a paired market and choose a specific setup or the current range. The shaded blue and amber intervals represent the reference and sweep candles. Setup centers the selected event, Latest jumps to the right edge. OHLC comes from the cached bars and the quoted ticker is separate. Stage ranking puts Ready before Open and Confirmed. Entry distance uses the absolute relative price gap for Ready setups with ticks less than a minute old. No profitability score is implied.

Alerts start off. Enabling them watches the full market for new setup states while connected. Desktop alerts require browser permission. In-tab history keeps up to 30 recent changes. Alerts are best effort, reset on reload, and do not backfill long disconnections. Access the mobile layout through a private SSH tunnel on the viewing device. Do not expose the unauthenticated listener publicly.

## Phase 7 forward paper journal

Expand Paper journal under the contract totals. Each strategy configuration starts a separate MEXC 4H cohort in signals.db. Only signals with Ready time at or after cohort creation qualify. The first observed levels are frozen. One record per symbol and setup survives restarts and replay rollover. Results use closed five-minute bars, so chart states can lead the journal. Missing bars produce Gap. Open or pending records over 15 minutes behind are flagged stale, including delistings. Same-bar entry and target, or stop and target, are ambiguous. Win rate counts only TP and SL. Gross R excludes fees, slippage and funding. No orders are placed.

Discord is optional and independent of the original scanner. With permission, configure TFMARKET_DISCORD_WEBHOOK in a root-only /etc/tfmarket-discord.env on the VPS and restart tfmarket. Never commit the URL. Best-effort digests summarize fresh changes within ten minutes. See Phase 9 for delivery timing and retry behavior. Remove the variable and restart to disable.

## Phase 8 performance

Expand Performance by group. Switch between pair, direction, CRT reference range divided by prior 4H Wilder ATR(14), and fixed Ready-time UTC windows. Asia runs 00–08, Europe 08–16 and Americas 16–24. These are descriptive buckets independent of daylight saving. New journal records freeze ATR. Older records without a stored ratio remain Unknown. The pair search applies only to this table.

All calculations cover the current strategy cohort since journal activation, including records outside the recent 50. Setups include all states. Closed counts only TP and SL. Gross R sums their risk multiples and average R divides by closed count. A dash means no resolved sample. An asterisk flags 1–29 outcomes as a small sample, not a confidence test. None of these groupings affect scanning or orders.

## Phase 9 scan and alert timing

The 5m scan keeps the prior request pace and validation. Each worker reuses verified HTTPS connections during a cycle. Overdue snapshots older than ten minutes come first, then Ready/Open markets, then other pairs by age. CPU seconds and elapsed seconds are available in market.json health.

When Discord is configured, committed journal changes wake a separate worker. It coalesces pending states per setup for three seconds and sends up to eight at a time. A 429 pauses delivery for a minute before retry. Other failures do not retry because receipt can be uncertain. In-memory queue capacity is 2048 setups. Oldest overflow, expired changes and failed batches count as skipped. Pending alerts do not survive restart. The journal remains durable. Signals still depend on candle reconciliation, not instantaneous price ticks.

## Phase 10 scanner health

Expand Scanner health for the last 12 scans and summary statistics over up to 288 completed scans stored in signals.db. Timing starts at Phase 10. Duration includes worker and journal processing. CPU is process CPU time, not an AWS credit measurement. The 95th percentile uses nearest rank. Stale and unavailable are current snapshot counts. Discord queue counts pending setups, excluding requests already in flight. Delivery status and counters are per service run.

## Phase 11 Discord charts

The alert worker renders a PNG for each eligible setup from the local candle cache. Ready, Open, TP, SL, Expired and Ambiguous updates retain the existing batching and freshness rules. The chart uses closed 5m and 15m bars at the update, plus the 4H view at CRT confirmation. It shows the stored levels, C1 range / prior ATR(14), and bias and zones frozen at Ready. Old setups may lack context. Timestamps are Manila time. No exchange request or disk image archive is required.

Gap, missing history or failed rendering falls back to text for that event. A rejected multipart request with HTTP 400 or 413 gets a single text-only fallback. Rate limits use the existing backoff. Successful attachment counts appear in the tfmarket service journal without webhook details. Install requirements-market.txt before starting.

## Phases 12–14 · Lifecycle, recovery and trade timeline

Discord messages summarize each setup from Ready through entry and closure. Manila time marks the most recent event. A first-alert link appears on later updates once Discord has returned a message ID and the server/channel are known. Batches share a message, and multiple changes before delivery collapse into the latest state with prior milestones. No backfill of old Discord messages. Gross R excludes costs.

The SQLite delivery table supersedes the in-memory queue described in Phase 9. The monitor commits pending work with the trade. One background sender claims up to eight fresh setups within the text budget. It saves first and latest links per setup, strategy and webhook scope. Queued alerts survive restart for up to ten minutes from the event. A 429 requeues. Interrupted sends become Uncertain on startup and do not automatically resend. Non-rate-limit errors do not trigger a second POST, except for Phase 11 attachment rejection fallback. Delivery status refers to the latest transition. An expired alert differs from an expired trading setup. Changing the webhook starts a separate delivery history.

Expand Trade timeline on the private dashboard. Search a symbol, filter by status and page through 25 setups at a time. The timeline uses recorded Ready, fill and final timestamps in UTC. It refreshes every 15 seconds while open. No receipt means the current destination has no saved record for that setup. The first saved receipt for a pre-upgrade trade may be its fill or closure.

## Phase 15 estimated after-cost performance

Expand After costs to switch between distinct fills (default) and all setups. Only TP and SL are resolved. Multiple references with identical symbol, direction, fill candle and entry/SL/TP levels count once in distinct mode. Group tables continue counting all setups. The timeline shows the cost components for each closed setup. Discord and stored R remain gross.

The paper_costs settings apply to the entire displayed history. Fees and slippage apply to both entry and exit notional. Signed funding is prorated on entry notional from the recorded fill candle close until exit, using an eight-hour interval. A positive assumption charges longs and credits shorts. These are estimates, not exchange bills. Changing assumptions recomputes history without changing the strategy cohort.

Each result uses one risk unit equal to the absolute entry-to-stop distance. Cumulative net R starts at zero. Results closing at the same timestamp are added together before measuring the decline from the running peak. Maximum drawdown is the largest such decline in R, excluding open positions and intrabar movement. No sizing, compounding, capital constraints or margin simulation. The chart uses up to 120 evenly sampled closing observations. Statistics use every close.

## Phase 16 strategy comparison lab

Expand Strategy comparison lab. Combine a 4H reference high-low / prior Wilder ATR(14) minimum (inclusive, zero disables), aligned 4H or 15m bias or both, and 15m FVG, iFVG or either. Press Compare for a new read-only snapshot. The initial 1.5× is an example. No live settings, trade records or notifications change. Only setups observed in the current forward cohort are available. This cannot reconstruct signals the live strategy never recorded.

All CRT uses the full cohort. Each eligible baseline excludes setups missing a required tag before that filter is applied. Neutral is known and unaligned. An empty zone map is known and has no zone. Metadata comes from Ready. Setup counts include pending trades. Closed metrics deduplicate fills after applying the filter and use TP / (TP + SL), estimated net R, average net R and maximum realized drawdown as in Phase 15. Delta compares average net R to that rule's eligible baseline. Overlapping filters and small samples cannot establish an edge. No rule is promoted automatically.

## Phases 17–19 historical comparisons and CSV

In Strategy comparison lab choose Sample and press Compare. The default remains the forward journal. Replay files live in data/market-v2/research outside Git. No replay writes to the scanner journal, contacts exchanges or triggers Discord. Snapshot creation is manual. The server reads only four allowlisted JSON files.

Run python historical_lab.py archive from the source checkout with the cached BTC and ETH 5m MEXC files. Transfer early.json, middle.json and late.json to the research directory. Each replay uses a seven-day warm-up and independent closed-bar cutoff. Scoring windows are 7 Feb–6 Aug, 13 Aug–11 Nov, and 18 Nov–18 Dec 2026 in UTC with ends excluded. This covers 300 scored days with gaps. The archives were analyzed before and do not constitute unseen validation. The 15m and 4H candles are aggregated from complete 5m bars. Continuous historical replay can differ from the rolling live cache.

Run python historical_lab.py recent as the service user from its working directory for a separate frozen 48-hour snapshot ending at the last complete 4H boundary. Current inventory introduces survivorship bias. The job uses existing caches and excludes invalid or incomplete histories. The dashboard shows coverage. This sample can overlap the archives and should not be added to them.

Setups require a sweep starting inside the window and Ready before its end. Open, expired, ambiguous and pending states are excluded from resolved returns. No trades carry across boundaries. The lab applies Phase 16 rules to saved setup tags. The CSV includes all qualifying Ready records before filtering, their custom match flag and counted_custom_close for resolved, deduplicated matches. Sum net_R only for rows where counted_custom_close is True. All returns are estimated risk units before portfolio constraints.

## Portrait Discord alerts

Discord CRT cards now use the Market Watch website palette: dark navy panels, teal brand accents, coral down candles, amber entry and sweep highlights, and muted blue CRT boundaries. The chart values and alert routing are unchanged.
Ready and later cards show the forming successor 4H candle when closed 5m bars exist at the event time. It is labeled LIVE / PARTIAL and is aggregated only from 5m bars already closed by that alert. C1, C2 and C3 are the fixed CRT reference, sweep and validation candles. Confirmed cards show all three closed 4H candles; the partial successor does not change setup qualification.

The all-futures sender uses a 1080 × 1350 Trading Floor card with a 5m execution chart, stop and target shading, setup notes and bias at Ready. The 4H CRT and 0.382 entry rules are unchanged. The 0.618 level is a visual reference derived from the original swing and confirmation wick. R:R is gross from stored prices. The last closed 5m candle at the event supplies the displayed close and distance. EMA200 starts with a 200-bar mean, uses subsequent cached closes and is omitted when history is short. Bias alignment, zones and warnings are descriptive only. No external grade or win statistics are imported.

The CRT Discord execution chart now shows 48 wider closed candles and a bordered shaded position box. Horizontal fib guides and labels sit inside that box for wick 0, swing 1, 0.382 entry, 0.618 reference, 1.05 stop, −2 TP1 and the C1-boundary TP2. The 4H and 1D dashboard charts use the same position box and guides when a setup with levels is selected. These are display changes only; the stored setup prices and paper outcomes are unchanged.

Chart rendering stays on the delivery worker. Batches reserve space for the extra context. Missing cache still permits text delivery. The original BTC/ETH service and its separate renderer are unchanged.

## Discord routing and 4H panels

The optional `TFMARKET_WATCH_WEBHOOK` receives two stages for every non-doji C1 body at least 1× prior 4H Wilder ATR(14): Reference when C1 closes, and Swept only after C2 crosses C1 high or low and the first subsequent closed 5m candle closes strictly inside C1's body. The Swept alert includes the C1 body bounds, return close, and a provisional 4H chart built only from closed 5m candles. A sweep remains provisional; both C2 and C3 must fully close inside C1 body to become Confirmed. Each stage has a separate durable delivery scope. The 10-minute freshness window and clean-start cutoff prevent old references and sweeps from being sent after a restart. Store the webhook only in the private VPS environment file.

The optional TFMARKET_CRT_WEBHOOK receives Confirmed, Ready and Open for reference range divided by prior 4H Wilder ATR(14) >= 2 before rounding. These stages have separate durable queue rows. TFMARKET_RESULTS_WEBHOOK receives TP, SL and Expired for all ATR values, including confirmed ranges expiring without a valid entry. The original channel retains other existing events including Ready and Open below the threshold or without ATR. No new low-ATR Confirmed alerts. Both variables use the same private environment file as the original webhook. The existing ten-minute alert freshness window remains in effect.

Confirmed cards show only the closed 4H range and actual sweep. Once levels exist the card adds the 5m execution view. C1 high and low are drawn from the setup. C2 sweep is the closed 4H high for shorts and low for longs. No synthetic entry levels are used. If candles are missing, text delivery remains available. No threshold is applied to scanning or journal eligibility.

## Current ATR convention for Market Watch

This supersedes the earlier range-based filter. Use abs(C1 close minus open) divided by Wilder ATR(14) from completed 4H candles before C1. C1 wicks do not count toward the numerator. Prior true ranges remain standard. The ≥2× Discord comparison uses the raw value. Sweep detection, high and low labels, the 0.382 entry and result routing remain unchanged.

Historical snapshots for this convention live in research-body. Legacy range snapshots remain in research. At startup the current forward cohort is converted once, preserving range_atr and all trade fields. An unmatched candle yields an unknown body score. The independent original BTC/ETH scanner is unchanged.

## Clean-start boundary

Both services honor a new_since file in their own active journal folder containing UTC epoch seconds. This survives restarts. Loaded candles provide indicator context but setups confirmed before the cutoff cannot reappear in the paper journal, active alerts or scanner. A current candle can still produce a new confirmation after the boundary. Historical sample options stay hidden when their snapshots are absent. Explicitly rebuilding research is separate from rebuilding live market candles.

CRT confirmation requires a three-candle sequence: C1 is the reference, C2 sweeps one C1 extreme and closes strictly inside C1's body, and C3 also closes strictly inside C1's body. C3 must be a fully closed 4H candle; a live/partial candle never qualifies. C3 taking the opposite C1 extreme rejects the CRT even if it returns inside the body. Confirmed is emitted only at C3 close; 5m entry signals before that close are ignored. The entry window begins at C3 close. Equal body edges fail validation. This changes setup selection for both services and starts with the deployed release. Older paper positions retain their recorded lifecycle and historical snapshots must be regenerated to reflect the rule.

After confirmation, a setup without a filled entry becomes Failed CRT if a closed 5m candle crosses the opposite C1 extreme: above C1 high for a long or below C1 low for a short. The same rule applies while the paper entry is Ready, before checking a fill on that candle; if both happen in one 5m candle, the setup is rejected because their order is unknown. A filled Open trade continues to its normal SL/TP outcome. Existing Ready paper rows are reconciled against available 5m history on the first scan after deployment. Failed CRT is routed to the results webhook and excluded from active setup cards and new paper candidates.
A reference candle whose open equals its close is skipped because it has no body for a body-close confirmation.
Every 4H CRT reference now requires an absolute C1 close-to-open body of at least 1× the prior completed 4H Wilder ATR(14), before rounding. The scanner rejects smaller references before a sweep can become a setup. A larger configured `min_reference_atr` still raises the floor. Existing paper positions continue to be tracked in the same cohort; the gate applies to new references. Regenerate historical snapshots before using them to estimate this rule's performance.
Older sub-1× paper positions may still fill after deployment. Their Ready and Open Discord stages, including previously queued messages, are suppressed; their TP or SL remains in the results channel to preserve the paper audit trail. Already sent Discord messages cannot be retracted by this scanner.

## 4H close-line confluence research

Ready setups now record `confluence_4h` for paper analysis. Strict two-bar swing highs and lows use only the 4H closing-price line and require two closed bars to the right. Support is the nearest confirmed swing low at or below entry; resistance is the nearest confirmed swing high at or above entry. A trendline connects the last two confirmed lows for longs or highs for shorts and projects their line to Ready. The stored level and distance in standard 4H ATR units are descriptive, with `aligned` and `supporting` flags for the trendline. Missing history or pivots yields null. Current CRT qualification, entry, Discord routing and trade outcomes do not use these tags. Historical lab replays must be regenerated to contain them; older saved snapshots remain unchanged.
