"""Schedules the slideshows in Buffer for Instagram and TikTok, one per day at 20:00 Jakarta time (13:00 UTC).
Each set is a folder in ig/ with 01.jpg, 02.jpg ... and caption.txt. Order and dates are in ig/schedule.json.
Buffer Free holds 10 scheduled posts per channel, so each daily run tops the queue up with sets due in the next 9 days.
"""
import datetime as dt, json, os, sys, urllib.parse
from post import gql, CREATE, KEY

RAW = "https://raw.githubusercontent.com/bryanargani1803/levi-autopost/main/ig/"
STATE = "state_ig.json"


SERVICES = {"instagram": {"instagram": {"type": "post", "shouldShareToFeed": True}}, "tiktok": None}


def channels():
    out = {}
    for o in gql("query { account { organizations { id } } }")["account"]["organizations"]:
        q = 'query { channels(input: { organizationId: "%s" }) { id name service } }' % o["id"]
        for c in gql(q)["channels"]:
            if c["service"] in SERVICES: out[c["service"]] = c
    return out


def main():
    if not KEY: sys.exit("BUFFER_API_KEY secret is missing")
    done = json.load(open(STATE)) if os.path.exists(STATE) else {}
    if done and not any(":" in k for k in done): done = {"instagram:" + k: v for k, v in done.items()}
    now = dt.datetime.now(dt.timezone.utc)
    chs = channels(); print("channels:", {k: v["name"] for k, v in chs.items()})
    failed = []
    for svc, ch in chs.items():
        for s in json.load(open("ig/schedule.json")):
            key = svc + ":" + s["set"]
            if key in done or svc in s.get("skip", []): continue
            if not now + dt.timedelta(minutes=10) < dt.datetime.fromisoformat(s["at"]) < now + dt.timedelta(days=9, hours=12): continue
            d = "ig/" + s["set"]
            pics = sorted(f for f in os.listdir(d) if f.endswith(".jpg"))
            cap = d + ("/caption_tiktok.txt" if svc == "tiktok" and os.path.exists(d + "/caption_tiktok.txt") else "/caption.txt")
            inp = {"channelId": ch["id"], "schedulingType": "automatic", "mode": "customScheduled",
                   "dueAt": s["at"].replace("+00:00", ".000Z"), "text": open(cap).read(),
                   "assets": [{"image": {"url": RAW + s["set"] + "/" + p}} for p in pics]}
            if SERVICES[svc]: inp["metadata"] = SERVICES[svc]
            try: r = gql(CREATE, {"input": inp})["createPost"]
            except Exception as e: r = {"error": str(e)[:400]}
            print(key, len(pics), r)
            if "post" not in r: failed.append(key); break
            done[key] = r["post"]["id"]
            json.dump(done, open(STATE, "w"), indent=1)
    json.dump(done, open(STATE, "w"), indent=1)
    if failed: sys.exit("Stopped: " + str(failed))


if __name__ == "__main__":
    main()
