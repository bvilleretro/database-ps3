#!/usr/bin/env python3
"""Turns a filled-in request form (a GitHub issue) into an app entry.
   submit.py check   downloads and tests the package, writes result.md + state.txt
   submit.py accept  does the same again, then writes apps/<id>.json and screenshots
The issue text is written by strangers: it is only ever read from the event file, never put in a shell command."""
import json, os, re, sys, tempfile
from common import *
from ps3pkg import BadPackage, Pkg

ASK = {"name": "App name", "author": "Developer", "own": "Is this your app?", "category": "Category", "tagline": "One line about it", "description": "Description", "repo": "GitHub project", "asset": "Package file name", "url": "Direct package link", "version": "Version", "compat": "Works on", "tags": "Tags", "requires": "Needs these apps", "shots": "Screenshots"}
RETAIL = re.compile(r"(BC|BL|NP)[A-Z]{2}\d{5}")

def fields(body):
    out = {}; parts = re.split(r"^### (.+?)\s*$", (body or "").replace("\r", ""), flags=re.M)
    for h, v in zip(parts[1::2], parts[2::2]):
        for k, label in ASK.items():
            if h == label and k not in out: v = v.strip(); out[k] = "" if v == "_No response_" else v
    return out

def read(body):
    f = fields(body); bad, e = [], {}
    def need(k, n, least=2):
        e[k] = plain(f.get(k, ""), n)
        if len(e[k]) < least: bad.append(f"**{ASK[k]}** is missing or too short.")
    need("name", 48); need("author", 40); need("tagline", 80, 8); need("description", 420, 30)
    e["category"] = CATS.get(f.get("category", ""));
    if not e["category"]: bad.append("Choose a **Category**.")
    e["compat"] = [c for c in COMPAT if re.search(rf"^- \[[xX]\] {c}\b", f.get("compat", ""), re.M)]
    if not e["compat"]: bad.append("Tick at least one box under **Works on**.")
    e["tags"] = [t for t in dict.fromkeys(plain(t, 18).lower() for t in f.get("tags", "").split(",")) if t][:6]; e["requires"] = [t for t in dict.fromkeys(slug(t) for t in f.get("requires", "").split(",")) if t][:6]
    repo = re.sub(r"^https?://(www\.)?github\.com/", "", f.get("repo", "").strip()).removesuffix("/").removesuffix(".git"); repo = "/".join(repo.split("/")[:2]); url = f.get("url", "").strip()
    if repo:
        if not re.fullmatch(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}", repo): bad.append("**GitHub project** should look like `owner/project`.")
        e["repo"] = repo; e["asset"] = f.get("asset", "").strip() or "*.pkg"
        if not re.fullmatch(r"[\w .*?()+\[\]-]{1,100}", e["asset"]): bad.append("**Package file name** has characters that are not allowed.")
    elif re.fullmatch(r"https://[^\s<>\"'`]{4,400}", url):
        e["url"] = url; e["version"] = plain(f.get("version", ""), 20); e["updated"] = __import__("datetime").date.today().isoformat()
        if not re.search(r"\d", e["version"]): bad.append("With a **Direct package link**, fill in the **Version** too.")
    else: bad.append("Give either a **GitHub project** or a **Direct package link** that starts with `https://`.")
    e["_shots"] = list(dict.fromkeys(re.findall(r"https://(?:github\.com/user-attachments/assets/[\w-]+|user-images\.githubusercontent\.com/[\w./-]+|raw\.githubusercontent\.com/[\w./%-]+)", f.get("shots", ""))))[:6]
    e["_own"] = f.get("own", ""); return e, bad

