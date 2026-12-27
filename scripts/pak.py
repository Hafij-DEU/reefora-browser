"""Reads and writes Chromium .pak files (version 5)."""
import gzip, struct
class Pak:
    def __init__(self, path):
        b = open(path, "rb").read()
        v, self.enc, n, al = struct.unpack("<IBxxxHH", b[:12]); assert v == 5
        e = [struct.unpack_from("<HI", b, 12 + 6 * i) for i in range(n + 1)]
        self.order = [k for k, _ in e[:n]]
        self.data = {e[i][0]: b[e[i][1]:e[i + 1][1]] for i in range(n)}
        o = 12 + 6 * (n + 1)
        self.alias = [struct.unpack_from("<HH", b, o + 4 * i) for i in range(al)]
    def get(self, k):
        d = self.data[k]; return gzip.decompress(d) if d[:2] == b"\x1f\x8b" else d
    def put(self, k, d):
        self.data[k] = gzip.compress(d, 9, mtime=0) if self.data[k][:2] == b"\x1f\x8b" else d
    def save(self, path):
        out = struct.pack("<IBxxxHH", 5, self.enc, len(self.order), len(self.alias))
        pos = 12 + 6 * (len(self.order) + 1) + 4 * len(self.alias); body = b""; parts = []
        for k in self.order: out += struct.pack("<HI", k, pos); parts.append(self.data[k]); pos += len(self.data[k])
        out += struct.pack("<HI", 0, pos) + b"".join(struct.pack("<HH", *a) for a in self.alias)
        open(path, "wb").write(out + b"".join(parts))
