"""Post this week's Agritech Awareness content to LinkedIn, X and Instagram through Buffer.

Run by .github/workflows/social-post.yml. The website is the source of truth:
  * Weekly post: on its Tuesday (social/posts.json), from the time set there (Lagos time).
    Weeks with a carousel post it as ONE post: all slides as an Instagram carousel,
    a swipeable PDF document on LinkedIn, and the first 4 slides on X (X's maximum).
    Other weeks post the flyer.
  * Video weeks: the full-length video lives on the website (data.json res.rec).
    Social media gets the short version (10 to 15 minutes): video/wkNN-social.mp4,
    or the file named in res.rec.social. It is posted only once it is in the repo,
    so on the website. LinkedIn and Instagram get the short version; X gets its
    first 2 min 20 s (X's limit for standard accounts) and a link to the website.
    With no short version, the website video is used if it is 15 minutes or less.
Everything posted is logged in social/posted.json, so nothing goes out twice.

Modes (env MODE): dry-run (default: print, post nothing), check (list Buffer
channels and whether automatic posting is on), draft (send the chosen week to
Buffer as drafts only: nothing is published or logged), live (post).
WEEK may be a week number or the key of a one-off post, such as vision-video.
"""
import base64, datetime as dt, json, os, subprocess, sys, tempfile, time
import urllib.error, urllib.request

API = "https://api.buffer.com"
UPLOAD = "https://uploads.buffer.com/uploads"
WAT = dt.timezone(dt.timedelta(hours=1))
X_MAX_SECONDS = 140
X_MAX_IMAGES = 4
SOCIAL_MAX_SECONDS = 15 * 60   # Instagram's longest video
CATCH_UP_DAYS = 3          # a flyer missed by a late run still goes out within this many days
MODE = os.environ.get("MODE", "dry-run")
KEY = os.environ.get("BUFFER_API_KEY", "").strip().strip("'\"").removeprefix("Bearer ").strip()
ONLY_WEEK, _, ONLY_PLATFORM = os.environ.get("WEEK", "").strip().partition("/")   # e.g. "1" or "1/instagram"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLATFORMS = ["linkedin", "x", "instagram"]
SITE_URL = "https://divinevictor.github.io/agritech-awareness/"
CLIP_LINE = "The first 2 minutes are here; the full session is on our website."


def log(*a): print(*a, flush=True)


