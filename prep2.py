import io, json, os, random, re, collections
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
import prep as P  # monta as notas 0 a 5
R = random.Random(11); z = P.z; n = P.n
W = collections.defaultdict(list)
for x in n:
    if "/words/" in x and x.endswith(".txt"): W[x.split("/")[3]].append(x)
import time; T0 = time.time(); print(len(W), list(W)[:2], list(W.values())[0][:3])
S = [k for k in P.test if len(W.get(k, [])) > 60 or any(k in q for q in ())]
ch = S or sorted(W); R.shuffle(ch); print(len(S), ch[:5]); g = {}
def palavras(k):
    o = []
    for x in R.sample(sorted(W[k]), min(45, len(W[k]))):
        t = z.read(x).decode().strip()
        if re.fullmatch(r"[A-Za-zÀ-ú]{4,12}", t): o.append((t, Image.open(io.BytesIO(z.read(x[:-4] + ".png"))).convert("L")))
    return o
i = 0
for k in ch:
    if i == 5: break
    o = palavras(k)
    print(k, len(W[k]), len(o), round(time.time() - T0), len(z.fp.raw.c) if hasattr(z.fp, "raw") else "", flush=True)
    if len(o) < 11: continue
    L = 5; w, h = 1500, 260 + L * 125; im = Image.new("RGB", (w, h), (243, 238, 224)); d = ImageDraw.Draw(im)
    for y in range(150, h, 62): d.line((0, y, w, y), fill=(172, 190, 214), width=2)
    cor = R.choice([(28, 40, 110), (30, 30, 34)])
    def num(x, y, t):
        for c in t:
            if c.isdigit():
                q = Image.fromarray(R.choice(P.G[int(c)])); q = q.crop(q.getbbox()); hh = int(R.uniform(38, 48)); ww = max(6, int(q.width * hh / q.height)); q = q.resize((ww, hh), Image.LANCZOS).filter(ImageFilter.GaussianBlur(.8)).point(lambda v: 255 if v > 150 else v)
                im.paste(cor, (int(x), int(y + 14 + R.uniform(-3, 3))), q); x += ww + R.uniform(3, 7)
            elif c == "/": d.line((x, y + 64, x + 18, y + 12), fill=cor, width=4); x += 26
            else: d.line((x + 2, y + 54, x - 3, y + 66 if c == "," else y + 58), fill=cor, width=5); x += 12
        return x
    mes = R.randint(3, 11); num(70, 40, f"{mes:02}/2026"); ls = []
    for l in range(L):
        y = 175 + l * 125; dia = R.randint(1, 28); v = R.choice([R.randint(1500, 99999), R.randint(100000, 1999999)]); s = f"{v // 100:,}".replace(",", ".") + f",{v % 100:02}"
        x = num(60 + R.randint(0, 30), y, f"{dia:02}/{mes:02}") + 40; t = []
        for _ in range(2):
            a, q = o.pop(); m = Image.eval(q, lambda v: 255 - v); m = m.point(lambda v: 0 if v < 60 else min(255, int(v * 1.5))); hh = int(R.uniform(58, 74)); ww = int(m.width * hh / m.height); m = m.resize((ww, hh), Image.LANCZOS); im.paste(cor, (int(x), y), m); x += ww + 35; t.append(a)
        num(max(x + 30, 1050), y, s); ls.append(["", f"2026-{mes:02}-{dia:02}", v, " ".join(t)])
    a = np.asarray(im).astype(float); gy, gx = np.mgrid[0:h, 0:w]; a *= (0.72 + 0.28 * gx / w)[..., None]; a += np.random.default_rng(i).normal(0, 7, a.shape)
    im = Image.fromarray(a.clip(0, 255).astype("uint8")).rotate(R.uniform(-2.5, 2.5), expand=True, fillcolor=(70, 60, 50), resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(.9)); im.save(f"t/real{i}.jpg", quality=80); g[f"real{i}"] = ls; i += 1
json.dump({**P.gab, **g}, open("t/gab.json", "w"), ensure_ascii=False)
import base64
for j in range(i):
    im = Image.open(f"t/real{j}.jpg"); im.thumbnail((900, 900)); s = io.BytesIO(); im.save(s, "JPEG", quality=70); print("PRINT", f"real{j}.jpg", base64.b64encode(s.getvalue()).decode())
