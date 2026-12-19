import json, kalshi_tennis_alert as k
ms = k.fetch_tennis_milestones()
print("N", len(ms))
for m in ms[:3]:
    print("MILESTONE", json.dumps(m)[:1500])
ids = [m["id"] for m in ms]
b = k.get_json("/live_data/batch", {"milestone_ids": ids[:5]})
print("BATCH", json.dumps(b)[:3000])
if ids:
    for mid in ids[:20]:
        s = k.get_json(f"/live_data/milestone/{mid}")
        print("SINGLE", mid, json.dumps(s)[:1500])
types = {}
for m in ms: types[m.get("type")] = types.get(m.get("type"),0)+1
print("TYPES", types)
