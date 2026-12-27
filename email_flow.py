"""Gumroad -> Brevo follow-up emails. Asked to run every 15 minutes; GitHub really runs it about 1-5 times a day.
1. Pulls new Gumroad sales (free + paid) and adds each buyer to the Brevo list "Levi customers".
2. Sends the next email of their sequence when it is due (Brevo transactional API, free plan = 300/day).
   Sequences are keyed by product (see PRODUCT_SEQ):
   free kit, guide, desk, audit: 7 emails over 32 days, first Writing OS offer on day 2
   levi-claude-os and the bundle: 8 emails over 32 days; claude-fact-packs: 3 emails over 10 days
   Anything else gets no sequence. Someone on "kit"/"guide" who later buys the OS is switched to "os".
   Contacts from the old sequences ("free", "pack") are skipped, because emails.json no longer has them.
Secrets: GUMROAD_TOKEN, BREVO_API_KEY. State lives in Brevo contact attributes (no emails stored in this public repo).
"""
import json, os, re, sys, urllib.request, urllib.parse, datetime as dt

GT, BK = os.environ.get("GUMROAD_TOKEN"), os.environ.get("BREVO_API_KEY")
LIST_NAME = "Levi customers"
NOW = dt.datetime.now(dt.timezone.utc)


def req(url, method="GET", body=None, headers=None):
    r = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
                               headers={"Content-Type": "application/json", "Accept": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(r, timeout=60) as f:
            t = f.read(); return json.loads(t) if t else {}
    except urllib.error.HTTPError as e:
        msg = e.read().decode()[:300]
        if e.code in (400,) and "already exist" in msg.lower(): return {}
        # This log is public: never print a URL or reply that can hold a buyer's email.
        safe = "/".join("<id>" if ("@" in p or "%40" in p) else p for p in url.split("?")[0].split("/"))
        msg = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "<email>", msg)
        err = RuntimeError(f"{method} {safe} -> {e.code} {msg}"); err.code = e.code
        raise err from None


def brevo(path, method="GET", body=None):
    return req("https://api.brevo.com/v3" + path, method, body, {"api-key": BK})


def gumroad_sales(since):
    out, page = [], None
    while True:
        qs = {"access_token": GT, "after": since}
        if page: qs["page_key"] = page
        d = req("https://api.gumroad.com/v2/sales?" + urllib.parse.urlencode(qs))
        out += d.get("sales", [])
        page = d.get("next_page_key")
        if not page: return out


def setup():
    for name, typ in (("LV_SEQ", "text"), ("LV_STEP", "float"), ("LV_START", "date"), ("LV_BUNDLE", "boolean")):
        try: brevo(f"/contacts/attributes/normal/{name}", "POST", {"type": typ})
        except RuntimeError as e:
            if not any(w in str(e).lower() for w in ("exist", "must be unique")): print("attr", name, e)
    lists = brevo("/contacts/lists?limit=50").get("lists", [])
    for l in lists:
        if l["name"] == LIST_NAME: return l["id"]
    folders = brevo("/contacts/folders?limit=10").get("folders", [])
    fid = folders[0]["id"] if folders else brevo("/contacts/folders", "POST", {"name": "Levi"})["id"]
    return brevo("/contacts/lists", "POST", {"name": LIST_NAME, "folderId": fid})["id"]


# Keys: Gumroad custom URL slugs and the short product ids shown in the dashboard edit URL.
PRODUCT_SEQ = {"anti-ai-slop": "kit", "geyhbg": "kit",
               "claude-writing-guide": "guide", "bkqhch": "guide",
               "claude-writing-desk": "desk", "bctygp": "desk",
               "ai-tell-audit": "audit", "paodmt": "audit",
               "levi-claude-os": "os", "zrvpjl": "os",
               "claude-writing-bundle": "os", "vhinyu": "os",
               "claude-fact-packs": "packs", "wngxp": "packs"}
NAME_SEQ = (("tell audit", "audit"), ("writing desk", "desk"), ("anti-slop kit", "kit"), ("writing mastery guide", "guide"), ("writing os", "os"), ("fact packs", "packs"))
FREE_SEQS = {"kit", "guide", "desk", "audit"}


def classify(sale):
    keys = [sale.get("product_permalink"), sale.get("permalink"), sale.get("custom_permalink"),
            (sale.get("product_url") or sale.get("short_url") or "").rstrip("/").split("/")[-1]]
    for k in keys:
        if k and k.lower() in PRODUCT_SEQ:
            return PRODUCT_SEQ[k.lower()]
    name = (sale.get("product_name") or "").lower()
    for needle, seq in NAME_SEQ:
        if needle in name:
            return seq
    return None

