#!/usr/bin/env python3
"""
Kalshi Tennis Alert
-------------------
Watches every live tennis match on Kalshi. When a match is in set 2 or set 3
and either player's market hits 90% (90c) or higher, it sends a push
notification to your iPhone through the free ntfy app (https://ntfy.sh).

No Kalshi account or API key needed - it only uses Kalshi's public data.
Pure Python standard library, nothing to install.

Usage:
    NTFY_TOPIC=my-secret-topic python3 kalshi_tennis_alert.py          # run forever
    NTFY_TOPIC=my-secret-topic python3 kalshi_tennis_alert.py --test   # send a test push
    python3 kalshi_tennis_alert.py --dry-run                           # print only, no pushes
    python3 kalshi_tennis_alert.py --minutes 58                        # stop after 58 min

Settings (environment variables, all optional except NTFY_TOPIC):
    NTFY_TOPIC        your private ntfy topic name (make it long and random)
    NTFY_SERVER       default https://ntfy.sh
    THRESHOLD         default 90   (percent)
    SETS              default 2,3  (which sets count)
    PRICE_FIELD       default last (last = last trade price, bid = best yes bid)
    POLL_SECONDS      default 20
    STATE_FILE        default alert_state.json (remembers what it already alerted)
"""

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

API = "https://api.elections.kalshi.com/trade-api/v2"

NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "").strip()
NTFY_SERVER = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
THRESHOLD = float(os.environ.get("THRESHOLD", "90"))
SETS = {int(s) for s in os.environ.get("SETS", "2,3").split(",") if s.strip()}
PRICE_FIELD = os.environ.get("PRICE_FIELD", "last").lower()
POLL_SECONDS = int(os.environ.get("POLL_SECONDS", "20"))
STATE_FILE = os.environ.get("STATE_FILE", "alert_state.json")
MILESTONE_REFRESH_SECONDS = 300

# Event-ticker prefixes Kalshi uses for tennis match-winner events.
TENNIS_PREFIXES = (
    "KXATPMATCH", "KXWTAMATCH", "KXATPCHALLENGERMATCH", "KXWTACHALLENGERMATCH",
    "KXITFMATCH", "KXITFWMATCH", "KXTENNIS", "KXATP", "KXWTA", "KXITF",
)

DRY_RUN = "--dry-run" in sys.argv


def log(*a):
    print(datetime.now().strftime("%H:%M:%S"), *a, flush=True)


# ---------------------------------------------------------------- HTTP helpers
def get_json(path, params=None, retries=2):
    url = API + path
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)
    req = urllib.request.Request(url, headers={"Accept": "application/json",
                                               "User-Agent": "kalshi-tennis-alert/1.0"})
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < retries:
                time.sleep(2 + attempt * 3)
                continue
            log("HTTP", e.code, "on", path)
            return None
        except Exception as e:  # network hiccup
            if attempt < retries:
                time.sleep(2)
                continue
            log("Error on", path, "-", e)
            return None


def push(title, message, click_url=None, priority="high", tags="tennis"):
    if DRY_RUN or not NTFY_TOPIC:
        log("[PUSH]", title, "|", message, "|", click_url or "")
        return
    headers = {"Title": title.encode("utf-8"), "Priority": priority, "Tags": tags}
    if click_url:
        headers["Click"] = click_url
    req = urllib.request.Request(f"{NTFY_SERVER}/{NTFY_TOPIC}",
                                 data=message.encode("utf-8"),
                                 headers=headers, method="POST")
    try:
        urllib.request.urlopen(req, timeout=15).read()
        log("Pushed:", title)
    except Exception as e:
        log("Push failed:", e)


# ---------------------------------------------------------------- state
def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(state):
    # forget alerts older than 2 days
    cutoff = time.time() - 2 * 86400
    state = {k: v for k, v in state.items() if v > cutoff}
    try:
        with open(STATE_FILE, "w") as f:
            json.dump(state, f)
    except Exception as e:
        log("Could not save state:", e)
    return state


# ---------------------------------------------------------------- Kalshi data
def is_tennis(m):
    text = " ".join(str(m.get(k, "")) for k in ("type", "competition", "title")).lower()
    if "tennis" in text or "atp" in text or "wta" in text:
        return True
    tickers = (m.get("primary_event_tickers") or []) + (m.get("related_event_tickers") or [])
    return any(t.upper().startswith(TENNIS_PREFIXES) for t in tickers)


