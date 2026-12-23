"""Offline tests: made-up packages, good and hostile, through the reader, the request checker and the builder."""
import hashlib, io, json, os, shutil, struct, subprocess, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
from PIL import Image
import build, common, submit
from ps3pkg import KEY, BadPackage, Pkg

def png(w, h, c): b = io.BytesIO(); Image.new("RGB", (w, h), c).save(b, "PNG"); return b.getvalue()
def sfo(d):
    keys = b""; data = b""; idx = b""
    for k, v in sorted(d.items()): v = v.encode() + b"\0"; idx += struct.pack("<HHIII", len(keys), 0x204, len(v), len(v), len(data)); keys += k.encode() + b"\0"; data += v
    k = 20 + len(idx); return b"\0PSF" + struct.pack("<IIII", 0x101, k, k + len(keys), len(d)) + idx + keys + data
def pkg(files, final=False, kind=1):
    n = len(files); names = b""; body = b""; table = b""; at = n * 32; total_names = sum((len(f) + 15) & ~15 for f in files); d = at + total_names
    for f, v in files.items(): table += struct.pack(">IIQQII", at + len(names), len(f), d + len(body), len(v), 3, 0); names += f.encode().ljust((len(f) + 15) & ~15, b"\0"); body += v.ljust((len(v) + 15) & ~15, b"\0")
    plain = table + names + body; dig = hashlib.sha1(plain).digest()[:16]; iv = bytes(range(16))
    if final: enc = subprocess.run(["openssl", "enc", "-aes-128-ctr", "-K", KEY, "-iv", iv.hex()], input=plain, capture_output=True, check=True).stdout
    else:
        base = dig[:8] * 2 + dig[8:] * 2 + bytes(24); enc = b"".join(bytes(x ^ y for x, y in zip(plain[i:i + 16], hashlib.sha1(base + struct.pack(">Q", i // 16)).digest())) for i in range(0, len(plain), 16))
    h = struct.pack(">4sHHIIIIQQQ", b"\x7fPKG", 0x8000 if final else 0, kind, 0xC0, 5, 0x80, n, 0x80 + len(enc) + 0x60, 0x80, len(enc)) + b"UP0001-TEST00001_00-0000000000000000".ljust(48, b"\0") + dig + iv
    return h + enc + bytes(0x60)
GOOD = {"PARAM.SFO": sfo({"TITLE": "Test App", "TITLE_ID": "TEST00001", "APP_VER": "01.20"}), "ICON0.PNG": png(320, 176, (200, 40, 40)), "USRDIR/EBOOT.BIN": b"x" * 5000}
FORM = """### App name\n\n%(name)s\n\n### Developer\n\nSomeone\n\n### Is this your app?\n\nYes, I made it or work on it\n\n### Category\n\nTool\n\n### One line about it\n\nDoes a useful thing.\n\n### Description\n\n%(desc)s\n\n### GitHub project\n\n%(repo)s\n\n### Package file name\n\n_No response_\n\n### Direct package link\n\n%(url)s\n\n### Version\n\n_No response_\n\n### Works on\n\n- [X] CFW\n- [ ] HEN\n\n### Tags\n\nfiles, Useful\n\n### Needs these apps\n\n_No response_\n\n### Screenshots\n\n_No response_"""
def form(**k): return FORM % {"name": "Test App", "desc": "A long enough description of a useful app.", "repo": "https://github.com/someone/test-app", "url": "_No response_", **k}

served = {"data": pkg(GOOD), "tag": "v1.2"}
def fake_download(url, path, cap=0): open(path, "wb").write(served["data"]); return len(served["data"]), hashlib.sha256(served["data"]).hexdigest()
def fake_release(repo, pat): return {"url": f"https://github.com/{repo}/releases/download/x/test.pkg", "tag": served["tag"], "date": "2026-12-01", "notes": "# Head\n-Fixed <b>it</b> 🎉\n- See https://x.y", "stamp": hashlib.sha256(served["data"]).hexdigest(), "downloads": 7}

def main():
    here = os.getcwd(); t = tempfile.mkdtemp(); common.ROOT = build.ROOT = submit.ROOT = t; build.CACHE = t + "/cache/packages.json"; os.makedirs(t + "/apps"); os.makedirs(t + "/shots"); os.chdir(t)
    real_release = common.latest_release; build.download = submit.download = fake_download; build.latest_release = submit.latest_release = fake_release
    def raises(data, text):
        open("p", "wb").write(data)
        try: Pkg("p")
        except BadPackage as e: assert text in str(e), e
        else: assert 0, "accepted a bad package: " + text
    for final in (0, 1):
        open("p", "wb").write(pkg(GOOD, final)); p = Pkg("p"); assert (p.title_id, p.title, p.version) == ("TEST00001", "Test App", "01.20") and p.get("ICON0.PNG") == GOOD["ICON0.PNG"]; p.f.close()
    raises(b"<html>not found</html>" * 20, "not a PlayStation"); raises(pkg(GOOD)[:-50], "incomplete"); raises(pkg(GOOD, kind=2), "PSP or Vita"); raises(pkg({"A": b"1"}), "no PARAM.SFO")
    raises(pkg({**GOOD, "PARAM.SFO": sfo({"TITLE_ID": "../../etc"})}), "9 capital"); raises(pkg({**GOOD, "PARAM.SFO": b"\0PSF" + b"\xff" * 40}), "damaged")
    good = pkg(GOOD)
    for i in range(0, 0x80 + 32 * 3, 3):                                       # any corrupted header byte is refused or harmless, never a crash
        b = bytearray(good); b[i] ^= 0xFF; open("p", "wb").write(b)
        try: Pkg("p").f.close()
        except BadPackage: pass

    def run(mode, body):
        json.dump({"issue": {"body": body, "number": 1}}, open("ev.json", "w")); os.environ["GITHUB_EVENT_PATH"] = "ev.json"; sys.argv = ["submit.py", mode]; submit.main(); return open("state.txt").read(), open("result.md", encoding="utf8").read()
    quiet, sys.stdout = sys.stdout, io.StringIO()
    try:
        s, r = run("check", form()); assert s == "ready" and "TEST00001" in r and not os.listdir("apps"), r
        assert run("accept", form())[0] == "needs-changes", "approved without a check"
        open("last_check.txt", "w").write(r); served["data"] = pkg({**GOOD, "USRDIR/EBOOT.BIN": b"evil" * 900}); s, x = run("accept", form()); assert s == "needs-changes" and "changed after" in x and not os.listdir("apps"), "published a swapped package"
        served["data"] = good; assert run("accept", form(name="Other"))[0] == "needs-changes", "published an edited request"
        s, x = run("accept", form()); assert s == "published" and os.listdir("apps") == ["test-app.json"], x
        s, x = run("check", form()); assert "replaces" in x
        for k in ({"repo": "a/b; rm -rf /"}, {"repo": "_No response_"}, {"repo": "_No response_", "url": "http://x.y/z.pkg"}, {"repo": "_No response_", "url": "https://x.y/z.pkg"}, {"desc": "short"}, {"name": "../../../x`$(id)`", "desc": "<script>"}): assert run("check", form(**k))[0] == "needs-changes", k
        s, x = run("check", form(name="../../etc/passwd")); assert submit.read(form(name="../../etc/passwd"))[0]["name"] and submit.slug("../../etc/passwd") == "etc-passwd"
        assert run("check", "")[0] == "needs-changes" and run("check", "### App name\n\n" * 500)[0] == "needs-changes"
        e, _ = submit.read(form(desc="Hello @everyone <img src=x> [link](https://evil) ![p](https://evil/x.png) and more words here")); assert "<" not in e["description"] and "evil" not in e["description"]

        build.main(); c = json.load(open("catalog.json", encoding="utf8")); a = c["packages"][0]; assert a["id"] == "test-app" and a["version"] == "1.2" and a["package"]["sha256"] == hashlib.sha256(good).hexdigest() and a["changelog"][0]["notes"] == "Fixed it." and "demo" not in c, a
        assert Image.open("art/test-app/cover.jpg").size == (512, 288) and Image.open("art/test-app/banner.jpg").size == (1152, 324)
        served["data"], served["tag"] = b"broken", "v1.3"; build.main(); assert json.load(open("catalog.json"))["packages"][0]["version"] == "1.2", "a broken release replaced a good one"
        served["data"] = pkg({**GOOD, "PARAM.SFO": sfo({"TITLE": "X", "TITLE_ID": "HACK00001"})}); build.main(); assert json.load(open("catalog.json"))["packages"][0]["package"]["titleId"] == "TEST00001", "the app ID changed silently"
        def gone(*_): raise common.Gone("deleted")
        build.latest_release = gone; before = open("catalog.json").read()
        try: build.main(); assert 0, "published an empty catalogue"
        except SystemExit: assert open("catalog.json").read() == before
    finally: sys.stdout = quiet
    asset = lambda n: {"name": n, "id": 1, "size": 1, "updated_at": "", "browser_download_url": "u", "download_count": 2}; rel = lambda t, *a, **k: {"tag_name": t, "draft": False, "prerelease": False, "published_at": "2026-01-01T", "body": None, "assets": [asset(x) for x in a], **k}
    common.github = lambda p: [rel("d", "a.pkg", draft=True), rel("b", "a.pkg", prerelease=True), rel("s", "src.zip"), rel("v2", "a.pkg", "readme.txt"), rel("v1", "a.pkg")]
    assert real_release("o/r", "*.pkg")["tag"] == "v2" and real_release("o/r", "*.pkg")["downloads"] == 6
    common.github = lambda p: [rel("v2", "a.pkg", "b.pkg")]
    try: real_release("o/r", "*.pkg"); assert 0
    except common.Problem as e: assert "narrower" in str(e)
    os.chdir(here); shutil.rmtree(t, ignore_errors=True); print("tool tests passed")
main()
