"""Lê só alguns arquivos de um .zip grande na internet, por pedidos de faixa."""
import io, urllib.request, zipfile, collections, os
U = "https://zenodo.org/records/11637681/files/bressay.zip"
class Faixa(io.RawIOBase):
    def __init__(s, u):
        s.u, s.p, s.c = u, 0, {}
        r = urllib.request.urlopen(urllib.request.Request(u, headers={"Range": "bytes=0-0", "User-Agent": "x"}), timeout=60)
        s.n = int(r.headers["Content-Range"].split("/")[1])
    def seekable(s): return True
    def readable(s): return True
    def tell(s): return s.p
    def seek(s, o, w=0): s.p = [0, s.p, s.n][w] + o; return s.p
    def bloco(s, i):
        if i not in s.c:
            a = i * 2**21; s.c[i] = urllib.request.urlopen(urllib.request.Request(s.u, headers={"Range": f"bytes={a}-{min(s.n, a + 2**21) - 1}", "User-Agent": "x"}), timeout=60).read()
        return s.c[i]
    def readinto(s, b):
        k = min(len(b), s.n - s.p)
        if k <= 0: return 0
        r = s.bloco(s.p // 2**21)[s.p % 2**21:][:k]
        b[:len(r)] = r; s.p += len(r); return len(r)
def abre(): return zipfile.ZipFile(io.BufferedReader(Faixa(U), 1 << 16))
if __name__ == "__main__":
    z = abre(); n = z.namelist(); print(len(n))
    c = collections.Counter(os.path.dirname(x) for x in n)
    print(*list(c.items())[:5], *c.most_common(15), sep="\n")
    print([x for x in n if x.count("/") <= 2][:60]); print(n[:: max(1, len(n) // 30)])
