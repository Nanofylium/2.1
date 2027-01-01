"""Monta o conjunto de teste: páginas reais do BRESSAY (CC BY 4.0) e cadernos de caixa inventados, com letra de mão."""
import gzip, io, json, os, random, struct, urllib.request
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from faixa import abre
os.makedirs("t", exist_ok=True)
def pega(u): return urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "x"}), timeout=60).read()
R = random.Random(5)
F = {}
for n, c in {"caveat": "Caveat%5Bwght%5D.ttf", "homemadeapple": "HomemadeApple-Regular.ttf", "reeniebeanie": "ReenieBeanie.ttf", "cedarvillecursive": "Cedarville-Cursive.ttf", "nothingyoucoulddo": "NothingYouCouldDo.ttf", "zeyada": "Zeyada.ttf", "lovedbytheking": "LovedbytheKing.ttf", "gaegu": "Gaegu-Regular.ttf"}.items():
    for d in ("ofl", "apache"):
        try: open(f"{n}.ttf", "wb").write(pega(f"https://raw.githubusercontent.com/google/fonts/main/{d}/{n}/{c}")); F[n] = f"{n}.ttf"; break
        except Exception as e: err = e
    else: print(n, err)
print(sorted(F))
for b in ("https://ossci-datasets.s3.amazonaws.com/mnist/", "https://storage.googleapis.com/cvdf-datasets/mnist/"):
    try:
        X = np.frombuffer(gzip.decompress(pega(b + "t10k-images-idx3-ubyte.gz")), np.uint8, offset=16).reshape(-1, 28, 28); Y = np.frombuffer(gzip.decompress(pega(b + "t10k-labels-idx1-ubyte.gz")), np.uint8, offset=8); break
    except Exception as e: print(e)
G = [X[Y == k] for k in range(10)]
import unicodedata
def sem(t): return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")
def escreve(img, x, y, texto, fonte, tam, cor, reais):
    f = ImageFont.truetype(fonte, tam); d = ImageDraw.Draw(img)
    for c in texto:
        if reais and c.isdigit():
            g = Image.fromarray(R.choice(G[int(c)])); g = g.crop(g.getbbox()); h = int(tam * R.uniform(.62, .78)); w = max(6, int(g.width * h / g.height)); g = g.resize((w, h), Image.LANCZOS).filter(ImageFilter.GaussianBlur(.8)).point(lambda v: 255 if v > 150 else v)
            img.paste(cor, (int(x), int(y + tam * .28 + R.uniform(-3, 3))), g); x += w + R.uniform(2, 6)
        else:
            d.text((x, y + R.uniform(-2, 2)), c, font=f, fill=cor); x += f.getlength(c) + R.uniform(-.5, 1.2)
    return x