def fetch_tennis_milestones():
    since = (datetime.now(timezone.utc) - timedelta(hours=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
    out, cursor = [], None
    for _ in range(20):  # page cap
        params = {"limit": 500, "category": "Sports", "minimum_start_date": since}
        if cursor:
            params["cursor"] = cursor
        data = get_json("/milestones", params)
        if not data:
            break
        for m in data.get("milestones", []):
            if is_tennis(m):
                out.append(m)
        cursor = data.get("cursor")
        if not cursor:
            break
    # only keep ones that started already (or within a few minutes)
    now = datetime.now(timezone.utc)
    keep = []
    for m in out:
        try:
            start = datetime.fromisoformat(m["start_date"].replace("Z", "+00:00"))
            if start > now + timedelta(minutes=10):
                continue
        except Exception:
            pass
        keep.append(m)
    return keep


def fetch_live_data(milestone_ids):
    """Returns {milestone_id: details}."""
    result = {}
    for i in range(0, len(milestone_ids), 50):
        chunk = milestone_ids[i:i + 50]
        data = get_json("/live_data/batch", {"milestone_ids": chunk})
        if not data:
            # fall back to one-by-one
            for mid in chunk:
                d = get_json(f"/live_data/milestone/{mid}")
                if d:
                    ld = d.get("live_data") or d
                    result[mid] = ld.get("details") or {}
            continue
        items = data.get("live_datas")
        if items is None:  # unknown key name - take the first list in the response
            items = next((v for v in data.values() if isinstance(v, list)), [])
        for it in items:
            mid = it.get("milestone_id")
            if mid:
                result[mid] = it.get("details") or {}
    return result


LIVE_WORDS = {"live", "started", "inprogress", "in_progress", "ongoing", "interrupted"}


def is_live(details):
    st = str(details.get("status", "")).lower()
    wst = str(details.get("widget_status", "")).lower()
    return st in LIVE_WORDS or wst == "live"


def round_scores(details, side):
    """side 1 = competitor1/home, 2 = competitor2/away."""
    keys = (f"competitor{side}_round_scores", "home_round_scores" if side == 1 else "away_round_scores")
    for k in keys:
        if details.get(k):
            return details[k]
    return []


def current_set(details):
    """Work out which set is being played. Returns int or None."""
    cr = details.get("completed_rounds")
    if isinstance(cr, int):
        return cr + 1
    home, away = round_scores(details, 1), round_scores(details, 2)
    if not home and not away:
        return None
    done = sum(1 for e in home + away
               if isinstance(e, dict) and str(e.get("outcome", "")).lower() == "winner")
    return done + 1


def match_events(milestone):
    """Only the main match-winner event (skip set-winner side markets)."""
    main = (milestone.get("details") or {}).get("main_game_event_ticker")
    if main:
        return [main]
    evs = milestone.get("primary_event_tickers") or milestone.get("related_event_tickers") or []
    return [e for e in evs if "SETWINNER" not in e.upper()][:1]


def price_pct(market):
    """Yes price as a percent (0-100), from whichever fields the API returns."""
    names = ["last_price"] if PRICE_FIELD == "last" else ["yes_bid"]
    names += ["yes_bid", "last_price"]  # fallbacks
    for n in names:
        v = market.get(n + "_dollars")
        if v not in (None, ""):
            try:
                return float(v) * 100
            except ValueError:
                pass
        v = market.get(n)
        if v not in (None, ""):
            try:
                return float(v)  # legacy cents
            except ValueError:
                pass
    return None


def fetch_markets(event_ticker):
    data = get_json("/markets", {"event_ticker": event_ticker, "limit": 50})
    return (data or {}).get("markets", [])


def player_name(market):
    for k in ("yes_sub_title", "subtitle", "title"):
        if market.get(k):
            return market[k]
    return market.get("ticker", "?")


# ---------------------------------------------------------------- main loop
def run(max_minutes=None):
    if not NTFY_TOPIC and not DRY_RUN:
        log("NTFY_TOPIC is not set - printing alerts instead of pushing.")
    log(f"Watching Kalshi tennis: sets {sorted(SETS)}, threshold {THRESHOLD:.0f}%, "
        f"price={PRICE_FIELD}, every {POLL_SECONDS}s")
    state = load_state()
    milestones, last_refresh = [], 0
    stop_at = time.time() + max_minutes * 60 if max_minutes else None

    while stop_at is None or time.time() < stop_at:
        loop_start = time.time()
        try:
            if time.time() - last_refresh > MILESTONE_REFRESH_SECONDS or not milestones:
                milestones = fetch_tennis_milestones()
                last_refresh = time.time()
                log(f"{len(milestones)} tennis matches today/recent")

            by_id = {m["id"]: m for m in milestones if m.get("id")}
            live = fetch_live_data(list(by_id))
            live_count = 0

            for mid, details in live.items():
                if not is_live(details):
                    continue
                live_count += 1
                s = current_set(details)
                m = by_id.get(mid, {})
                if s not in SETS:
                    continue
                for ev in match_events(m):
                    markets = fetch_markets(ev)
                    prices = [p for p in (price_pct(x) for x in markets) if p is not None]
                    log(f"  {m.get('title', ev)} | set {s} | top {max(prices) if prices else '?'}%")
                    for mk in markets:
                        if str(mk.get("status", "active")).lower() not in ("active", "open"):
                            continue
                        p = price_pct(mk)
                        if p is None or p < THRESHOLD:
                            continue
                        key = f"{mk.get('ticker')}|set{s}"
                        if key in state:
                            continue
                        state[key] = time.time()
                        name = player_name(mk)
                        title = f"🎾 {name} at {p:.0f}% — Set {s}"
                        msg = f"{m.get('title', ev)}\nSet {s} in progress. {name} is {p:.0f}¢ on Kalshi."
                        push(title, msg, click_url=f"https://kalshi.com/events/{ev}")
                    time.sleep(0.15)  # be gentle with rate limits

            state = save_state(state)
            log(f"{live_count} live — checked")
        except Exception as e:
            log("Loop error:", e)

        time.sleep(max(1, POLL_SECONDS - (time.time() - loop_start)))


if __name__ == "__main__":
    if "--test" in sys.argv:
        push("🎾 Kalshi tennis alert test", "If you see this, your iPhone alerts are working.",
             click_url="https://kalshi.com/sports/tennis")
        sys.exit(0)
    mins = None
    if "--minutes" in sys.argv:
        mins = float(sys.argv[sys.argv.index("--minutes") + 1])
    run(mins)