# ---------- Buffer API ----------
def gql(query, variables=None):
    req = urllib.request.Request(API, json.dumps({"query": query, "variables": variables or {}}).encode(),
                                 {"Content-Type": "application/json", "Authorization": f"Bearer {KEY}",
                                  "User-Agent": "agritech-awareness-poster/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            out = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 401:
            sys.exit("Buffer refused the API key (401). Create a new key at publish.buffer.com/settings/api "
                     "and save it again as the BUFFER_API_KEY secret, with nothing else around it.")
        raise
    if out.get("errors"):
        raise RuntimeError(json.dumps(out["errors"])[:800])
    return out["data"]


def organization_id():
    orgs = gql("query { account { organizations { id name } } }")["account"]["organizations"]
    if not orgs:
        raise RuntimeError("No Buffer organization found for this API key.")
    return orgs[0]["id"]


def channels(org):
    chs = gql("query($o: OrganizationId!) { channels(input: {organizationId: $o}) { id name service isQueuePaused } }",
              {"o": org})["channels"]
    found = {}
    for c in chs:
        s = (c["service"] or "").lower()
        p = ("linkedin" if "linkedin" in s else "instagram" if "instagram" in s
             else "x" if s == "x" or "twitter" in s else None)
        if p and p not in found:
            found[p] = c
    for p in PLATFORMS:   # optional override with repository variables
        cid = os.environ.get(f"BUFFER_{p.upper()}_CHANNEL_ID")
        if cid:
            found[p] = {"id": cid, "name": "(from repository variable)", "service": p}
    return found


def upload_file(org, path):
    size = os.path.getsize(path)
    if size > 100 * 1024 * 1024:
        raise RuntimeError(f"{path} is over 100 MB; compress it first.")
    meta = ",".join(f"{k} {base64.b64encode(v.encode()).decode()}"
                    for k, v in (("filename", os.path.basename(path)), ("organizationId", org)))
    with open(path, "rb") as f:
        data = f.read()
    req = urllib.request.Request(UPLOAD, data, method="POST", headers={
        "Authorization": f"Bearer {KEY}", "Tus-Resumable": "1.0.0",
        "Content-Type": "application/offset+octet-stream", "Upload-Length": str(size), "Upload-Metadata": meta})
    with urllib.request.urlopen(req, timeout=600) as r:
        asset = json.load(r)
    return wait_ready(org, asset)


def wait_ready(org, asset):
    wait = 5
    while asset.get("status") == "processing":
        time.sleep(wait)
        wait = min(wait * 2, 60)
        q = gql("query($o: OrganizationId!, $ids: [String!]) { assets(input: {organizationId: $o, ids: $ids}) "
                "{ edges { node { id status type } } } }", {"o": org, "ids": [asset["id"]]})
        asset = q["assets"]["edges"][0]["node"]
    if asset.get("status") == "failed":
        raise RuntimeError(f"Buffer could not process asset {asset.get('id')}")
    return asset["id"]


_ig_fields = None
def instagram_fields():
    """Read, from the live schema, the Instagram post options (type enum, shouldShareToFeed)."""
    global _ig_fields
    if _ig_fields is not None:
        return _ig_fields
    _ig_fields = {"path": ["metadata", "instagram"], "types": [], "feed": True}
    try:
        def typ(name):
            return gql("query($n: String!) { __type(name: $n) { inputFields { name type { name kind ofType { name kind ofType { name } } } } "
                       "enumValues { name } } }", {"n": name})["__type"] or {}
        def tname(f):
            t = f["type"]
            while t and not t.get("name"):
                t = t.get("ofType")
            return t and t["name"]
        cp = {f["name"]: f for f in typ("CreatePostInput").get("inputFields") or []}
        md = {f["name"]: f for f in typ(tname(cp["metadata"])).get("inputFields") or []}
        ig = {f["name"]: f for f in typ(tname(md["instagram"])).get("inputFields") or []}
        if "type" in ig:
            _ig_fields["types"] = [v["name"] for v in typ(tname(ig["type"])).get("enumValues") or []]
        _ig_fields["feed"] = "shouldShareToFeed" in ig
        log(f"  Instagram post options from Buffer: type {_ig_fields['types'] or '(not listed)'}, shouldShareToFeed {_ig_fields['feed']}")
    except Exception as e:
        log("  (could not read Instagram post options from Buffer's schema; using type post/reel)", str(e)[:200])
    return _ig_fields


def instagram_metadata(kind):
    f = instagram_fields()
    want = "reel" if kind == "video" else "post"
    t = next((v for v in f["types"] if v.lower() == want), want)
    inner = {"type": t}
    if f["feed"]:
        inner["shouldShareToFeed"] = True
    return {"instagram": inner}


def create_thread(channel_id, items, when=None, draft=False, first_image=None):
    """An X thread: items are the post texts in order; each replies to the one before.
    first_image: an uploaded image asset id for post 1 (the article cover)."""
    soon = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=3)
    due = (max(when.astimezone(dt.timezone.utc), soon) if when else soon).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    inp = {"text": items[0], "channelId": channel_id, "schedulingType": "automatic", "mode": "customScheduled",
           "dueAt": due, "metadata": {"twitter": {"thread": [
               {"text": t, **({"assets": [{"image": {"id": first_image}}]} if i == 0 and first_image else {})}
               for i, t in enumerate(items)]}}}
    if first_image:
        inp["assets"] = [{"image": {"id": first_image}}]
    if draft:
        inp.update(mode="addToQueue", saveToDraft=True)
        inp.pop("dueAt")
    q = """mutation($input: CreatePostInput!) { createPost(input: $input) {
        __typename ... on PostActionSuccess { post { id } } ... on MutationError { message } } }"""
    res = gql(q, {"input": inp})["createPost"]
    if res.get("__typename") != "PostActionSuccess":
        raise RuntimeError(res.get("message") or json.dumps(res))
    return res["post"]["id"]


def create_post(channel_id, text, assets, platform, when=None, draft=False):
    """assets: list of (kind, asset_id, title) in order; kind is image, video or document.
    when: the time it should go out; Buffer holds it until then (at least 3 minutes from now)."""
    soon = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=3)
    due = max(when.astimezone(dt.timezone.utc), soon) if when else soon
    due = due.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    inp = {"text": text, "channelId": channel_id, "schedulingType": "automatic", "mode": "customScheduled",
           "dueAt": due,
           "assets": [{kind: ({"id": aid, "title": title} if kind == "document" else {"id": aid})}
                      for kind, aid, title in assets]}
    if draft:
        inp.update(mode="addToQueue", saveToDraft=True)
        inp.pop("dueAt")
    if platform == "instagram":
        inp["metadata"] = instagram_metadata(assets[0][0])
    q = """mutation($input: CreatePostInput!) { createPost(input: $input) {
        __typename ... on PostActionSuccess { post { id } } ... on MutationError { message } } }"""
    res = gql(q, {"input": inp})["createPost"]
    if res.get("__typename") != "PostActionSuccess":
        raise RuntimeError(res.get("message") or json.dumps(res))
    return res["post"]["id"]


