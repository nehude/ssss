#!/usr/bin/env python3
"""
Kalshi Tennis Alerts
--------------------
Watches every live tennis match on Kalshi (public data, no account needed) and
pushes iPhone notifications through ntfy (https://ntfy.sh).

Basketball (NBA, NCAA men's, NCAA women's):
  bb85      a team is 85%+ in Q2, Q3, Q4 or overtime (2nd half or OT for NCAA men)

Tennis alerts (turn any on/off with the ALERTS setting):
  high90    a player is 90%+ in set 2 or 3
  high80    a player is 80%+ in set 2 or 3
  swing     a player's price jumps 20+ points within 5 minutes
  comeback  a player who opened under 30% climbs over 60%
  collapse  a player who opened at 85%+ falls under 50%
  decider   the deciding set starts (set 3 in best-of-3, set 5 in best-of-5)
  tiebreak  a set reaches 6-6
  matchpt   match point, including tiebreaks and doubles deciding points
  closer    a player is one game from winning the match (up 5-0..5-4 or 6-5
            in the set that would clinch it)

Every alert is saved to data/alerts.csv with the price at alert time, and later
filled in with whether that player won. Once a day (10 AM Central) you get a
recap of the last 24 hours plus each alert type's all-time record, including
the profit or loss per contract if you had bought the player in the alert,
after Kalshi's approximate trading fee.

Usage:
    NTFY_TOPIC=... python3 kalshi_tennis_alert.py              # run forever
    NTFY_TOPIC=... python3 kalshi_tennis_alert.py --minutes 58 # stop after 58 min
    NTFY_TOPIC=... python3 kalshi_tennis_alert.py --test       # test push
    NTFY_TOPIC=... python3 kalshi_tennis_alert.py --recap      # send recap now
    python3 kalshi_tennis_alert.py --dry-run                   # print, don't push
"""

import csv
import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    LOCAL_TZ = ZoneInfo(os.environ.get("LOCAL_TZ", "America/Chicago"))
except Exception:
    LOCAL_TZ = timezone(timedelta(hours=-6))

API = "https://api.elections.kalshi.com/trade-api/v2"


def env_num(name, default):
    return float(os.environ.get(name, default))


NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "").strip()
NTFY_SERVER = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
ALERTS = {a.strip() for a in os.environ.get(
    "ALERTS", "high90,high80,bb85").split(",") if a.strip()}
SETS = {int(s) for s in os.environ.get("SETS", "2,3").split(",") if s.strip()}
BB_LEAGUES = {x.strip() for x in os.environ.get("BB_LEAGUES", "NBA,NCAAMB,NCAAWB").split(",") if x.strip()}
BB_LEVEL = env_num("BB_LEVEL", 85)
BB_MIN_PERIOD = 2
TENNIS_EXTRAS = {"swing", "comeback", "collapse", "decider", "tiebreak", "closer", "matchpt"}
HIGH_LEVELS = [("high90", env_num("HIGH_A", 90)), ("high80", env_num("HIGH_B", 80))]
SWING_POINTS = env_num("SWING_POINTS", 20)
SWING_MINUTES = env_num("SWING_MINUTES", 5)
COMEBACK_FROM, COMEBACK_TO = env_num("COMEBACK_FROM", 30), env_num("COMEBACK_TO", 60)
COLLAPSE_FROM, COLLAPSE_TO = env_num("COLLAPSE_FROM", 85), env_num("COLLAPSE_TO", 50)
RECAP_HOUR = int(os.environ.get("RECAP_HOUR", "10"))
PRICE_FIELD = os.environ.get("PRICE_FIELD", "last").lower()
POLL_SECONDS = int(os.environ.get("POLL_SECONDS", "10"))
DATA_DIR = os.environ.get("DATA_DIR", "data")
STATE_FILE = os.path.join(DATA_DIR, "state.json")
ALERTS_CSV = os.path.join(DATA_DIR, "alerts.csv")
CSV_FIELDS = ["time_utc", "type", "tour", "match", "event", "market", "player",
              "set", "price", "result", "settled_utc"]
MILESTONE_REFRESH_SECONDS = 300
RESULT_CHECK_SECONDS = 600

