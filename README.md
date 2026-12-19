# Kalshi Tennis Alerts → iPhone

Pings your iPhone when any live Kalshi tennis match is in **set 2 or set 3** and a player hits **90%+**.
You get one alert per player per set. Tap it to open the match on Kalshi.

## 1. iPhone (2 min)
1. Install **ntfy** from the App Store (free).
2. Tap **+** and subscribe to a topic with a long random name, like `tennis-alerts-k8f3xq92`.
   Anyone who knows the name can see your alerts, so keep it secret.
3. Allow notifications when it asks.

## 2. Run the watcher (pick one)

**Option A – Free, runs 24/7 (GitHub)**
1. Create a **public** repo on github.com.
2. Upload `kalshi_tennis_alert.py` to the repo root.
3. Upload `tennis-alert.yml` to `.github/workflows/tennis-alert.yml`.
4. Go to Settings → Secrets and variables → Actions → **New repository secret**. Set the name to `NTFY_TOPIC` and the value to your topic.
5. Go to the Actions tab → *Kalshi tennis alerts* → **Run workflow**. After that it restarts every hour on its own.

**Option B – Any computer that stays on (Mac, PC, Raspberry Pi)**
```
NTFY_TOPIC=tennis-alerts-k8f3xq92 python3 kalshi_tennis_alert.py --test   # test push
NTFY_TOPIC=tennis-alerts-k8f3xq92 python3 kalshi_tennis_alert.py          # run
```

## Tweaks (environment variables)
| Variable | Default | Meaning |
|---|---|---|
| `THRESHOLD` | `90` | Percent that triggers an alert |
| `SETS` | `2,3` | Sets that count (e.g. `2,3,4,5` for Slams) |
| `PRICE_FIELD` | `last` | `last` = last trade price (the % Kalshi shows), `bid` = best Yes bid |
| `POLL_SECONDS` | `20` | How often it checks |

## Notes
- It only reads Kalshi's public data. No account, no API key, and it never trades.
- The set number comes from Kalshi's live score feed, which can lag a little or be missing on smaller ITF matches.
- Run `python3 kalshi_tennis_alert.py --dry-run` to see what it's doing without sending pushes.