def _fields(name, kind="inputFields"):
    t = gql("query($n: String!) { __type(name: $n) { inputFields { name } fields { name } possibleTypes { name } } }",
            {"n": name})["__type"] or {}
    return [f["name"] for f in (t.get(kind) or [])]


def publish_now(org, read_only=False):
    """Publish at once the posts already handed to Buffer for ONLY_WEEK (e.g. vision-video)."""
    done = load("social/posted.json", {})
    keys = [k for k in done if k.startswith(ONLY_WEEK + "-") or k.startswith(f"wk{ONLY_WEEK}-")]
    if not keys:
        sys.exit(f"No logged posts for {ONLY_WEEK}.")
    inp_fields = _fields("PublishPostNowInput")
    post_fields = _fields("Post", "fields")
    log("  PublishPostNowInput:", inp_fields)
    idf = next((f for f in ("id", "postId") if f in inp_fields), inp_fields[0])
    linkf = [f for f in ("status", "sentAt", "externalLink", "serviceLink", "link") if f in post_fields]
    for k in keys if not read_only else []:
        pid = done[k]["post"]
        q = "mutation($i: PublishPostNowInput!) { publishPostNow(input: $i) { __typename ... on MutationError { message } } }"
        try:
            r = gql(q, {"i": {idf: pid}})["publishPostNow"]
            log(f"  {k}: {r}")
        except Exception as e:
            log(f"  {k}: FAILED {e}")
    if not read_only:
        time.sleep(60)
    for k in keys:
        pid = done[k]["post"]
        try:
            r = gql("query($i: PostId!) { post(input: {id: $i}) { " + " ".join(linkf or ["id"]) + " } }", {"i": pid})
            log(f"  {k} now: {r}")
        except Exception as e:
            log(f"  {k}: could not read back ({str(e)[:200]})")


# ---------- what to post ----------
def load(p, default=None):
    fp = os.path.join(ROOT, p)
    if not os.path.exists(fp):
        return default
    with open(fp, encoding="utf-8") as f:
        return json.load(f)


def x_clip(src):
    out = os.path.join(tempfile.mkdtemp(), os.path.splitext(os.path.basename(src))[0] + "-x.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-t", str(X_MAX_SECONDS),
                    "-vf", "scale='min(1280,iw)':-2", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                    "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", out], check=True)
    return out


def duration(path):
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                             capture_output=True, text=True, check=True).stdout
        return float(out.strip())
    except Exception:
        return None


def social_video(n, rec):
    """The short version for social media, or None if there isn't one yet."""
    for rel in (rec.get("social"), f"video/wk{n:02d}-social.mp4"):
        if rel and os.path.exists(os.path.join(ROOT, rel)):
            return rel
    full = rec.get("file")
    if full and os.path.exists(os.path.join(ROOT, full)):
        secs = duration(os.path.join(ROOT, full))
        if secs is not None and secs <= SOCIAL_MAX_SECONDS:
            return full
        log(f"Week {n}: the website video is longer than 15 minutes; add video/wk{n:02d}-social.mp4 (the short version).")
    return None


