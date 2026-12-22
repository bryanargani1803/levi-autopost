"""Schedules the Instagram slideshows in Buffer, one per day at 20:00 Jakarta time (13:00 UTC).
Each set is a folder in ig/ with 01.jpg, 02.jpg ... and caption.txt. Order and dates are in ig/schedule.json.
Buffer Free holds 10 scheduled posts per channel, so each daily run tops the queue up with sets due in the next 9 days.
"""
import datetime as dt, json, os, sys, urllib.parse
from post import gql, CREATE, KEY

RAW = "https://raw.githubusercontent.com/bryanargani1803/levi-autopost/main/ig/"
STATE = "state_ig.json"


def ig_channel():
    for o in gql("query { account { organizations { id } } }")["account"]["organizations"]:
        q = 'query { channels(input: { organizationId: "%s" }) { id name service } }' % o["id"]
        for c in gql(q)["channels"]:
            if c["service"] == "instagram": return c
    sys.exit("No Instagram channel in this Buffer account")


def main():
    if not KEY: sys.exit("BUFFER_API_KEY secret is missing")
    done = json.load(open(STATE)) if os.path.exists(STATE) else {}
    now = dt.datetime.now(dt.timezone.utc)
    todo = [s for s in json.load(open("ig/schedule.json")) if s["set"] not in done
            and now + dt.timedelta(minutes=10) < dt.datetime.fromisoformat(s["at"]) < now + dt.timedelta(days=9, hours=12)]
    if not todo: print("Nothing to schedule"); return
    ch = ig_channel(); print("channel:", ch["name"])
    for s in todo:
        d = "ig/" + s["set"]
        pics = sorted(f for f in os.listdir(d) if f.endswith(".jpg"))
        inp = {"channelId": ch["id"], "schedulingType": "automatic", "mode": "customScheduled",
               "dueAt": s["at"].replace("+00:00", ".000Z"), "text": open(d + "/caption.txt").read(),
               "assets": [{"image": {"url": RAW + s["set"] + "/" + p}} for p in pics],
               "metadata": {"instagram": {"type": "post", "shouldShareToFeed": True}}}
        r = gql(CREATE, {"input": inp})["createPost"]
        print(s["set"], len(pics), r)
        if "post" not in r: json.dump(done, open(STATE, "w"), indent=1); sys.exit("Stopped: " + str(r))
        done[s["set"]] = r["post"]["id"]
        json.dump(done, open(STATE, "w"), indent=1)


if __name__ == "__main__":
    main()
