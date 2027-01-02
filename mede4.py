import base64, io, json, os, re, shutil, subprocess, sys, time, urllib.request as u
from PIL import Image
from app import manuscrito as M
par = sys.argv[1]; prompt = sys.argv[2]; arqs = [a.split(":") for a in sys.argv[3:5]]
subprocess.run("curl -sSL -o l.tgz https://github.com/ggml-org/llama.cpp/releases/download/b13886/llama-b13886-bin-ubuntu-x64.tar.gz; mkdir l; tar xf l.tgz -C l", shell=True, check=True)
b = subprocess.run("find l -name llama-server", shell=True, capture_output=True, text=True).stdout.split()[0]
for r, a in arqs: subprocess.run(["curl", "-sSL", "--retry", "3", "-o", a, f"https://huggingface.co/{r}/resolve/main/{a}"], check=True)
p = subprocess.Popen([b, "-m", arqs[0][1], "--mmproj", arqs[1][1], "-c", "8192", "-np", "1", "--jinja", "--no-webui", "--port", "9999"], stdout=open("log", "w"), stderr=subprocess.STDOUT)
for _ in range(200):
    try: u.urlopen("http://127.0.0.1:9999/health"); break
    except OSError: time.sleep(1)
tv = tn = td = tl = 0
for s in ("ab", "c"):
    g = json.load(open(f"{s}/gab.json"))
    if s == "c":
        shutil.copy("tests/manuscritos/caderno.jpg", "c/mixcad.jpg")
        g["mixcad"] = [["compra", "2026-09-07", 64000, "Casa Verde"], ["compra", "2026-09-07", 137500, "Gesseiro Ivo"], ["compra", "2026-09-09", 8350, "Ferragem Lima"], ["entrada", "2026-09-09", 290000, "Mercado Bom"], ["compra", "2026-09-09", 31000, "Loca Mais"]]
    for n in g:
        im = Image.open(f"{s}/{n}.jpg"); im.thumbnail((1600, 1600)); x = io.BytesIO(); im.save(x, "JPEG", quality=90); t = time.time()
        c = [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(x.getvalue()).decode()}}] + ([{"type": "text", "text": prompt}] if prompt else [])
        q = {"messages": [{"role": "user", "content": c}], "temperature": 0, "max_tokens": 900, "chat_template_kwargs": {"enable_thinking": False}}
        try: r = json.load(u.urlopen(u.Request("http://127.0.0.1:9999/v1/chat/completions", json.dumps(q).encode(), {"Content-Type": "application/json"}), timeout=900))["choices"][0]["message"]["content"]
        except Exception as e: r = repr(e)
        nums = [M.centavos(y) for y in re.findall(r"\d[\d.,]*", r)]; pl = M._plano(r)
        ok = [l for l in g[n] if l[2] in nums]; tl += len(g[n]); tv += len(ok); tn += sum(M._plano(l[3]) in pl for l in g[n]); td += sum(bool(re.search(rf"(?<!\d)0?{int(l[1][8:])}\s*[/.-]", r)) for l in g[n])
        print("SEG", n, round(time.time() - t), "s valores", len(ok), "de", len(g[n]), "faltam", [l[2] / 100 for l in g[n] if l not in ok], "|", repr(r[:900]), flush=True)
p.kill(); print("NOTAS", par, "linhas", tl, "valor", tv, "nome", tn, "dia", td)
