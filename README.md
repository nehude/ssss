# Kalshi Tennis + Basketball Alerts → iPhone

Watches every live Kalshi tennis match about every 10 seconds and sends ntfy push notifications.

Currently on:

| Alert | When |
|---|---|
| 🎾 Tennis 90%+ | A player is 90%+ in set 2 or 3 |
| 🎾 Tennis 80%+ | A player is 80%+ in set 2 or 3 (only the 90% alert is sent if both trigger at once) |
| 🏀 Basketball 85%+ | NBA, NCAA men's or NCAA women's team at 85%+ in Q2, Q3, Q4, OT (NCAA men: 2nd half or OT). One alert per team per quarter/half |
| 📊 Daily recap | 10 AM Central: last 24h of alerts and each alert type's all-time record |

Also available (add to `ALERTS`): `swing`, `comeback`, `collapse`, `decider`, `tiebreak`, `closer`, `matchpt`.

## Tracking
Every alert is saved to `data/alerts.csv` with its price, then filled in with whether that player won.
The recap shows the profit or loss per contract if you had bought the player in each alert, after an estimated Kalshi fee.
For swing alerts that's the player who rose, for "favorite in trouble" it's the favorite who dropped, and for deciding sets and tiebreaks it's whoever was favored at the time.

## Settings
Change these by adding `env:` entries in `.github/workflows/tennis-alert.yml`:
`ALERTS` (default `high90,high80,bb85`), `BB_LEVEL` (85), `BB_LEAGUES` (NBA,NCAAMB,NCAAWB), `HIGH_A` (90), `HIGH_B` (80), `SETS` (2,3),
`SWING_POINTS` (20), `SWING_MINUTES` (5), `COMEBACK_FROM`/`COMEBACK_TO` (30/60), `COLLAPSE_FROM`/`COLLAPSE_TO` (85/50), `RECAP_HOUR` (10).

To send a test push or a recap right away: Actions → Kalshi tennis alerts → Run workflow, then tick the box you want.

The watcher only reads Kalshi's public data and never trades. Past results don't predict future ones.
