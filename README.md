# Kalshi Tennis Alerts → iPhone

Watches every live Kalshi tennis match about every 10 seconds and sends ntfy push notifications.

| Alert | When |
|---|---|
| 🎾 90%+ | A player is 90%+ in set 2 or 3 |
| 🎾 80%+ | A player is 80%+ in set 2 or 3 (only the 90% alert is sent if both trigger at once) |
| ⚡ Big swing | A player's price jumps 20+ points within 5 minutes |
| 🔥 Comeback | A player who opened under 30% climbs over 60% |
| 🚨 Favorite in trouble | A player who opened at 85%+ falls under 50% |
| 🎯 Deciding set | Set 3 (or set 5 in best-of-5, or a doubles match tiebreak) starts |
| 🎾 Tiebreak | A set reaches 6–6 |
| 🏆 Match point | Match point, including tiebreaks, doubles match tiebreaks and no-ad deciding points |
| 🏁 One game from winning | A player leads 5-0 to 5-4 (or 6-5) in the set that would win them the match |
| 📊 Daily recap | 10 AM Central: the last 24h of alerts, 90%+ results, and each alert type's all-time record |

## Tracking
Every alert is saved to `data/alerts.csv` with its price, then filled in with whether that player won.
The recap shows the profit or loss per contract if you had bought the player in each alert, after an estimated Kalshi fee.
For swing alerts that's the player who rose, for "favorite in trouble" it's the favorite who dropped, and for deciding sets and tiebreaks it's whoever was favored at the time.

## Settings
Change these by adding `env:` entries in `.github/workflows/tennis-alert.yml`:
`ALERTS` (default `high90,high80,swing,comeback,collapse,decider,tiebreak,closer,matchpt`), `HIGH_A` (90), `HIGH_B` (80), `SETS` (2,3),
`SWING_POINTS` (20), `SWING_MINUTES` (5), `COMEBACK_FROM`/`COMEBACK_TO` (30/60), `COLLAPSE_FROM`/`COLLAPSE_TO` (85/50), `RECAP_HOUR` (10).

To send a test push or a recap right away: Actions → Kalshi tennis alerts → Run workflow, then tick the box you want.

The watcher only reads Kalshi's public data and never trades. Past results don't predict future ones.
