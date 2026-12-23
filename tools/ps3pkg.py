"""Reads a PS3 .pkg without installing it: header, PARAM.SFO and menu pictures. Never runs anything inside."""
import hashlib, re, struct, subprocess

KEY = "2e7b71d7c9c9a14ea3221f188828b8f8"      # the public PS3 package key every open-source packager ships with

class BadPackage(Exception): pass

class Pkg:
    def __init__(self, path):
        self.f = open(path, "rb"); h = self.f.read(0x80)
        if len(h) < 0x80 or h[:4] != b"\x7fPKG": raise BadPackage("this is not a PlayStation package file")
        _, self.rev, self.type, _, _, _, self.count, self.total, self.off, self.size = struct.unpack(">4sHHIIIIQQQ", h[:48])
        if self.type != 1: raise BadPackage("this package is for a PSP or Vita, not a PS3")
        self.f.seek(0, 2); real = self.f.tell()
        if self.total != real: raise BadPackage(f"the package is incomplete or damaged (it says {self.total} bytes, the file has {real})")
        if self.off + self.size > real or not 0 < self.count <= 200000: raise BadPackage("the package header is damaged")
        self.content_id = h[0x30:0x60].rstrip(b"\0").decode("ascii", "replace"); self.digest, self.iv = h[0x60:0x70], h[0x70:0x80]
        self.files = {}; table = self.read(0, self.count * 32)
        for i in range(self.count):
            no, nl, fo, fs, flags, _ = struct.unpack(">IIQQII", table[i * 32:i * 32 + 32])
            if nl > 1024 or no + nl > self.size or fo + fs > self.size: raise BadPackage("the package file list is damaged")
            if flags & 0xFF != 4 and (nl < 24): self.files[self.read(no, nl).decode("utf8", "replace")] = (fo, fs)   # only short names matter: PARAM.SFO, ICON0.PNG, PIC1.PNG
        if "PARAM.SFO" not in self.files: raise BadPackage("the package has no PARAM.SFO, so it cannot appear on the PS3 menu")
        self.sfo = self._sfo(self.get("PARAM.SFO", 1 << 20))
        self.title_id = str(self.sfo.get("TITLE_ID", "")); self.title = " ".join(str(self.sfo.get("TITLE", "")).split()); self.version = str(self.sfo.get("APP_VER") or self.sfo.get("VERSION") or "")
        if not re.fullmatch(r"[A-Z0-9]{9}", self.title_id): raise BadPackage("the app ID (TITLE_ID) must be 9 capital letters and digits")
    def read(self, at, n):
        start = at & ~15; pad = at - start; want = (pad + n + 15) & ~15; self.f.seek(self.off + start); d = self.f.read(want)
        if self.rev & 0x8000:                                    # finalized: AES-CTR, so any block can be read on its own
            iv = (int.from_bytes(self.iv, "big") + start // 16) % (1 << 128)
            d = subprocess.run(["openssl", "enc", "-aes-128-ctr", "-d", "-K", KEY, "-iv", f"{iv:032x}"], input=d, capture_output=True, check=True).stdout
        else:                                                    # debug: SHA-1 key stream
            a, b = self.digest[:8], self.digest[8:]; base = a + a + b + b + bytes(24); out = bytearray(d)
            for i in range(0, len(d), 16):
                k = hashlib.sha1(base + struct.pack(">Q", (start + i) // 16)).digest()
                for j in range(min(16, len(d) - i)): out[i + j] ^= k[j]
            d = bytes(out)
        return d[pad:pad + n]
    def get(self, name, cap=16 << 20):
        if name not in self.files: return None
        o, n = self.files[name]
        if n > cap: raise BadPackage(f"{name} is unreasonably large")
        return self.read(o, n)
    @staticmethod
    def _sfo(s):
        if s[:4] != b"\0PSF": raise BadPackage("PARAM.SFO is damaged")
        k, v, n = struct.unpack("<III", s[8:20]); out = {}
        try:
            for i in range(min(n, 200)):
                ko, fmt, ln, _, do = struct.unpack("<HHIII", s[20 + i * 16:36 + i * 16]); raw = s[v + do:v + do + ln]; key = s[k + ko:s.index(b"\0", k + ko)].decode("ascii")
                out[key] = struct.unpack("<I", raw)[0] if fmt == 0x404 else raw.split(b"\0")[0].decode("utf8", "replace")
        except (struct.error, ValueError): raise BadPackage("PARAM.SFO is damaged")
        return out