def check(body, dest):
    """Returns (entry, facts, errors, warnings); on success the package has really been downloaded and opened."""
    e, bad = read(body); warn, facts, shots = [], {}, []; apps = load_apps()
    if bad: return e, facts, bad, warn, shots
    e["id"] = next((i for i, a in apps.items() if e.get("repo") and a.get("repo", "").lower() == e["repo"].lower() and a.get("asset") == e["asset"]), None) or slug(e["name"])
    if not e["id"]: return e, facts, ["**App name** needs at least one letter or digit from A to Z."], warn, shots
    try:
        r = latest_release(e["repo"], e["asset"]) if e.get("repo") else {"url": e["url"], "tag": e["version"], "date": e["updated"], "stamp": e["url"]}
        size, sha = download(r["url"], f"{dest}/p.pkg"); p = Pkg(f"{dest}/p.pkg")
        icon = p.get("ICON0.PNG"); pic = p.get("PIC1.PNG"); picture(icon) if icon else bad.append("The package has no menu icon (ICON0.PNG)."); pic and picture(pic); p.f.close()
        facts = {"Package": r["url"].rsplit("/", 1)[-1], "Release": r["tag"], "Size": f"{size / 1048576:.1f} MB", "App ID": p.title_id, "Name on the PS3 menu": p.title, "Version inside": p.version, "SHA-256": sha}
        if RETAIL.fullmatch(p.title_id): warn.append(f"The app ID {p.title_id} is in the range used by commercial games. Many homebrew apps do this, but make sure this is not a retail game.")
        if size > 1 << 30: warn.append("This package is over 1 GB, which is unusual for homebrew.")
        for i, a in json.load(open(f"{ROOT}/cache/packages.json")).items() if os.path.exists(f"{ROOT}/cache/packages.json") else []:
            if a["titleId"] == p.title_id and i != e["id"]: warn.append(f"`{i}` already uses this app ID, so the two cannot be installed together.")
    except (Problem, BadPackage) as x: bad.append(f"Package: {x}.")
    for u in e["_shots"]:
        try: download(u, f"{dest}/s", 20 << 20); shots.append(flat(picture(open(f"{dest}/s", "rb").read())))
        except Problem as x: warn.append(f"Screenshot {len(shots) + 1} was skipped: {x}.")
    if e["id"] in apps: warn.append(f"`{e['id']}` is already in the catalogue, so accepting this **replaces** its entry.")
    for q in e["requires"]:
        if q not in apps: warn.append(f"It needs `{q}`, which is not in the catalogue.")
    if not e["_own"].startswith("Yes"): warn.append("The sender says this is **not their own app**. Check that the developer is happy for it to be listed.")
    return e, facts, bad, warn, shots

def main():
    mode = sys.argv[1]; issue = json.load(open(os.environ["GITHUB_EVENT_PATH"], encoding="utf8"))["issue"]; body = issue["body"] or ""; stamp = hashlib.sha256(body.encode()).hexdigest()[:16]; q = lambda s: "`" + str(s).replace("`", "'").replace("\n", " ")[:300] + "`"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        e, facts, bad, warn, shots = check(body, t); sha = facts.get("SHA-256", "")
        if mode == "accept" and not bad:
            seen = open("last_check.txt", encoding="utf8").read() if os.path.exists("last_check.txt") else ""
            if f"checked:{stamp}:{sha}" not in seen: bad.append("The request or its package changed after the last check, so it was not published. Read the new check below, then add the **approved** label again.")
        if mode == "accept" and not bad:
            entry = {k: v for k, v in e.items() if not k.startswith("_") and k != "id"}; old = load_apps().get(e["id"], {}); entry["featured"] = old.get("featured", False); save_json(f"{ROOT}/apps/{e['id']}.json", entry)
            if shots:
                d = f"{ROOT}/shots/{e['id']}"; os.makedirs(d, exist_ok=True)
                for f in os.listdir(d): os.remove(f"{d}/{f}")
                for n, im in enumerate(shots): ImageOps.fit(im, (640, 360), Image.LANCZOS).save(f"{d}/{n + 1}.jpg", quality=86)
    md = []
    if bad: md += ["### Not ready yet", "", "Edit the request above to fix this. It is checked again each time you save.", ""] + [f"- {b}" for b in bad]
    elif mode == "accept": md += ["### Published", "", f"**{q(e['name'])}** is in the catalogue as `{e['id']}`. Consoles pick it up within a few minutes." + (" New GitHub releases are picked up automatically." if e.get("repo") else "")]
    else: md += ["### All checks passed", "", "The package downloads and opens correctly. A person still has to approve it: these checks show it is a valid PS3 package, not that it is safe or legal."]
    if facts: md += ["", "| | |", "|---|---|"] + [f"| {k} | {q(v)} |" for k, v in facts.items()]
    if shots: md += [f"| Screenshots | {len(shots)} |"]
    if warn and mode == "check": md += ["", "**Please look at**", ""] + [f"- {w}" for w in warn]
    md += ["", f"<!-- checked:{stamp}:{sha} -->"]
    open("result.md", "w", encoding="utf8").write("\n".join(md)); open("state.txt", "w").write("needs-changes" if bad else "published" if mode == "accept" else "ready"); print("\n".join(md))
if __name__ == "__main__": main()
