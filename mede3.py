import io, json, os, re, subprocess, sys, time, urllib.request, base64
from PIL import Image
repo, m, p, esc, pastas = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4]), sys.argv[5].split(",")
from app import manuscrito as M
subprocess.run("curl -sSL -o l.tgz https://github.com/ggml-org/llama.cpp/releases/download/b13886/llama-b13886-bin-ubuntu-x64.tar.gz; mkdir l; tar xf l.tgz -C l; mkdir -p d/ia", shell=True, check=True)
b = subprocess.run("find l -name llama-server", shell=True, capture_output=True, text=True).stdout.split()[0]; M._motor = lambda p: b
i = json.loads(urllib.request.urlopen(f"https://huggingface.co/api/models/{repo}").read()); print("REPO", i["sha"], [t for t in i["tags"] if "licen" in t], i.get("cardData", {}).get("license"))
t = json.loads(urllib.request.urlopen(f"https://huggingface.co/api/models/{repo}/tree/main").read())
arqs = [next(x["path"] for x in t if re.search(q, x["path"], re.I)) for q in (m, p)]
for x in t:
    if x["path"] in arqs: print("ARQ", x["path"], x["size"], x["lfs"]["oid"])
for a in arqs: subprocess.run(["curl", "-sSL", "--retry", "3", "-o", "d/ia/" + a, f"https://huggingface.co/{repo}/resolve/main/{a}"], check=True)
M.MODELO = {"nome": "", "arquivos": [{"nome": a, "tamanho": os.path.getsize("d/ia/" + a)} for a in arqs]}
ia = M.IA("d"); porta, chave = ia._ligar()
S = {"type": "string"}
E = {"type": "object", "required": ["numeros"], "properties": {"numeros": {"type": "array", "items": {"type": "object", "required": ["dia", "valor"], "properties": {"dia": S, "valor": S}}}}}
P = "A foto mostra um caderno de caixa escrito à mão. Para cada anotação que tem um valor em dinheiro, copie só os números, olhando algarismo por algarismo: dia (como 05/11, igual ao papel) e valor (igual ao papel). Não pule nenhuma."
tot = [0, 0, 0, 0]
for d in pastas:
    g = json.load(open(d + "/gab.json"))
    for n in g:
        s = io.BytesIO(); im = Image.open(f"{d}/{n}.jpg"); im.thumbnail((int(im.width * esc), 9999)); im.save(s, "JPEG", quality=90); t0 = time.time()
        c = {"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(s.getvalue()).decode()}}, {"type": "text", "text": P}]}], "temperature": 0, "max_tokens": 1500, "chat_template_kwargs": {"enable_thinking": False}, "response_format": {"type": "json_schema", "json_schema": {"name": "r", "schema": E, "strict": True}}}
        try:
            r = json.loads(json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{porta}/v1/chat/completions", json.dumps(c).encode(), {"Content-Type": "application/json", "Authorization": "Bearer " + chave}), timeout=900))["choices"][0]["message"]["content"])["numeros"]
        except Exception as e: print(n, "ERRO", e); continue
        v = [(x["dia"], M.centavos(x["valor"])) for x in r]; falta = [x[1] for x in v]; ok = 0; sem = []
        for l in g[n]:
            if l[2] in falta: falta.remove(l[2]); ok += 1
            else: sem.append(l[2])
        dias = sum(any(re.match(rf"0?{int(l[1][8:])}(?!\d)", re.sub(r"^\D+", "", x[0])) and x[1] == l[2] for x in v) for l in g[n])
        tot[0] += len(g[n]); tot[1] += ok; tot[2] += dias; tot[3] += len(r)
        print("SEG", n, round(time.time() - t0), "s", ok, dias, "de", len(g[n]), "| não achou", sem, "| a mais", falta, "|", v, flush=True)
print("NOTAS", repo, esc, "linhas, valor, dia+valor, lidas", tot); ia._desligar()
