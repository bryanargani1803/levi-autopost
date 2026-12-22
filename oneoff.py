"""Schedules single posts from oneoff/*.json in Buffer. Each file is sent once (ids are kept in state_oneoff.json)."""
import glob, json, os, sys
from post import gql, CREATE, KEY
ST = "state_oneoff.json"

def main():
    if not KEY: sys.exit("BUFFER_API_KEY secret is missing")
    done = json.load(open(ST)) if os.path.exists(ST) else {}
    chs = {}
    for o in gql("query { account { organizations { id } } }")["account"]["organizations"]:
        for c in gql('query { channels(input: { organizationId: "%s" }) { id name service } }' % o["id"])["channels"]: chs[c["service"]] = c["id"]
    bad = 0
    for f in sorted(glob.glob("oneoff/*.json")):
        if f in done: continue
        p = json.load(open(f))
        inp = {"channelId": chs[p["service"]], "schedulingType": "automatic", "mode": "customScheduled", "dueAt": p["at"], "text": p["text"]}
        if p.get("video"): inp["assets"] = [{"video": {"url": p["video"]}}]
        if p.get("images"): inp["assets"] = [{"image": {"url": u}} for u in p["images"]]
        try: r = gql(CREATE, {"input": inp})["createPost"]
        except Exception as e: r = {"error": str(e)[:600]}
        print(f, r)
        if "post" in r: done[f] = r["post"]["id"]
        else:
            bad = 1; done.setdefault("_errors", {})[f] = r
            try: print(gql('query { __type(name: "VideoAssetInput") { inputFields { name type { name kind ofType { name } } } } }'))
            except Exception as e: print(e)
    json.dump(done, open(ST, "w"), indent=1)
    sys.exit(bad)

if __name__ == "__main__": main()
