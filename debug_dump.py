import sys; sys.argv += ["--dry-run"]
import kalshi_tennis_alert as k
k.DRY_RUN = True
k.run(0.6)
