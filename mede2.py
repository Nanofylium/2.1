import difflib, io, json, os, subprocess, sys, tempfile, time
from datetime import date
from PIL import Image
repo, parte = sys.argv[1], sys.argv[3]; arqs = []
for a in sys.argv[2].split('+'):
    r, n = a.split(":"); arqs.append((r, n))
from app import manuscrito as M
subprocess.run("curl -sSL -o l.tgz https://github.com/ggml-org/llama.cpp/releases/download/b13886/llama-b13886-bin-ubuntu-x64.tar.gz; mkdir l; tar xf l.tgz -C l; mkdir -p d/ia", shell=True, check=True)
b = subprocess.run("find l -name llama-server", shell=True, capture_output=True, text=True).stdout.split()[0]; M._motor = lambda p: b
ps = [subprocess.Popen(["curl", "-sSL", "--retry", "3", "-o", "d/ia/" + a, f"https://huggingface.co/{r}/resolve/main/{a}"]) for r, a in arqs]; arqs = [a for r, a in arqs]; [p.wait() for p in ps]
M.MODELO = {"nome": "", "arquivos": [{"nome": a, "tamanho": os.path.getsize("d/ia/" + a)} for a in arqs]}
ia = M.IA("d")
vl, vd = M._limpo, ia._desligar
def limpo(t): r = vl(t); print("TEXTO", repr(r)); return r
def desl():
    try: print("MEM", [l for l in open(f"/proc/{ia._proc.pid}/status") if "VmHWM" in l or "RssAnon" in l])
    except Exception as e: print(e)
    vd()
M._limpo, ia._desligar = limpo, desl
sem = lambda t: M._plano(t)
g = json.load(open("t/gab.json"))
if parte == "c":
    import shutil; shutil.copy("tests/manuscritos/caderno.jpg", "t/mixcad.jpg")
    g["mixcad"] = [["compra", "2026-09-07", 64000, "Casa Verde"], ["compra", "2026-09-07", 137500, "Gesseiro Ivo"], ["compra", "2026-09-09", 8350, "Ferragem Lima"], ["entrada", "2026-09-09", 290000, "Mercado Bom Preço"], ["compra", "2026-09-09", 31000, "Loca Mais"]]
tot = dict.fromkeys(("linhas", "achadas", "valor", "data", "tipo", "quem"), 0); calado = avisado = 0; letras = []; T = []
def ler(img, esc):
    s = io.BytesIO(); im = Image.open(img); im.thumbnail((int(im.width * esc), 9999)); im.save(s, "JPEG", quality=88); t = time.time(); r = ia._uma("f", s.getvalue()); print("FOLHA", img, r["folha"], "|", r["titulo"], "|", r["total"], len(r["itens"])); return r["itens"], time.time() - t
M.date = type("D", (date,), {"today": classmethod(lambda c: date(2027, 1, 1))})
ns = [n for n in g if n.startswith("nota")] if parte == "a" else [n for n in g if not n.startswith("nota")]
for n in ns:
    try: r, s = ler(f"t/{n}.jpg", 1)
    except Exception as e: print(n, "ERRO", repr(e), flush=True); tot["linhas"] += len(g[n]); continue
    r2 = []
    if False: r2, s2 = ler(f"t/{n}.jpg", float(sys.argv[5])); print("seg2", round(s2))
    T.append(round(s)); tot["linhas"] += len(g[n]); tot["achadas"] += len(r)
    if n.startswith("mix"):  # a ordem é livre: casa cada anotação com a linha mais parecida
        falta = list(r); par = []
        for l in g[n]:
            k = max(falta, key=lambda x: 3 * (x["valor"] == l[2]) + 2 * (x["data"] == l[1]) + difflib.SequenceMatcher(None, sem(x["quem"]), sem(l[3])).ratio(), default=None)
            if k is not None: falta.remove(k); par.append(k)
            if k and len(l) > 4: print("OBRA", sem(l[4]) in sem(k["obra"]), k["obra"])
        for x in falta: print("SOBRA", n, x)
        r = par
    for i, (x, l) in enumerate(zip(r, g[n])):
        rt = difflib.SequenceMatcher(None, sem(x["escrito"]), sem(l[3])); q = {"valor": x["valor"] == l[2], "data": x["data"] == l[1], "tipo": not l[0] or x["tipo"] == l[0], "quem": not l[0] or difflib.SequenceMatcher(None, sem(x["quem"]), sem(l[3])).ratio() > .8}
        if not l[0]: letras.append(1 - sum(m.size for m in rt.get_matching_blocks()) / len(l[3]))
        for k, v in q.items():
            tot[k] += v
            if not v: avisado += k in x["duvidas"]; calado += k not in x["duvidas"]
        y = r2[i] if i < len(r2) else None
        if not all(q.values()) or x["duvidas"] or not l[0]: print(n, i, [k for k in q if not q[k]], "DUV", x["duvidas"], "|", x["escrito"], "| certo:", l[1], l[2] / 100, l[3], "|| 2a:", y and (y["data"], y["valor"] / 100), flush=True)
if parte == "c":
    from PIL import ImageDraw, ImageFont
    im = Image.new("RGB", (900, 1300), "white"); d = ImageDraw.Draw(im); f = ImageFont.load_default(36)
    for i, l in enumerate(["DEPOSITO EXEMPLO LTDA", "CNPJ 11.222.333/0001-81", "CUPOM FISCAL ELETRONICO", "Emissao 05/10/2026 10:32", "1 AREIA MEDIA M3 2 UN X 150,00  300,00", "2 CIMENTO 50KG 3 UN X 40,00  120,00", "VALOR TOTAL R$ 420,00", "FORMA DE PAGAMENTO PIX"]): d.text((40, 60 + 90 * i), l, fill="black", font=f)
    im.save("t/cupom.jpg"); Image.effect_noise((1200, 900), 40).convert("RGB").save("t/parede.jpg")
    for n in ("cupom", "parede"): print(ler(f"t/{n}.jpg", 1))
print("NOTAS", repo, parte, tot, "erros avisados", avisado, "calados", calado, "letras perdidas", round(sum(letras) / max(1, len(letras)), 3), "s", T)
