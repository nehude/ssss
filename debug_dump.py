import json, collections, kalshi_tennis_alert as k
from datetime import datetime, timedelta, timezone
since=(datetime.now(timezone.utc)-timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M:%SZ")
out=[];cur=None
for _ in range(20):
    p={"limit":500,"category":"Sports","minimum_start_date":since}
    if cur: p["cursor"]=cur
    d=k.get_json("/milestones",p)
    if not d: break
    out+=d.get("milestones",[]); cur=d.get("cursor")
    if not cur: break
bb=[m for m in out if m.get("type")=="basketball_game" and (m.get("details") or {}).get("league") in ("NBA","NCAAMB","NCAAWB")]
print("LEAGUES", collections.Counter(((m.get("details") or {}).get("league"), (m.get("details") or {}).get("status")) for m in bb))
nba=[m for m in bb if m["details"]["league"]=="NBA"][:1]
for m in nba: print("NBAMS", json.dumps({x:v for x,v in m.items() if x!="details"}), json.dumps({x:v for x,v in m["details"].items() if "last_games" not in x})[:800])
ld=k.fetch_live_data([m["id"] for m in bb])
lg={m["id"]:m["details"]["league"] for m in bb}
print("STATUSES", collections.Counter((lg[i],d.get("status"),d.get("widget_status")) for i,d in ld.items()))
shown=collections.Counter()
for mid,d in ld.items():
    if k.is_live(d) and shown[lg[mid]]<2:
        shown[lg[mid]]+=1
        print("LIVE", lg[mid], json.dumps({x:v for x,v in d.items() if "stat" not in x and "player" not in x and "leader" not in x})[:1800])
