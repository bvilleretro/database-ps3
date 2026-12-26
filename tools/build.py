#!/usr/bin/env python3
"""apps/*.json -> catalog.json + art/. Follows each project's newest release; only new packages are downloaded."""
import json, os, shutil, sys, tempfile, zipfile
from common import *
from ps3pkg import BadPackage, Pkg

CACHE = f"{ROOT}/cache/packages.json"

def resolve(id_, a):
    return latest_release(a["repo"], a.get("asset", "*.pkg")) if a.get("repo") else {"url": a["url"], "tag": a["version"], "date": a["updated"], "notes": a.get("notes", ""), "stamp": a["url"], "downloads": 0}
def unzip(path):
    """Replaces a zip with the first package inside it; size and checksum stay those of the download."""
    with zipfile.ZipFile(path) as z:
        name = next((n for n in z.namelist() if n.lower().endswith(".pkg")), None)
        if not name: raise Problem("the zip has no .pkg inside")
        with z.open(name) as src, open(path + ".x", "wb") as dst: shutil.copyfileobj(src, dst)
    os.replace(path + ".x", path)
def inspect(id_, r):
    """Downloads one package and records everything the store needs to know about it."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        size, sha = download(r["url"], f"{t}/p.pkg")
        if zipfile.is_zipfile(f"{t}/p.pkg"): unzip(f"{t}/p.pkg")
        p = Pkg(f"{t}/p.pkg"); icon, pic = p.get("ICON0.PNG"), p.get("PIC1.PNG")
        if not icon: raise Problem("the package has no ICON0.PNG")
        info = {"stamp": r["stamp"], "size": size, "sha256": sha, "titleId": p.title_id, "appVer": p.version, "title": p.title, "accent": art(picture(icon), picture(pic) if pic else None, f"{ROOT}/art/{id_}")}; p.f.close(); return info

def versioned(path): return f"{path}?v={hashlib.sha256(open(f'{ROOT}/{path}', 'rb').read()).hexdigest()[:8]}"     # a new picture gets a new address, so consoles can keep the old ones
def media(id_, name): return versioned(f"art/{id_}/{name}.jpg")

def main():
    apps = load_apps(); cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}; out, problems = [], []
    for id_, a in apps.items():
        old = cache.get(id_)
        try:
            r = resolve(id_, a); c = old
            if not c or c["stamp"] != r["stamp"] or not os.path.exists(f"{ROOT}/art/{id_}/cover.jpg"):
                print("reading", id_, r["tag"], flush=True); c = inspect(id_, r)
                if old and old["titleId"] != c["titleId"]: raise Problem(f"the app ID changed from {old['titleId']} to {c['titleId']}; a person should look at this")
            c["release"] = {k: r[k] for k in ("url", "tag", "date", "notes", "downloads")}; cache[id_] = c
        except Gone as e: problems.append(f"{id_}: removed from the catalogue, {e}"); continue
        except (Problem, BadPackage) as e:                      # keep the last good release rather than dropping the app
            problems.append(f"{id_}: {e}" + ("; keeping the previous release" if old else "; not listed")); c = old
            if not c: continue
        r = c["release"]; v = r["tag"][1:] if re.match(r"[vV]\d", r["tag"]) else r["tag"]
        shots = [f"shots/{id_}/{f}" for f in sorted(os.listdir(f"{ROOT}/shots/{id_}"))][:6] if os.path.isdir(f"{ROOT}/shots/{id_}") else []
        out.append({"id": id_, "name": a["name"], "author": a["author"], "version": plain(v, 20), "category": a["category"], "tagline": a["tagline"], "description": a["description"], "tags": a.get("tags", []), "compat": a["compat"], "sizeMB": round(c["size"] / 1048576, 2),
            "downloads": r["downloads"], "updated": r["date"], "accent": c["accent"], "featured": bool(a.get("featured")), "requires": a.get("requires", []), "changelog": [{"v": plain(v, 20), "notes": notes(r["notes"])}],
            "media": {"cover": media(id_, "cover"), "banner": media(id_, "banner"), "shots": [versioned(s) for s in shots]}, "package": {"url": r["url"], "sha256": c["sha256"], "titleId": c["titleId"], "appVer": c["appVer"]}})
    if apps and not out: sys.exit("No app could be read. Leaving the published catalogue as it is.\n" + "\n".join(problems))
    ids = {a["id"] for a in out}; seen = {}
    for a in out:
        a["requires"] = [r for r in a["requires"] if r in ids]
        if a["package"]["titleId"] in seen: problems.append(f"{a['id']}: uses the same app ID as {seen[a['package']['titleId']]}, so only one can be installed at a time")
        seen[a["package"]["titleId"]] = a["id"]
    for d in (set(os.listdir(f"{ROOT}/art")) if os.path.isdir(f"{ROOT}/art") else set()) - set(apps): shutil.rmtree(f"{ROOT}/art/{d}")
    os.makedirs(f"{ROOT}/cache", exist_ok=True); save_json(CACHE, {k: v for k, v in cache.items() if k in apps}); zipped = [a for a in out if a["package"]["url"].lower().endswith(".zip")]      # apps older than 1.96 would save the zip as a package
    save_json(f"{ROOT}/catalog.json", {"schema": 1, "name": "BvilleRetro", "packages": [a for a in out if a not in zipped], "zipped": zipped})
    report = f"{len(out)} of {len(apps)} apps listed.\n" + "".join(f"- {p}\n" for p in problems); print(report)
    if os.environ.get("GITHUB_STEP_SUMMARY"): open(os.environ["GITHUB_STEP_SUMMARY"], "a").write(report)
if __name__ == "__main__": main()