TENNIS_PREFIXES = ("KXATP", "KXWTA", "KXITF", "KXTENNIS")
LIVE_WORDS = {"live", "started", "inprogress", "in_progress", "ongoing", "interrupted", "halftime"}

LABELS = {
    "high90": "90%+ in set 2/3", "high80": "80%+ in set 2/3", "swing": "Big swing",
    "comeback": "Underdog comeback", "collapse": "Favorite in trouble",
    "decider": "Deciding set (favorite)", "tiebreak": "Tiebreak (favorite)",
    "closer": "One game from winning",
    "matchpt": "Match point",
    "bb85": "Basketball 85%+ (Q2 on / 2nd half)",
}

DRY_RUN = "--dry-run" in sys.argv


def log(*a):
    print(datetime.now(timezone.utc).strftime("%H:%M:%S"), *a, flush=True)


# ---------------------------------------------------------------- HTTP
def get_json(path, params=None, retries=2):
    url = API + path
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)
    req = urllib.request.Request(url, headers={"Accept": "application/json",
                                               "User-Agent": "kalshi-tennis-alert/2.0"})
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
        except Exception as e:
            if attempt < retries:
                time.sleep(2)
                continue
            log("Error on", path, "-", e)
            return None


def push(title, message, click_url=None, priority="high", tags="tennis"):
    if DRY_RUN or not NTFY_TOPIC:
        log("[PUSH]", title, "|", message.replace("\n", " / "), "|", click_url or "")
        return
    headers = {"Title": title.encode("utf-8"), "Priority": priority, "Tags": tags}
    if click_url:
        headers["Click"] = click_url
    req = urllib.request.Request(f"{NTFY_SERVER}/{NTFY_TOPIC}", data=message.encode("utf-8"),
                                 headers=headers, method="POST")
    try:
        urllib.request.urlopen(req, timeout=15).read()
        log("Pushed:", title)
    except Exception as e:
        log("Push failed:", e)


# ---------------------------------------------------------------- storage
def load_state():
    try:
        with open(STATE_FILE) as f:
            st = json.load(f)
    except Exception:
        st = {}
    st.setdefault("alerted", {})
    st.setdefault("open", {})
    st.setdefault("last_recap", "")
    return st


def save_state(st):
    cutoff = time.time() - 3 * 86400
    st["alerted"] = {k: v for k, v in st["alerted"].items() if v > cutoff}
    st["open"] = {k: v for k, v in st["open"].items() if v.get("t", 0) > cutoff}
    st["last_run"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f, indent=1)
    os.replace(tmp, STATE_FILE)


def read_rows():
    try:
        with open(ALERTS_CSV, newline="") as f:
            return list(csv.DictReader(f))
    except FileNotFoundError:
        return []


def write_rows(rows):
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = ALERTS_CSV + ".tmp"
    with open(tmp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in CSV_FIELDS})
    os.replace(tmp, ALERTS_CSV)


def append_row(row):
    rows = read_rows()
    rows.append(row)
    write_rows(rows)


# ---------------------------------------------------------------- Kalshi parsing
def is_tennis(m):
    if "tennis" in str(m.get("type", "")).lower():
        return True
    tickers = (m.get("primary_event_tickers") or []) + (m.get("related_event_tickers") or [])
    return any(t.upper().startswith(TENNIS_PREFIXES) for t in tickers)


def is_basketball(m):
    return (m.get("type") == "basketball_game"
            and (m.get("details") or {}).get("league") in BB_LEAGUES)