E_, C_ = "entrada", "compra"
N = [  # fonte, tam, dígitos reais, título, linhas: texto, tipo, data, centavos, quem
 ("caveat", 58, False, "Caixa novembro 2026", [("03/11 recebi Condomínio Aurora 12.000,00", E_, "2026-11-03", 1200000, "Condomínio Aurora"), ("05/11 cimento e areia Depósito Silva 1.345,80", C_, "2026-11-05", 134580, "Depósito Silva"), ("10/11 tinta Loja das Cores 489,90", C_, "2026-11-10", 48990, "Loja das Cores"), ("08/11 gasolina Posto Central 150,00", C_, "2026-11-08", 15000, "Posto Central"), ("21/11 recebi Escola Girassol 8.500,00", E_, "2026-11-21", 850000, "Escola Girassol"), ("25/11 andaime Loca Mais 760,00", C_, "2026-11-25", 76000, "Loca Mais")]),
 ("homemadeapple", 34, False, "Gastos da obra - dezembro 2026", [("02/12 parafusos Ferragem Lima R$ 87,50", C_, "2026-12-02", 8750, "Ferragem Lima"), ("04/12 pedreiro João diária R$ 220,00", C_, "2026-12-04", 22000, "João"), ("09/12 pagamento recebido Clinica Vida R$ 5.300,00", E_, "2026-12-09", 530000, "Clinica Vida"), ("15/12 telhas Casa do Telhado R$ 2.118,40", C_, "2026-12-15", 211840, "Casa do Telhado"), ("12/12 almoço equipe Bar do Zé R$ 96,00", C_, "2026-12-12", 9600, "Bar do Zé")]),
 ("reeniebeanie", 62, True, "Outubro 2026", [("01/10 entrou Padaria Sol 3.200,00", E_, "2026-10-01", 320000, "Padaria Sol"), ("06/10 tijolo Olaria Norte 1.780,00", C_, "2026-10-06", 178000, "Olaria Norte"), ("14/10 frete Carlos 350,00", C_, "2026-10-14", 35000, "Carlos"), ("19/10 cano Hidro Casa 264,70", C_, "2026-10-19", 26470, "Hidro Casa"), ("28/10 entrou Padaria Sol 3.200,00", E_, "2026-10-28", 320000, "Padaria Sol")]),
 ("cedarvillecursive", 40, True, "Caixa da obra - setembro de 2026", [("04/09 recebido Mercado Bom Dia 9.750,00", E_, "2026-09-04", 975000, "Mercado Bom Dia"), ("11/09 fios Eletrica Luz 638,25", C_, "2026-09-11", 63825, "Eletrica Luz"), ("09/09 cimento Deposito Silva 1.092,00", C_, "2026-09-09", 109200, "Deposito Silva"), ("23/09 ajudante Marcos 180,00", C_, "2026-09-23", 18000, "Marcos"), ("30/09 imposto DAS 714,36", C_, "2026-09-30", 71436, "DAS")]),
 ("nothingyoucoulddo", 36, True, "Agosto 2026 - Alex", [("07/08 veio do Hotel Mar 15.400,00", E_, "2026-08-07", 1540000, "Hotel Mar"), ("08/08 porcelanato Casa Piso 4.867,10", C_, "2026-08-08", 486710, "Casa Piso"), ("17/08 argamassa Casa Piso 529,00", C_, "2026-08-17", 52900, "Casa Piso"), ("22/08 uber Ana 43,90", C_, "2026-08-22", 4390, "Ana")]),
 ("zeyada", 62, False, "julho 2026", [("03/07 recebi de Roberto 2.600,00", E_, "2026-07-03", 260000, "Roberto"), ("05/07 massa corrida Tintas Rio 318,00", C_, "2026-07-05", 31800, "Tintas Rio"), ("16/07 disco de corte Ferragem Lima 74,90", C_, "2026-07-16", 7490, "Ferragem Lima"), ("29/07 aluguel betoneira Loca Mais 450,00", C_, "2026-07-29", 45000, "Loca Mais")]),
]
gab = {}
for i, (fo, tam, reais, tit, ls) in enumerate(N):
    if fo not in F: fo = sorted(F)[i % len(F)]
    W, H = 1500, 260 + int(len(ls) * 125)
    im = Image.new("RGB", (W, H), (243, 238, 224)); d = ImageDraw.Draw(im)
    for y in range(150, H, 62): d.line((0, y, W, y), fill=(172, 190, 214), width=2)
    cor = R.choice([(28, 40, 110), (30, 30, 34)])
    ok = "ç" in "".join(chr(c) for c in range(256)) and ImageFont.truetype(F[fo], 40).getmask("ã").getbbox() != ImageFont.truetype(F[fo], 40).getmask("\uffff").getbbox()
    f = (lambda t: t) if ok else sem
    escreve(im, 70, 40, f(tit), F[fo], tam, cor, reais)
    for k, l in enumerate(ls): escreve(im, 60 + R.randint(0, 30), 175 + k * 125, f(l[0]), F[fo], tam, cor, reais)
    a = np.asarray(im).astype(float); gy, gx = np.mgrid[0:H, 0:W]; a *= (0.72 + 0.28 * gx / W)[..., None]; a += np.random.default_rng(i).normal(0, 7, a.shape)
    im = Image.fromarray(a.clip(0, 255).astype("uint8")).rotate(R.uniform(-2.5, 2.5), expand=True, fillcolor=(70, 60, 50), resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(.9))
    im.save(f"t/nota{i}.jpg", quality=80); gab[f"nota{i}"] = [list(x[1:]) for x in ls]
json.dump(gab, open("t/gab.json", "w"), ensure_ascii=False)
z = abre(); n = z.namelist(); test = z.read("bressay/sets/test.txt").decode().split(); S = {t.strip() for t in test}
print({x.split("/")[2] for x in n if x.count("/") > 2}, test[:3])
pg = [x for x in n if x.endswith(".png") and "/pages/" in x and os.path.basename(x)[:-4] in S] or [x for x in n if x.endswith(".png") and "/pages/" in x]
R.shuffle(pg)
for i, p in enumerate(pg[:4]):
    im = Image.open(io.BytesIO(z.read(p))).convert("RGB"); print(p, im.size); im.thumbnail((1600, 2200)); im.save(f"t/pag{i}.jpg", quality=85); open(f"t/pag{i}.txt", "wb").write(z.read(p[:-4] + ".txt"))
if __name__ != "__main__": raise_ = 1
import base64
for x in sorted(os.listdir("t")):
    if x.endswith(".jpg"):
        im = Image.open("t/" + x); im.thumbnail((900, 900)); s = io.BytesIO(); im.save(s, "JPEG", quality=60); print("PRINT", x, base64.b64encode(s.getvalue()).decode())
    elif x.startswith("pag"): print(x, open("t/" + x).read()[:300])
