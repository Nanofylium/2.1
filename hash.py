import json,urllib.request as u,hashlib,zipfile,io
def j(x): return json.loads(u.urlopen(u.Request(x,headers={"User-Agent":"x"}),timeout=60).read())
for a in j("https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/b13886")["assets"]:
    if a["name"]=="llama-b13886-bin-win-cpu-x64.zip":
        b=u.urlopen(a["browser_download_url"],timeout=100).read();print(a.get("digest"),hashlib.sha256(b).hexdigest(),len(b))
        for i in zipfile.ZipFile(io.BytesIO(b)).infolist():print(i.filename,i.file_size)
for r in ["unsloth/Qwen3.5-2B-GGUF","unsloth/Qwen3.5-4B-GGUF","unsloth/Qwen3.5-9B-GGUF","Qwen/Qwen3-VL-4B-Instruct-GGUF","Qwen/Qwen3-VL-8B-Instruct-GGUF","unsloth/Ministral-3-8B-Instruct-2512-GGUF","unsloth/gemma-4-E4B-it-GGUF"]:
    i=j(f"https://huggingface.co/api/models/{r}");print("REPO",r,i["sha"],[t for t in i["tags"] if "licen" in t])
    for x in j(f"https://huggingface.co/api/models/{r}/tree/{i['sha']}"):
        n=x["path"].lower()
        if "q4_k_m" in n or "mmproj" in n:print("ARQ",x["path"],x["size"],(x.get("lfs") or {}).get("oid"))