def import_sales(list_id):
    since = (NOW - dt.timedelta(days=14)).strftime("%Y-%m-%d")
    n = 0
    for s in gumroad_sales(since):
        email = (s.get("email") or "").strip().lower()
        if not email or s.get("refunded") or s.get("can_contact") is False: continue
        seq = classify(s)
        if not seq: continue
        try:
            c = brevo("/contacts/" + urllib.parse.quote(email))
            a = c.get("attributes", {})
        except RuntimeError as e:
            if getattr(e, "code", None) != 404: raise  # an API problem is not a new contact
            a = None
        if a is None:
            brevo("/contacts", "POST", {"email": email, "listIds": [list_id], "updateEnabled": True,
                  "attributes": {"LV_SEQ": seq, "LV_STEP": 0, "LV_START": NOW.strftime("%Y-%m-%d"), "LV_BUNDLE": False}})
            n += 1
        elif seq == "os" and a.get("LV_SEQ") != "os":  # bought the OS after a freebie: stop the pitch, start setup emails
            brevo("/contacts/" + urllib.parse.quote(email), "PUT", {"listIds": [list_id], "attributes": {"LV_SEQ": "os", "LV_STEP": 0, "LV_START": NOW.strftime("%Y-%m-%d")}})
        elif seq == "packs" and a.get("LV_SEQ") not in ("os", "packs"):  # freebie reader bought the packs
            brevo("/contacts/" + urllib.parse.quote(email), "PUT", {"listIds": [list_id], "attributes": {"LV_SEQ": "packs", "LV_STEP": 0, "LV_START": NOW.strftime("%Y-%m-%d")}})
        elif seq in FREE_SEQS and a.get("LV_SEQ") not in ("os", "packs", "kit", "guide", "desk", "audit"):  # old-sequence contact grabs a new freebie
            brevo("/contacts/" + urllib.parse.quote(email), "PUT", {"listIds": [list_id], "attributes": {"LV_SEQ": seq, "LV_STEP": 0, "LV_START": NOW.strftime("%Y-%m-%d")}})
    print("new contacts:", n)

def send_due(list_id, emails, sender, footer):
    offset, sent = 0, 0
    while True:
        d = brevo(f"/contacts/lists/{list_id}/contacts?limit=500&offset={offset}")
        cs = d.get("contacts", [])
        for c in cs:
            a = c.get("attributes", {})
            if c.get("emailBlacklisted") or a.get("LV_BUNDLE"): continue
            seq, step = a.get("LV_SEQ"), int(a.get("LV_STEP") or 0)
            if seq not in emails or step >= len(emails[seq]) or not a.get("LV_START"): continue
            e = emails[seq][step]
            start = dt.datetime.strptime(a["LV_START"][:10], "%Y-%m-%d").replace(tzinfo=dt.timezone.utc)
            if NOW < start + dt.timedelta(days=e["day"]): continue
            brevo("/smtp/email", "POST", {"sender": sender, "replyTo": sender, "to": [{"email": c["email"]}], "subject": e["subject"],
                  "htmlContent": e["html"] + footer, "tags": [f"{seq}-{step}"]})
            brevo("/contacts/" + urllib.parse.quote(c["email"]), "PUT", {"attributes": {"LV_STEP": step + 1}})
            sent += 1
            if sent >= 250: print("daily cap reached"); return
        offset += 500
        if len(cs) < 500: break
    print("emails sent:", sent)


def main():
    if not (GT and BK): sys.exit("Missing GUMROAD_TOKEN or BREVO_API_KEY secret")
    acc = brevo("/account")
    addr = acc.get("address", {})
    sender = {"email": os.environ.get("SENDER_EMAIL") or acc["email"], "name": "Levi"}
    # Never print the account owner's street address. Set POSTAL_ADDRESS (e.g. a PO box) to show a full one.
    place = os.environ.get("POSTAL_ADDRESS") or ", ".join(x for x in (addr.get("city"), addr.get("country")) if x)
    footer = (f'<p style="color:#888;font-size:12px;margin-top:32px">You got this because you downloaded something from '
              f'levitheblue.gumroad.com. Don\'t want these? Reply "stop" or <a href="mailto:{sender["email"]}?subject=unsubscribe">unsubscribe</a>.'
              f'<br>{place}</p>')
    if os.environ.get("TEST") == "true":  # manual check: send the first kit email to the account owner only
        e = json.load(open("emails.json"))["kit"][0]
        brevo("/smtp/email", "POST", {"sender": sender, "replyTo": sender, "to": [{"email": acc["email"]}], "subject": e["subject"],
              "htmlContent": e["html"] + footer, "tags": ["test"]})
        print("test email sent"); return
    list_id = setup()
    import_sales(list_id)
    send_due(list_id, json.load(open("emails.json")), sender, footer)


if __name__ == "__main__":
    main()
