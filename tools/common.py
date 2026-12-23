"""Shared by the request checker and the catalogue builder."""
import fnmatch, hashlib, io, json, os, re, unicodedata, urllib.error, urllib.parse, urllib.request
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
CATS = {"Game": "games", "Emulator or retro": "retro", "Tool": "tools", "System": "system", "Theme or mod": "themes"}
COMPAT = ["CFW", "HEN", "PS1", "PS2", "PSP"]
MAX_PKG = 4 << 30
Image.MAX_IMAGE_PIXELS = 40_000_000

class Problem(Exception): """Something the submitter can fix; the text is shown to them."""
class Gone(Problem): """The file was removed (404/410), as opposed to a passing network error."""

class HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, url):
        if not url.startswith("https://"): raise Problem("the link redirects to an insecure address")
        new = super().redirect_request(req, fp, code, msg, headers, url)
        if new and urllib.parse.urlsplit(url).netloc != urllib.parse.urlsplit(req.full_url).netloc: new.remove_header("Authorization")
        return new
opener = urllib.request.build_opener(HttpsOnly)

def open_url(url, token=None):
    if not url.startswith("https://"): raise Problem("links must start with https://")
    h = {"User-Agent": "database-ps3-catalog"}
    if token: h["Authorization"] = "Bearer " + token
    try: return opener.open(urllib.request.Request(urllib.parse.quote(url, safe=":/?&=%#+~@!$,;'()*[]"), headers=h), timeout=60)
    except urllib.error.HTTPError as e:
        if e.code in (404, 410): raise Gone(f"the link does not work (error {e.code})")
        raise Problem(f"the server answered with error {e.code}")
    except (urllib.error.URLError, OSError, ValueError) as e: raise Problem(f"could not connect ({getattr(e, 'reason', e)})")

def download(url, path, cap=MAX_PKG):
    """Saves url to path and returns (size, sha256)."""
    h = hashlib.sha256(); n = 0
    with open_url(url) as r, open(path, "wb") as f:
        try:
            while b := r.read(1 << 20):
                n += len(b); h.update(b); f.write(b)
                if n > cap: raise Problem("the file is too large (the limit is 4 GB)")
        except OSError as e: raise Problem(f"the download stopped partway ({e})")
    return n, h.hexdigest()

def github(path):
    with open_url("https://api.github.com/" + path, os.environ.get("GH_TOKEN")) as r: return json.load(r)

def latest_release(repo, pattern):
    """Newest non-draft, non-prerelease release that carries exactly one matching package."""
    try: rels = github(f"repos/{repo}/releases?per_page=30")
    except Gone: raise Gone(f"the GitHub project {repo} was not found")
    rels = [r for r in rels if not r["draft"]]
    for r in [r for r in rels if not r["prerelease"]] + [r for r in rels if r["prerelease"]]:
        a = [a for a in r["assets"] if fnmatch.fnmatch(a["name"].lower(), pattern.lower()) and a["name"].lower().endswith(".pkg")]
        if len(a) > 1: raise Problem(f"release {r['tag_name']} has {len(a)} files matching {pattern}: {', '.join(x['name'] for x in a[:6])}. Use a narrower file name pattern")
        if a: return {"url": a[0]["browser_download_url"], "tag": r["tag_name"], "date": r["published_at"][:10], "notes": r["body"] or "", "stamp": f"{a[0]['id']}:{a[0]['size']}:{a[0]['updated_at']}",
                      "downloads": sum(x["download_count"] for q in rels for x in q["assets"] if fnmatch.fnmatch(x["name"].lower(), pattern.lower()))}
    raise Problem(f"no release of {repo} contains a .pkg matching {pattern}")

def plain(s, n, lines=False):
    """User text as one safe line: no markup, no control characters, trimmed at a word."""
    s = re.sub(r"<!--.*?-->|<[^>]{1,200}>", " ", str(s), flags=re.S); s = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", s); s = re.sub(r"https?://\S+", "", s); s = re.sub(r"[*_`#>|~]+", "", s)
    s = " ".join("".join(c if c.isprintable() and unicodedata.category(c) not in ("So", "Mn", "Co") else " " for c in s).split())
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0].rstrip(" ,.;:") + "…"
def notes(body):
    """The first few real lines of a release description."""
    out = [plain(re.sub(r"^\s*([-*+]+|\d+\.\s)\s*", "", l), 160) for l in body.splitlines() if l.strip() and not l.lstrip().startswith(("#", "|", "```", "---", "<img", "!["))]
    return plain(" ".join(x if x[-1] in ".!?…" else x + "." for x in out if len(x) > 3)[:900], 230) or "No release notes."
def slug(s): return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:48].strip("-")

def picture(raw):
    try: im = Image.open(io.BytesIO(raw)); im.load(); return im.convert("RGBA")
    except Exception: raise Problem("a picture could not be read")
def flat(im):
    b = Image.new("RGB", im.size, (12, 17, 32)); b.paste(im, (0, 0), im); return b
def art(icon, pic, out):
    """Makes the store's cover and banner out of the pictures that ship inside the package. Returns an accent colour."""
    os.makedirs(out, exist_ok=True); src = flat(pic or icon)
    def back(w, h, blur, dim): return ImageEnhance.Brightness(ImageOps.fit(src, (w, h), Image.LANCZOS).filter(ImageFilter.GaussianBlur(blur))).enhance(dim)
    c = back(512, 288, 14 if pic else 26, .6 if pic else .5); i = ImageOps.contain(icon, (400, 220), Image.LANCZOS); c.paste(i, ((512 - i.width) // 2, (288 - i.height) // 2), i); c.save(f"{out}/cover.jpg", quality=88)
    b = back(1152, 324, 14 if pic else 40, .7 if pic else .6); i = ImageOps.contain(icon, (480, 230), Image.LANCZOS); b.paste(i, (1152 - 90 - i.width, (324 - i.height) // 2), i)
    b.save(f"{out}/banner.jpg", quality=86)
    best, col = -1, (111, 168, 255)
    for n, rgb in flat(icon).resize((64, 36)).quantize(12).convert("RGB").getcolors(4096):
        h, s, v = __import__("colorsys").rgb_to_hsv(*[x / 255 for x in rgb]); score = n ** .5 * s * (v > .25)
        if score > best and s > .25: best, col = score, tuple(int(255 * x) for x in __import__("colorsys").hsv_to_rgb(h, min(s, .75), max(v, .85)))
    return "%02X%02X%02X" % col

def load_apps():
    out = {}
    for f in sorted(os.listdir(f"{ROOT}/apps")):
        if f.endswith(".json") and not f.startswith("_"): out[f[:-5]] = json.load(open(f"{ROOT}/apps/{f}", encoding="utf8"))
    return out
def save_json(path, d):
    t = json.dumps(d, indent=1, ensure_ascii=False) + "\n"; open(path + ".tmp", "w", encoding="utf8", newline="\n").write(t); os.replace(path + ".tmp", path)
