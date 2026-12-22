"""Publish the store's custom pages. pages/meta.json lists them, pages/<slug>.html holds each one.
A page is sent only when its file changed since the last run (state_pages.json)."""
import hashlib, json, os, sys, urllib.error, urllib.parse, urllib.request
T = os.environ["GUMROAD_TOKEN"]; B = "https://api.gumroad.com/v2"

def req(m, path, **p):
    body = urllib.parse.urlencode(p).encode() if p else None
    r = urllib.request.Request(B + path, data=body, method=m, headers={"Authorization": "Bearer " + T})
    try:
        with urllib.request.urlopen(r, timeout=60) as f:
            return f.status, json.loads(f.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read().decode()[:400]}

def main():
    st, d = req("GET", "/pages")
    print("list", st, [x.get("slug") for x in d.get("pages", [])] or d)
    if st != 200: sys.exit(1)
    have = {x["slug"] for x in d["pages"]}
    sf = "state_pages.json"; state = json.load(open(sf)) if os.path.exists(sf) else {}
    meta = json.load(open("pages/meta.json")) if os.path.exists("pages/meta.json") else {}
    bad = 0
    for slug, m in meta.items():
        h = open(f"pages/{m.get('file', slug)}.html").read()
        key = hashlib.sha256((h + json.dumps(m, sort_keys=True)).encode()).hexdigest()[:16]
        if state.get(slug) == key and slug in have: continue
        f = dict(title=m["name"], custom_html=h, seo_title=m["title"], seo_description=m["description"])
        s, r = req("PUT", "/pages/" + slug, **f) if slug in have else req("POST", "/pages", slug=slug, **f)
        print(slug, s, (r.get("page") or {}).get("url") or r, "REPORT", json.dumps(r.get("sanitization_report"))[:600])
        if s in (200, 201) and r.get("success", True): state[slug] = key
        else: bad = 1
    json.dump(state, open(sf, "w"), indent=1); sys.exit(bad)

if __name__ == "__main__": main()
