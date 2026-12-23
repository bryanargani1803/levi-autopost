"""Daily alarm. Looks for failed or missed posts, store pages that don't open and failed workflow runs.
Sends one email to the account owner through Brevo, only when something is wrong."""
import datetime as dt, json, os, sys, urllib.request, urllib.error
from post import gql
from email_flow import brevo
NOW = dt.datetime.now(dt.timezone.utc); bad = []

def buffer():
    for o in gql("query { account { organizations { id } } }")["account"]["organizations"]:
        q = 'query { posts(first: 50, input: { organizationId: "%s", filter: { status: [error] } }) { edges { node { id text dueAt channelService } } } }' % o["id"]
        try: edges = gql(q)["posts"]["edges"]
        except Exception as e: print("buffer query:", str(e)[:300]); continue
        for x in edges:
            n = x["node"]; d = n.get("dueAt")
            if d and NOW - dt.datetime.fromisoformat(d.replace("Z", "+00:00")) < dt.timedelta(hours=30):
                bad.append("Post failed on %s: %s" % (n.get("channelService"), (n.get("text") or "")[:80]))
        print("buffer errors in org:", len(edges))

def oneoff():
    s = json.load(open("state_oneoff.json"))
    for f, e in (s.get("_errors") or {}).items(): bad.append(f"Not scheduled: {f}: {str(e)[:120]}")
    bad.extend(f"Missed its time: {f}" for f, v in s.items() if v == "missed")

def pages():
    base = "https://levitheblue.gumroad.com/"
    paths = ["", "l/levi-claude-os", "l/anti-ai-slop", "l/claude-writing-desk", "l/ai-tell-audit", "l/claude-writing-guide"] + list(json.load(open("pages/meta.json")))
    for p in paths:
        try:
            c = urllib.request.urlopen(urllib.request.Request(base + p, headers={"User-Agent": "Mozilla/5.0"}), timeout=40).status
        except urllib.error.HTTPError as e: c = e.code
        except Exception as e: c = str(e)[:60]
        print(p or "store", c)
        if c in (404, 410, 500): bad.append(f"Page {base + p} answers {c}")

def runs():
    r = urllib.request.Request("https://api.github.com/repos/%s/actions/runs?per_page=60&status=failure" % os.environ["GITHUB_REPOSITORY"], headers={"Authorization": "Bearer " + os.environ["GITHUB_TOKEN"]})
    names = {}
    for x in json.load(urllib.request.urlopen(r, timeout=40))["workflow_runs"]:
        if x["name"] != "watch" and NOW - dt.datetime.fromisoformat(x["created_at"].replace("Z", "+00:00")) < dt.timedelta(hours=25): names[x["name"]] = names.get(x["name"], 0) + 1
    bad.extend(f"Workflow {k} failed {v}x in 24 hours" for k, v in names.items())

for f in (buffer, oneoff, pages, runs):
    try: f()
    except Exception as e: print(f.__name__, "check broke:", str(e)[:200]); bad.append(f"Check {f.__name__} could not run")
print("problems:", bad or "none")
if bad:
    a = brevo("/account"); s = {"email": os.environ.get("SENDER_EMAIL") or a["email"], "name": "Levi alarm"}
    brevo("/smtp/email", "POST", {"sender": s, "to": [{"email": a["email"]}], "subject": f"Levi: {len(bad)} hal perlu dicek", "htmlContent": "<ul>" + "".join(f"<li>{x}</li>" for x in bad) + "</ul><p>Kirim email ini ke chat Claude.</p>"})
    print("alarm sent")
