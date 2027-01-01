import base64, difflib, json, os, re, subprocess, sys, tarfile, time, unicodedata, urllib.request
repo, quant = sys.argv[1:3]
def pega(u, t=60): return urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "x"}), timeout=t)
def j(u): return json.loads(pega(u).read())
def baixa(u, d): subprocess.run(["curl", "-sSL", "--retry", "3", "-o", d, u], check=True)
if not os.path.exists("l"):
    for r in j("https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=30"):
        a = [x for x in r["assets"] if re.search(r"bin-ubuntu-(cpu-)?x64\.(tar\.gz|zip)$", x["name"])]
        if a: break
    print(r["tag_name"], a[0]["name"], [x["name"] for x in r["assets"] if "win" in x["name"] and "cpu" in x["name"]]); baixa(a[0]["browser_download_url"], "l.tgz"); os.makedirs("l"); subprocess.run(["tar", "xf", "l.tgz", "-C", "l"])
fs = [x["path"] for x in j(f"https://huggingface.co/api/models/{repo}/tree/main")]
m = next(x for x in fs if re.search(quant + r"\.gguf$", x, re.I) and "mmproj" not in x.lower()); p = sorted((x for x in fs if "mmproj" in x.lower()), key=lambda x: ("F16" not in x or "BF16" in x, x))[0]
print(m, p, flush=True); t = time.time()
for x, d in ((m, "m.gguf"), (p, "p.gguf")): baixa(f"https://huggingface.co/{repo}/resolve/main/{x}", d)
print("baixou", os.path.getsize("m.gguf") // 10**6, os.path.getsize("p.gguf") // 10**6, int(time.time() - t), "s", flush=True)
b = subprocess.run("find l -name llama-server", shell=True, capture_output=True, text=True).stdout.split()[0]
s = subprocess.Popen([b, "-m", "m.gguf", "--mmproj", "p.gguf", "-c", "8192", "-np", "1", "-t", "4", "--port", "8099", "--host", "127.0.0.1", "--jinja"], stdout=open("s.log", "w"), stderr=subprocess.STDOUT)
for _ in range(180):
    try: pega("http://127.0.0.1:8099/health", 3); break
    except Exception: time.sleep(1)
else: print(open("s.log").read()[-3000:]); sys.exit(1)
def pede(img, texto, esquema=None, n=1600):
    c = {"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(open(img, "rb").read()).decode()}}, {"type": "text", "text": texto}]}], "temperature": 0, "max_tokens": n, "logprobs": True, "top_logprobs": 2, "chat_template_kwargs": {"enable_thinking": False}}
    if esquema: c["response_format"] = {"type": "json_schema", "json_schema": {"name": "r", "schema": esquema, "strict": True}}
    t = time.time(); r = json.loads(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8099/v1/chat/completions", json.dumps(c).encode(), {"Content-Type": "application/json"}), timeout=900).read())
    e = r["choices"][0]; return e["message"]["content"], (e.get("logprobs") or {}).get("content") or [], time.time() - t
S = {"type": "string"}
E = {"type": "object", "properties": {"lancamentos": {"type": "array", "items": {"type": "object", "properties": {"escrito": S, "data": S, "tipo": {"enum": ["entrada", "compra", "incerto"]}, "quem": S, "descricao": S, "valor": S}, "required": ["escrito", "data", "tipo", "quem", "descricao", "valor"]}}}, "required": ["lancamentos"]}
P = """A foto mostra um manuscrito com o controle de dinheiro de uma pequena empresa de construção, em português do Brasil.
Copie cada lançamento, um por linha escrita, na ordem do papel. Não invente, não some e não pule linhas. Títulos e totais não são lançamentos.
- escrito: a linha inteira, exatamente como está no papel.
- data: dia/mês/ano. Se o ano ou o mês só aparece no título, use o do título. Se não der para saber, deixe vazio.
- tipo: "entrada" para dinheiro que a empresa recebeu; "compra" para dinheiro que saiu; "incerto" se não der para saber.
- quem: a pessoa, loja ou empresa que pagou ou recebeu.
- descricao: o que foi comprado ou o motivo.
- valor: o número exatamente como está escrito."""
def sem(t): return re.sub(r"\W+", " ", "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")).strip()
def cent(v):
    v = re.sub(r"[^\d.,]", "", v); x = re.fullmatch(r"([\d.,]*?)[.,](\d{2})", v); return int(re.sub(r"\D", "", x[1] or "0") + x[2]) if x else int(re.sub(r"\D", "", v) or 0) * 100
def dt(d):
    x = re.search(r"(\d{1,2})\D+(\d{1,2})\D+(\d{2,4})", d); return f"{int(x[3]) % 100 + 2000}-{int(x[2]):02}-{int(x[1]):02}" if x else d
g = json.load(open("t/gab.json")); tot = {k: 0 for k in ("linhas", "achadas", "valor", "data", "tipo", "quem")}; T = []; conf = []
for n, ls in g.items():
    try: c, lp, s_ = pede(f"t/{n}.jpg", P, E); r = json.loads(c)["lancamentos"]
    except Exception as e: print(n, "ERRO", repr(e)[:200]); tot["linhas"] += len(ls); continue
    T.append(s_); tot["linhas"] += len(ls); tot["achadas"] += len(r)
    # confiança de cada valor: menor probabilidade entre os pedaços do campo
    txt, pos = "", []
    for k in lp: pos.append((len(txt), k["logprob"], k["token"])); txt += k["token"]
    vals = [(m.start(1), m.end(1)) for m in re.finditer(r'"valor":\s*"([^"]*)"', txt)]
    for i, l in enumerate(ls):
        if i >= len(r): break
        x = r[i]; q = {"tipo": x["tipo"] == l[0], "data": dt(x["data"]) == l[1], "valor": cent(x["valor"]) == l[2], "quem": difflib.SequenceMatcher(None, sem(x["quem"]), sem(l[3])).ratio() > .8}
        for k, v in q.items(): tot[k] += v
        if i < len(vals): conf.append((round(min([2.718281828 ** p for a, p, t in pos if vals[i][0] <= a < vals[i][1]] or [0]), 3), q["valor"]))
        if not all(q.values()): print(n, i, [k for k in q if not q[k]], x, flush=True)
print("NOTAS", repo, tot, "s/foto", [round(x) for x in T], flush=True); print("CONF", sorted(conf))
def cer(a, b):
    p = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        q = [i]
        for k, y in enumerate(b, 1): q.append(min(p[k] + 1, q[-1] + 1, p[k - 1] + (x != y)))
        p = q
    return p[-1] / max(1, len(b))
for i in range(3):
    v = re.sub(r"\s+", " ", re.sub(r"[#@$]{2,}|--xxx--", "", open(f"t/pag{i}.txt").read())).strip()
    try: c, _, s_ = pede(f"t/pag{i}.jpg", "Transcreva exatamente o texto manuscrito desta página, em português do Brasil, sem corrigir nem comentar.", None, 900)
    except Exception as e: print(i, repr(e)[:200]); continue
    c = re.sub(r"\s+", " ", c).strip(); print("PAGINA", i, "erro de letras", round(cer(c, v), 3), round(s_), "s |", c[:160], flush=True)
print("MEM", [l for l in open(f"/proc/{s.pid}/status") if "VmHWM" in l]); s.kill()