def jobs(today, now):
    posts = load("social/posts.json")
    site = {w["n"]: w for w in load("data.json")["weeks"]}
    done = {} if os.environ.get("FORCE") == "1" and ONLY_WEEK else load("social/posted.json", {})
    hh, mm = map(int, posts["post_time_wat"].split(":"))
    for w in posts["weeks"]:
        n = w["n"]
        if ONLY_WEEK and str(n) != ONLY_WEEK:
            continue  # (a one-off key matches no week)
        d = dt.date.fromisoformat(w["date"])
        due = dt.datetime(d.year, d.month, d.day, hh, mm, tzinfo=WAT)
        # weekly post: on its Tuesday from the posting time, or a few days late if a run was missed
        if ONLY_WEEK or (due <= now and (today - d).days <= CATCH_UP_DAYS):
            car = w.get("carousel")
            for p in PLATFORMS:
                if f"wk{n}-flyer-{p}" in done:
                    continue
                if car and p == "linkedin":
                    assets = [("document", car["pdf"], car["pdf_title"])]
                elif car:
                    assets = [("image", f, None) for f in car["slides"][:X_MAX_IMAGES if p == "x" else 10]]
                else:
                    assets = [("image", w["images"][p], None)]
                yield f"wk{n}-flyer-{p}", p, w["flyer"][p], assets, None
        if not w["video"] or (due > now and not ONLY_WEEK):
            continue
        # recording: only once it is on the website, and never before its own flyer
        rec = (site.get(n, {}).get("res") or {}).get("rec") or {}
        short = social_video(n, rec) if not all(f"wk{n}-video-{p}" in done for p in PLATFORMS) else None
        if short:
            for p in PLATFORMS:
                if f"wk{n}-video-{p}" not in done:
                    yield f"wk{n}-video-{p}", p, w["recording"][p], [("video", short, None)], None
        elif rec.get("url"):
            for p in PLATFORMS:
                if f"wk{n}-video-{p}" not in done:
                    text = w["recording"][p].replace(CLIP_LINE, "Watch the full session.")
                    if p != "instagram":
                        text += f"\n\nRecording: {rec['url']}"
                    yield f"wk{n}-video-{p}", p, text, [("image", w["images"][p], None)], None
        elif d <= today and not rec.get("file"):
            log(f"Week {n}: video week, but its video is not on the website yet, so no video is posted.")
    # X threads for the Friday LinkedIn articles (social/threads.json): only ones marked approved
    for t in (load("social/threads.json", {}) or {}).get("threads", []):
        if not t.get("approved") and not (MODE in ("draft", "dry-run") and ONLY_WEEK == t["key"]):
            continue
        d = dt.date.fromisoformat(t["date"])
        h, m = map(int, t["time_wat"].split(":"))
        at = dt.datetime(d.year, d.month, d.day, h, m, tzinfo=WAT)
        if (ONLY_WEEK and ONLY_WEEK != t["key"]) or (not ONLY_WEEK and not (0 <= (today - d).days <= CATCH_UP_DAYS)):
            continue
        if f"{t['key']}-x" not in done:
            link = t.get("link") or SITE_URL
            yield f"{t['key']}-x", "x", [x.replace("{link}", link) for x in t["posts"]], [("thread", t.get("image"), None)], at
    # one-off posts (such as the vision video): handed to Buffer on their day, to go out at their time
    for e in posts.get("extras", []):
        d = dt.date.fromisoformat(e["date"])
        h, m = map(int, e["time_wat"].split(":"))
        at = dt.datetime(d.year, d.month, d.day, h, m, tzinfo=WAT)
        if (ONLY_WEEK and ONLY_WEEK != e["key"]) or (not ONLY_WEEK and not (0 <= (today - d).days <= CATCH_UP_DAYS)):
            continue
        for p in PLATFORMS:
            if f"{e['key']}-{p}" not in done:
                yield f"{e['key']}-{p}", p, e["text"][p], [("video", e["video"][p], None)], at


