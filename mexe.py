"""Folhas desarrumadas: partes fora de ordem, colunas, notas tortas."""
import json, os, random, sys
src = open("prep.py").read(); exec(src[:src.index("N = [")])
R.seed(21); E_, C_ = "entrada", "compra"
def bloco(im, x, y, ang, fonte, tam, cor, linhas, reais=False, passo=1.55):
    m = Image.new("RGB", (1500, int(tam * passo * (len(linhas) + 1))), (0, 0, 0))
    for i, l in enumerate(linhas): escreve(m, 10, 8 + i * tam * passo, l, fonte, tam, (255, 255, 255), reais)
    m = m.convert("L"); m = m.crop(m.getbbox()).rotate(ang, expand=True, resample=Image.BICUBIC); im.paste(cor, (x, y), m)
def folha(nome, i, W, H, blocos, riscos=()):
    im = Image.new("RGB", (W, H), (243, 238, 224)); d = ImageDraw.Draw(im)
    for y in range(150, H, 62): d.line((0, y, W, y), fill=(172, 190, 214), width=2)
    for r in riscos: d.line(r, fill=(30, 30, 34), width=4)
    for b in blocos: bloco(im, *b)
    a = np.asarray(im).astype(float); gy, gx = np.mgrid[0:H, 0:W]; a *= (0.72 + 0.28 * gx / W)[..., None]; a += np.random.default_rng(i).normal(0, 7, a.shape)
    im = Image.fromarray(a.clip(0, 255).astype("uint8")).rotate(R.uniform(-2, 2), expand=True, fillcolor=(70, 60, 50), resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(.9)); im.save(f"t/{nome}.jpg", quality=80)
P, B = (30, 30, 34), (28, 40, 110)
c, h, z = F["caveat"], F["homemadeapple"], F["zeyada"]
folha("mix0", 1, 1600, 1150, [(880, 60, 0, c, 54, B, ["Outubro 2026", "05/10 areia Silva 420,00", "19/10 recebi Padaria Sol 3.200,00", "08/10 frete Carlos 350,00"]),
    (60, 70, 0, c, 54, B, ["Novembro 2026", "12/11 tinta Loja das Cores 489,90", "03/11 recebi Hotel Mar 7.400,00", "21/11 gasolina Posto 150,00"]),
    (420, 760, 9, c, 50, P, ["esqueci: 28/10 cano Hidro Casa 264,70"])], [(820, 40, 815, 620)])
folha("mix1", 2, 1600, 1300, [(560, 30, 0, h, 34, P, ["Dezembro 2026"]), (60, 760, -3, h, 30, P, ["Obra Casa Verde", "dia 4 telhas Telhado Bom 2.118,40", "dia 15 pedreiro João 660,00"]),
    (800, 190, 3, h, 30, P, ["Obra Escola Girassol", "dia 9 tijolo Olaria Norte 1.780,00", "dia 2 parafusos Ferragem Lima 87,50"]), (70, 250, 2, h, 30, P, ["Recebido", "dia 10 Escola Girassol 8.500,00", "dia 20 Casa Verde 5.300,00"])], [(60, 700, 1500, 690)])
folha("mix2", 3, 1500, 1500, [(700, 1050, 4, z, 62, B, ["Julho 2026", "03/07 recebi de Roberto 2.600,00", "29/07 aluguel betoneira 450,00"]), (80, 60, -4, z, 62, B, ["Agosto 2026", "17/08 argamassa Casa Piso 529,00", "08/08 porcelanato Casa Piso 4.867,10"]),
    (780, 480, 0, z, 62, P, ["07/08 veio do Hotel Mar", "15.400,00"]), (60, 700, -8, z, 62, P, ["16/07 disco Ferragem Lima", "74,90"])], [(740, 420, 1420, 410), (740, 420, 735, 700)])
g = {"mix0": [[C_, "2026-10-05", 42000, "Silva"], [E_, "2026-10-19", 320000, "Padaria Sol"], [C_, "2026-10-08", 35000, "Carlos"], [C_, "2026-11-12", 48990, "Loja das Cores"], [E_, "2026-11-03", 740000, "Hotel Mar"], [C_, "2026-11-21", 15000, "Posto"], [C_, "2026-10-28", 26470, "Hidro Casa"]],
     "mix1": [[C_, "2026-12-04", 211840, "Telhado Bom", "Casa Verde"], [C_, "2026-12-15", 66000, "João", "Casa Verde"], [C_, "2026-12-09", 178000, "Olaria Norte", "Escola Girassol"], [C_, "2026-12-02", 8750, "Ferragem Lima", "Escola Girassol"], [E_, "2026-12-10", 850000, "Escola Girassol"], [E_, "2026-12-20", 530000, "Casa Verde"]],
     "mix2": [[E_, "2026-07-03", 260000, "Roberto"], [C_, "2026-07-29", 45000, ""], [C_, "2026-08-17", 52900, "Casa Piso"], [C_, "2026-08-08", 486710, "Casa Piso"], [E_, "2026-08-07", 1540000, "Hotel Mar"], [C_, "2026-07-16", 7490, "Ferragem Lima"]]}
json.dump(g, open("t/gab.json", "w"), ensure_ascii=False)
import base64, io
for n in g:
    im = Image.open(f"t/{n}.jpg"); im.thumbnail((900, 900)); s = io.BytesIO(); im.save(s, "JPEG", quality=70); print("PRINT", f"{n}.jpg", base64.b64encode(s.getvalue()).decode())
