import json, collections, kalshi_tennis_alert as k
from datetime import datetime, timedelta, timezone
since=(datetime.now(timezone.utc)-timedelta(hours=8)).strftime("%Y-%m-%dT%H:%M:%SZ")
out=[];cur=None
for _ in range(20):
    p={"limit":500,"category":"Sports","minimum_start_date":since}
    if cur: p["cursor"]=cur
    d=k.get_json("/milestones",p)
    if not d: break
    out+=d.get("milestones",[]); cur=d.get("cursor")
    if not cur: break
print("TYPES", collections.Counter(m.get("type") for m in out))
bb=[m for m in out if "basketball" in str(m.get("type","")).lower() or any(x in json.dumps(m.get("primary_event_tickers")) for x in ("NBA","NCAAMB","NCAAWB","NCAAB"))]
print("BBCOUNT", len(bb))
seen=set()
for m in bb:
    key=(m.get("type"), (m.get("details") or {}).get("competition") or (m.get("primary_event_tickers") or [""])[0][:12])
    if key in seen: continue
    seen.add(key)
    print("MS", json.dumps(m)[:900])
ld=k.fetch_live_data([m["id"] for m in bb][:60])
shown=0
for mid,d in ld.items():
    if k.is_live(d) and shown<3:
        print("LIVE", json.dumps({x:v for x,v in d.items() if "stat" not in x})[:1500]); shown+=1
print("STATUSES", collections.Counter((d.get("status"),d.get("widget_status")) for d in ld.values()))
for m in bb[:2]:
    for ev in (m.get("primary_event_tickers") or [])[:2]:
        mk=k.get_json("/markets",{"event_ticker":ev,"limit":5})
        print("MK", ev, json.dumps([{x:y for x,y in q.items() if x in("ticker","yes_sub_title","last_price_dollars","status")} for q in (mk or {}).get("markets",[])])[:600])