def main():
    now = dt.datetime.now(WAT)
    today = now.date()
    log(f"Mode: {MODE}. Now in Lagos: {now:%Y-%m-%d %H:%M}.")
    if MODE != "dry-run" and not KEY:
        sys.exit("BUFFER_API_KEY secret is not set. Add it under Settings > Secrets and variables > Actions.")
    org = chs = None
    if MODE == "check":
        log("Automatic posting: " + ("ON" if os.environ.get("POSTING_ENABLED") == "true" else
                                     "OFF (set the repository variable POSTING_ENABLED to true)"))
    if MODE in ("check", "live", "draft", "publish-now", "status"):
        org = organization_id()
        chs = channels(org)
        try:
            cf = _fields("Channel", "fields")
            extra = [f for f in ("type", "displayName", "serviceId", "isDisconnected", "url", "externalLink") if f in cf]
            if extra:
                for c in gql("query($o: OrganizationId!) { channels(input: {organizationId: $o}) { id service " + " ".join(extra) + " } }", {"o": org})["channels"]:
                    log("  channel:", c)
        except Exception as e:
            log("  (channel details unavailable)", str(e)[:200])
        for p in PLATFORMS:
            c = chs.get(p)
            log(f"  {p:9} -> " + (f"{c['name']} ({c['id']})" + (" [queue paused]" if c.get("isQueuePaused") else "")
                                  if c else "NOT CONNECTED in Buffer"))
        if MODE == "check":
            instagram_fields()
            li = chs.get("linkedin")
            if li:
                try:
                    r = gql("query($o: OrganizationId!, $c: [ChannelId!]) { posts(input: {organizationId: $o, filter: {channelIds: $c}}) "
                            "{ edges { node { id status text sentAt } } } }", {"o": org, "c": [li["id"]]})
                    for e in r["posts"]["edges"]:
                        n = e["node"]; log("  linkedin post:", n["id"], n["status"], n.get("sentAt"), (n["text"] or "")[:60].replace("\n", " "))
                except Exception as e:
                    log("  (could not list LinkedIn posts)", str(e)[:300])
            return
    if MODE in ("publish-now", "status"):
        publish_now(org, read_only=(MODE == "status"))
        return
    todo = list(jobs(today, now))
    if not todo:
        log("Nothing to post now.")
        return
    done = load("social/posted.json", {})
    failed = 0
    if ONLY_PLATFORM:
        todo = [t for t in todo if t[1] == ONLY_PLATFORM]
    for key, p, text, assets, when in todo:
        shown = "\n--- next post in thread ---\n".join(text) if isinstance(text, list) else text
        log(f"\n== {key} (" + ", ".join(f"{k}: {a}" for k, a, _ in assets) + ")"
            + (f", at {when:%Y-%m-%d %H:%M} Lagos time" if when else "") + f"\n{shown}\n")
        if MODE not in ("live", "draft"):
            continue
        if p not in chs:
            log(f"  skipped: no {p} channel connected in Buffer")
            failed += 1
            continue
        try:
            if assets[0][0] == "thread":
                if os.environ.get("FORCE") == "1":
                    when = None
                img = upload_file(org, os.path.join(ROOT, assets[0][1])) if assets[0][1] else None
                pid = create_thread(chs[p]["id"], text, when, draft=(MODE == "draft"), first_image=img)
                if MODE == "draft":
                    log(f"  saved as a draft in Buffer (post {pid}); nothing published")
                    continue
                done[key] = {"post": pid, "at": dt.datetime.now(WAT).isoformat(timespec="minutes")}
                with open(os.path.join(ROOT, "social/posted.json"), "w") as fh:
                    json.dump(done, fh, indent=1, sort_keys=True)
                log(f"  sent to Buffer (post {pid})" + (f"; it goes out at {when:%Y-%m-%d %H:%M} Lagos time" if when else ""))
                continue
            ids = []
            for kind, rel, title in assets:
                path = os.path.join(ROOT, rel)
                f = x_clip(path) if (p == "x" and kind == "video") else path
                ids.append((kind, upload_file(org, f), title))
            if os.environ.get("FORCE") == "1":
                when = None   # a forced re-post goes out now
            pid = create_post(chs[p]["id"], text, ids, p, when, draft=(MODE == "draft"))
            if MODE == "draft":
                log(f"  saved as a draft in Buffer (post {pid}); nothing published")
                continue
            done[key] = {"post": pid, "at": dt.datetime.now(WAT).isoformat(timespec="minutes")}
            with open(os.path.join(ROOT, "social/posted.json"), "w") as fh:
                json.dump(done, fh, indent=1, sort_keys=True)
            log(f"  sent to Buffer (post {pid}); " + (f"it goes out at {when:%H:%M} Lagos time" if when and when > dt.datetime.now(WAT) else "it goes out in about 3 minutes"))
        except Exception as e:
            failed += 1
            log(f"  FAILED: {e}")
    if failed:
        sys.exit(f"{failed} post(s) failed; see above. They are retried on the next run.")


if __name__ == "__main__":
    main()
