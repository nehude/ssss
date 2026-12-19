import json, kalshi_tennis_alert as k
from datetime import datetime, timedelta, timezone
now=datetime.now(timezone.utc)
def q(label, params, pages=10):
    out=[];cur=None
    for _ in range(pages):
        p=dict(params); 
        if cur: p["cursor"]=cur
        d=k.get_json("/milestones",p)
        if not d: print(label,"FAIL"); break
        out+=d.get("milestones",[]); cur=d.get("cursor")
        if not cur: break
    t=[m for m in out if "tennis" in str(m.get("type"))]
    print(label,"total",len(out),"tennis",len(t), "starts", sorted(m["start_date"] for m in t)[:3], sorted(m["start_date"] for m in t)[-3:])
    for m in t:
        if any(x in m["title"] for x in ("Lahey","Bailly","Delaney")): print("  FOUND", m["title"], m["start_date"], m["primary_event_tickers"])
    return out
iso=lambda d:d.strftime("%Y-%m-%dT%H:%M:%SZ")
q("A sports -10h",{"limit":500,"category":"Sports","minimum_start_date":iso(now-timedelta(hours=10))})
q("B no-cat -10h",{"limit":500,"minimum_start_date":iso(now-timedelta(hours=10))})
q("C type singles",{"limit":500,"type":"tennis_tournament_singles","minimum_start_date":iso(now-timedelta(hours=10))})
q("D type doubles",{"limit":500,"type":"tennis_tournament_doubles","minimum_start_date":iso(now-timedelta(hours=10))})
q("E updated",{"limit":500,"min_updated_ts":int((now-timedelta(hours=2)).timestamp())})
for s in ["KXITFWDOUBLES","KXITFDOUBLES","KXATPCHALLENGERDOUBLES","KXITFMATCH","KXWTAMATCH"]:
    d=k.get_json("/events",{"series_ticker":s,"status":"open","limit":200})
    evs=(d or {}).get("events",[])
    print("SERIES",s,len(evs),[e.get("event_ticker") for e in evs[:3]])
d=k.get_json("/series",{"category":"Sports"})
print("TENNIS SERIES",[x["ticker"] for x in (d or {}).get("series",[]) if "Tennis" in (x.get("tags") or []) or "tennis" in x.get("title","").lower()])