def fetch_tennis_milestones():
    since = (datetime.now(timezone.utc) - timedelta(hours=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
    out, cursor = [], None
    for _ in range(20):
        params = {"limit": 500, "category": "Sports", "minimum_start_date": since}
        if cursor:
            params["cursor"] = cursor
        data = get_json("/milestones", params)
        if not data:
            break
        out += [m for m in data.get("milestones", []) if is_tennis(m) or is_basketball(m)]
        cursor = data.get("cursor")
        if not cursor:
            break
    now = datetime.now(timezone.utc)
    keep = []
    for m in out:
        try:
            start = datetime.fromisoformat(m["start_date"].replace("Z", "+00:00"))
            if start > now + timedelta(minutes=15):
                continue
        except Exception:
            pass
        keep.append(m)
    return keep


def fetch_live_data(ids):
    result = {}
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        data = get_json("/live_data/batch", {"milestone_ids": chunk})
        items = (data or {}).get("live_datas")
        if items is None and data:
            items = next((v for v in data.values() if isinstance(v, list)), [])
        if items is None:
            for mid in chunk:
                d = get_json(f"/live_data/milestone/{mid}")
                if d:
                    result[mid] = (d.get("live_data") or d).get("details") or {}
            continue
        for it in items:
            if it.get("milestone_id"):
                result[it["milestone_id"]] = it.get("details") or {}
    return result


def is_live(d):
    return (str(d.get("status", "")).lower() in LIVE_WORDS
            or str(d.get("widget_status", "")).lower() == "live")


def is_over(d):
    return (str(d.get("status", "")).lower() in ("closed", "complete", "ended", "finished")
            or str(d.get("widget_status", "")).lower() == "finished")


def round_scores(d, side):
    for k in (f"competitor{side}_round_scores", "home_round_scores" if side == 1 else "away_round_scores"):
        if d.get(k):
            return d[k]
    return []


def current_set(d):
    cr = d.get("completed_rounds")
    if isinstance(cr, int):
        return cr + 1
    a, b = round_scores(d, 1), round_scores(d, 2)
    if not a and not b:
        return None
    return 1 + sum(1 for e in a + b if isinstance(e, dict) and str(e.get("outcome", "")).lower() == "winner")


def set_games(d):
    """Games in the set being played, as (side1, side2), or None."""
    a, b = round_scores(d, 1), round_scores(d, 2)
    s = current_set(d)
    if not s or len(a) < s or len(b) < s:
        return None
    try:
        return int(a[s - 1].get("score", 0)), int(b[s - 1].get("score", 0))
    except Exception:
        return None


def sets_won(d, side):
    return sum(1 for e in round_scores(d, side)
               if isinstance(e, dict) and str(e.get("outcome", "")).lower() == "winner")


def closing_side(d, bo):
    """1 or 2 if that side is one game from winning the match, else None."""
    g = set_games(d)
    if not g:
        return None
    need = bo // 2 + 1
    for side, (mine, theirs) in ((1, g), (2, (g[1], g[0]))):
        one_game_from_set = (mine == 5 and theirs <= 4) or (mine == 6 and theirs == 5)
        if one_game_from_set and sets_won(d, side) == need - 1:
            return side
    return None


GAME_POINTS = {0: 0, 15: 1, 30: 2, 40: 3, 1: 1, 2: 2, 3: 3}


def point_score(d, side):
    v = d.get(f"competitor{side}_current_round_score",
              d.get("home_current_round_score" if side == 1 else "away_current_round_score"))
    try:
        return int(str(v).strip() or 0)
    except ValueError:
        return 0


def advantage_side(d):
    adv = str(d.get("advantage", "") or "").strip().lower()
    if not adv:
        return None
    if adv in (str(d.get("competitor1_id", "")).lower(), "1", "home", "competitor1"):
        return 1
    if adv in (str(d.get("competitor2_id", "")).lower(), "2", "away", "competitor2"):
        return 2
    return None


def match_point_side(d, bo, doubles=False):
    """1 or 2 if that side has match point right now, else None."""
    g = set_games(d)
    s = current_set(d)
    if not g or not s:
        return None
    need = bo // 2 + 1
    deciding = s == bo
    mtb = deciding and str(d.get("last_set_scoring_type", "")).lower() == "matchtiebreak"
    in_tb = mtb or g == (6, 6)
    p1, p2 = point_score(d, 1), point_score(d, 2)
    for side, mine, theirs, gm, gt in ((1, p1, p2, g[0], g[1]), (2, p2, p1, g[1], g[0])):
        if sets_won(d, side) != need - 1:
            continue
        if in_tb:
            target = 7
            if deciding:
                try:
                    target = int(d.get("last_set_tiebreak_points_to_win") or (10 if mtb else 7))
                except ValueError:
                    target = 10 if mtb else 7
            if mine >= target - 1 and mine > theirs:
                return side
            continue
        one_game_from_set = (gm == 5 and gt <= 4) or (gm == 6 and gt == 5)
        if not one_game_from_set:
            continue
        a, b = GAME_POINTS.get(mine), GAME_POINTS.get(theirs)
        if a is None or b is None:
            continue
        if a == 3 and b <= 2:                      # 40-0 / 40-15 / 40-30
            return side
        if a == 3 and b == 3:                      # deuce
            adv = advantage_side(d)
            if adv == side or (adv is None and doubles):  # ad, or no-ad deciding point
                return side
    return None


def market_for_side(m, side, priced):
    """Match competitor 1/2 (order in the title 'A vs B') to a market by surname."""
    parts = str(m.get("title", "")).split(" vs ")
    if len(parts) != 2:
        return None
    words = [w.strip().lower() for w in parts[side - 1].replace("/", " ").split() if len(w.strip()) > 1]
    hits = [(mk, p) for mk, p in priced if words and all(w in player_name(mk).lower() for w in words)]
    return hits[0] if len(hits) == 1 else None


def best_of(m):
    try:
        return int((m.get("details") or {}).get("best_of", 3))
    except Exception:
        return 3


def tour_of(m):
    d = m.get("details") or {}
    if is_basketball(m):
        return d.get("league", "Basketball")
    tour = d.get("tour") or "Tennis"
    if "doubles" in str(m.get("type", "")).lower():
        tour += " Doubles"
    return tour


def match_events(m):
    main = (m.get("details") or {}).get("main_game_event_ticker")
    if main:
        return [main]
    evs = m.get("primary_event_tickers") or m.get("related_event_tickers") or []
    return [e for e in evs if "SETWINNER" not in e.upper()][:1]


def price_pct(mk):
    names = (["last_price"] if PRICE_FIELD == "last" else ["yes_bid"]) + ["yes_bid", "last_price"]
    for n in names:
        for key, scale in ((n + "_dollars", 100), (n, 1)):
            v = mk.get(key)
            if v not in (None, ""):
                try:
                    return float(v) * scale
                except ValueError:
                    pass
    return None


def fetch_markets(ev):
    data = get_json("/markets", {"event_ticker": ev, "limit": 50})
    mks = [x for x in (data or {}).get("markets", [])
           if str(x.get("status", "active")).lower() in ("active", "open")]
    return mks


def player_name(mk):
    for k in ("yes_sub_title", "subtitle", "title"):
        if mk.get(k):
            return mk[k]
    return mk.get("ticker", "?")


def fee_cents(p):
    """Kalshi taker fee per contract: 7% x P x (1-P), rounded up to the cent."""
    return math.ceil(7 * p * (100 - p) / 10000 - 1e-9)


# ---------------------------------------------------------------- results + recap
def update_results(rows):
    pending = sorted({r["market"] for r in rows if not r.get("result") and r.get("market")})
    if not pending:
        return False
    changed = False
    for i in range(0, len(pending), 50):
        data = get_json("/markets", {"tickers": ",".join(pending[i:i + 50]), "limit": 100})
        found = {x.get("ticker"): x for x in (data or {}).get("markets", [])}
        missing = [t for t in pending[i:i + 50] if t not in found]
        for t in missing[:10]:  # fall back to single lookups
            d = get_json(f"/markets/{t}")
            if d and d.get("market"):
                found[t] = d["market"]
        for r in rows:
            mk = found.get(r["market"])
            if r.get("result") or not mk:
                continue
            res = str(mk.get("result", "")).lower()
            if res in ("yes", "no"):
                r["result"] = "win" if res == "yes" else "loss"
                r["settled_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
                changed = True
    return changed


def pnl(row):
    p = float(row["price"])
    f = fee_cents(p)
    return (100 - p - f) if row["result"] == "win" else (-p - f)


def stats_line(rows):
    done = [r for r in rows if r.get("result") in ("win", "loss")]
    if not done:
        return f"{len(rows)} alerts, none settled yet"
    wins = sum(r["result"] == "win" for r in done)
    avg_p = sum(float(r["price"]) for r in done) / len(done)
    total = sum(pnl(r) for r in done)
    return (f"{wins}/{len(done)} won ({100 * wins / len(done):.0f}%) · avg price {avg_p:.0f}¢ · "
            f"P&L {total / len(done):+.1f}¢/contract ({total / 100:+.2f} $ total)")


def period_label(d):
    try:
        p = int(d.get("period") or 0)
    except ValueError:
        return "?"
    if str(d.get("period_type", "quarter")).lower() == "half":
        return f"H{p}" if p <= 2 else f"OT{p - 2}"
    return f"Q{p}" if p <= 4 else f"OT{p - 4}"


def build_recap(rows):
    now = datetime.now(timezone.utc)
    day_ago = now - timedelta(hours=24)
    recent = [r for r in rows if datetime.fromisoformat(r["time_utc"]) >= day_ago]
    lines = [f"Last 24h: {len(recent)} alerts"]
    big = [r for r in recent if r["type"] == "high90"]
    if big:
        lines.append("\n90%+ alerts:")
        for r in big[:15]:
            mark = {"win": "✅", "loss": "❌"}.get(r.get("result"), "⏳")
            lines.append(f"{mark} {r['player']} {float(r['price']):.0f}¢ set {r['set']}")
        if len(big) > 15:
            lines.append(f"…and {len(big) - 15} more")
    lines.append("\nAll-time, if you bought the player in each alert:")
    by_type = defaultdict(list)
    for r in rows:
        by_type[r["type"]].append(r)
    for t in LABELS:
        if by_type.get(t):
            lines.append(f"• {LABELS[t]}: {stats_line(by_type[t])}")
    for kind, label in (("high90", "Tennis 90%+ by tour"), ("bb85", "Basketball 85%+ by league")):
        by_tour = defaultdict(list)
        for r in rows:
            if r["type"] == kind:
                by_tour[r["tour"]].append(r)
        if by_tour:
            lines.append(f"\n{label}:")
            for tour, rs in sorted(by_tour.items(), key=lambda x: -len(x[1])):
                lines.append(f"• {tour}: {stats_line(rs)}")
    lines.append("\nFees are estimated. Past results don't predict future ones.")
    return "\n".join(lines)


def maybe_recap(st, rows, force=False):
    local = datetime.now(LOCAL_TZ)
    today = local.strftime("%Y-%m-%d")
    if not force and (not RECAP_HOUR <= local.hour < RECAP_HOUR + 3 or st.get("last_recap") == today):
        return
    body = build_recap(rows)
    if len(body.encode()) > 3900:
        body = body.encode()[:3900].decode(errors="ignore") + "…"
    push(f"📊 Tennis alert recap — {local.strftime('%a %b %d')}", body,
         click_url="https://kalshi.com/sports/tennis", priority="default", tags="bar_chart")
    st["last_recap"] = today


# ---------------------------------------------------------------- the watcher
class Watcher:
    def __init__(self):
        self.st = load_state()
        self.history = defaultdict(list)   # ticker -> [(t, price)]
        self.premarket_done = set()

    def already(self, key):
        return key in self.st["alerted"]

    def fire(self, key, kind, m, ev, mk, price, set_no, title, body, priority="high", silent=False):
        """Returns True if this alert is new. silent=True logs it without a push."""
        if self.already(key) or kind not in ALERTS:
            return False
        self.st["alerted"][key] = time.time()
        if not silent:
            push(title, body, click_url=f"https://kalshi.com/events/{ev}", priority=priority)
        if mk is not None and price is not None:
            append_row({"time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        "type": kind, "tour": tour_of(m), "match": m.get("title", ev),
                        "event": ev, "market": mk.get("ticker", ""), "player": player_name(mk),
                        "set": set_no or "", "price": f"{price:.0f}"})
        return True

    def record_open(self, mks):
        for mk in mks:
            p = price_pct(mk)
            t = mk.get("ticker")
            if p is not None and t and t not in self.st["open"]:
                self.st["open"][t] = {"p": p, "t": time.time()}

    def check_basketball(self, m, d):
        try:
            period = int(d.get("period") or 0)
        except ValueError:
            return
        if period < BB_MIN_PERIOD or "bb85" not in ALERTS:
            return
        title = m.get("title", "")
        pl = period_label(d)
        clock = d.get("period_remaining_time") or ""
        if str(d.get("status", "")).lower() == "halftime":
            clock = "halftime"
        score = f"{d.get('away_points', '?')}-{d.get('home_points', '?')}"
        league = (m.get("details") or {}).get("league", "")
        for ev in match_events(m):
            for mk in fetch_markets(ev):
                p = price_pct(mk)
                if p is None or p < BB_LEVEL:
                    continue
                name = player_name(mk)
                self.fire(f"bb85|{mk['ticker']}|{pl}", "bb85", m, ev, mk, p, pl,
                          f"🏀 {name} at {p:.0f}% — {pl} {clock}".strip(),
                          f"{league}: {title}\nScore {score} (away-home). {name} is {p:.0f}¢.")
            time.sleep(0.1)

    def check_match(self, m, d):
        s = current_set(d)
        if s not in SETS and not (ALERTS & TENNIS_EXTRAS):
            return  # only set-2/3 alerts are on, nothing to check yet
        title = m.get("title", "")
        for ev in match_events(m):
            mks = fetch_markets(ev)
            if not mks:
                continue
            self.record_open(mks)
            priced = [(mk, price_pct(mk)) for mk in mks]
            priced = [(mk, p) for mk, p in priced if p is not None]
            if not priced:
                continue
            fav, fav_p = max(priced, key=lambda x: x[1])
            log(f"  {title} | set {s} | {player_name(fav)} {fav_p:.0f}%")
            now = time.time()

            for mk, p in priced:
                t = mk["ticker"]
                name = player_name(mk)
                hist = self.history[t]
                hist.append((now, p))
                hist[:] = [(ht, hp) for ht, hp in hist if now - ht <= SWING_MINUTES * 60]
                opened = self.st["open"].get(t, {}).get("p")

                # 90% / 80% in set 2 or 3
                # (highest level first; if it fires, lower levels are only logged)
                if s in SETS:
                    pushed = False
                    for kind, level in sorted(HIGH_LEVELS, key=lambda x: -x[1]):
                        if p >= level:
                            if self.fire(f"{kind}|{t}|set{s}", kind, m, ev, mk, p, s,
                                         f"🎾 {name} at {p:.0f}% — Set {s}",
                                         f"{title}\nSet {s} in progress. {name} is {p:.0f}¢.",
                                         silent=pushed):
                                pushed = True

                # big swing up (a rise for one side is the drop for the other)
                low = min(hp for _, hp in hist)
                if p - low >= SWING_POINTS:
                    bucket = int(now // (15 * 60))
                    self.fire(f"swing|{ev}|{bucket}", "swing", m, ev, mk, p, s,
                              f"⚡ Big swing: {name} {low:.0f}% → {p:.0f}%",
                              f"{title}\nSet {s}. Moved {p - low:.0f} points in under "
                              f"{SWING_MINUTES:.0f} min.", priority="default")

                if opened is not None:
                    if opened < COMEBACK_FROM and p > COMEBACK_TO:
                        self.fire(f"comeback|{t}", "comeback", m, ev, mk, p, s,
                                  f"🔥 Comeback: {name} {opened:.0f}% → {p:.0f}%",
                                  f"{title}\nSet {s}. Opened at {opened:.0f}%, now {p:.0f}%.")
                    if opened >= COLLAPSE_FROM and p < COLLAPSE_TO:
                        self.fire(f"collapse|{t}", "collapse", m, ev, mk, p, s,
                                  f"🚨 Favorite in trouble: {name} {opened:.0f}% → {p:.0f}%",
                                  f"{title}\nSet {s}. Opened at {opened:.0f}%, now {p:.0f}%.")

            odds = " vs ".join(f"{player_name(mk)} {p:.0f}%" for mk, p in priced)
            bo = best_of(m)
            if s == bo:
                mtb = str(d.get("last_set_scoring_type", "")).lower() == "matchtiebreak"
                label = "Match tiebreak" if mtb else f"Deciding set {s}"
                self.fire(f"decider|{ev}", "decider", m, ev, fav, fav_p, s,
                          f"🎯 {label} starting", f"{title}\n{odds}", priority="default")

            g = set_games(d)
            mtb_now = s == bo and str(d.get("last_set_scoring_type", "")).lower() == "matchtiebreak"
            if g == (6, 6) and not mtb_now:
                self.fire(f"tiebreak|{ev}|set{s}", "tiebreak", m, ev, fav, fav_p, s,
                          f"🎾 Tiebreak in set {s}", f"{title}\n6–6. {odds}", priority="default")

            doubles = "doubles" in str(m.get("type", "")).lower()
            mp = match_point_side(d, bo, doubles)
            if mp:
                hit = market_for_side(m, mp, priced)
                gm = g if g else (0, 0)
                games = f"{gm[0]}-{gm[1]}" if mp == 1 else f"{gm[1]}-{gm[0]}"
                key = f"matchpt|{ev}|set{s}|{mp}|{games}"
                if hit:
                    cmk, cp = hit
                    self.fire(key, "matchpt", m, ev, cmk, cp, s,
                              f"🏆 MATCH POINT: {player_name(cmk)} ({cp:.0f}%)",
                              f"{title}\nSet {s}, games {games}. {odds}")
                else:
                    self.fire(key, "matchpt", m, ev, None, None, s,
                              f"🏆 MATCH POINT — set {s}, {games}", f"{title}\n{odds}")

            side = None if mtb_now else closing_side(d, bo)
            if side:
                hit = market_for_side(m, side, priced)
                a, b = g if side == 1 else (g[1], g[0])
                if hit:
                    cmk, cp = hit
                    name = player_name(cmk)
                    self.fire(f"closer|{ev}|set{s}|{side}", "closer", m, ev, cmk, cp, s,
                              f"🏁 {name} one game from winning — {a}-{b}, set {s}",
                              f"{title}\nUp {a}-{b} in set {s}. {odds}")
                else:  # couldn't tell which market is which player: alert without logging
                    self.fire(f"closer|{ev}|set{s}|{side}", "closer", m, ev, None, None, s,
                              f"🏁 One game from the match — {a}-{b}, set {s}",
                              f"{title}\n{odds}")
            time.sleep(0.1)

    def run(self, max_minutes=None):
        log(f"Alerts on: {', '.join(sorted(ALERTS))} | every {POLL_SECONDS}s")
        milestones, last_refresh, last_results = [], 0, 0
        stop_at = time.time() + max_minutes * 60 if max_minutes else None
        while stop_at is None or time.time() < stop_at:
            loop_start = time.time()
            try:
                if time.time() - last_refresh > MILESTONE_REFRESH_SECONDS or not milestones:
                    milestones = fetch_tennis_milestones()
                    last_refresh = time.time()
                    nb = sum(1 for x in milestones if is_basketball(x))
                    log(f"{len(milestones) - nb} tennis matches + {nb} basketball games started or starting soon")
                by_id = {m["id"]: m for m in milestones if m.get("id")}
                live = fetch_live_data(list(by_id))
                n_live = 0
                for mid, d in live.items():
                    m = by_id.get(mid, {})
                    if is_live(d):
                        n_live += 1
                        if is_basketball(m):
                            self.check_basketball(m, d)
                        else:
                            self.check_match(m, d)
                    elif (not is_over(d) and mid not in self.premarket_done and not is_basketball(m)
                          and ALERTS & {"comeback", "collapse"}):
                        # grab pre-match prices so comeback/collapse know the opening odds
                        for ev in match_events(m):
                            self.record_open(fetch_markets(ev))
                        self.premarket_done.add(mid)

                if time.time() - last_results > RESULT_CHECK_SECONDS:
                    rows = read_rows()
                    if update_results(rows):
                        write_rows(rows)
                    maybe_recap(self.st, rows)
                    last_results = time.time()

                save_state(self.st)
                log(f"{n_live} live — checked")
            except Exception as e:
                log("Loop error:", repr(e))
            time.sleep(max(1, POLL_SECONDS - (time.time() - loop_start)))
        rows = read_rows()
        if update_results(rows):
            write_rows(rows)
        save_state(self.st)


if __name__ == "__main__":
    if "--test" in sys.argv:
        push("🎾🏀 Kalshi alert test", "If you see this, your iPhone alerts are working.",
             click_url="https://kalshi.com/sports/tennis")
        sys.exit(0)
    if "--recap" in sys.argv:
        st = load_state()
        rows = read_rows()
        if update_results(rows):
            write_rows(rows)
        maybe_recap(st, rows, force=True)
        save_state(st)
        sys.exit(0)
    mins = float(sys.argv[sys.argv.index("--minutes") + 1]) if "--minutes" in sys.argv else None
    Watcher().run(mins)
