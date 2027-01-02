import json,urllib.request as u
t=lambda p:u.urlopen("https://huggingface.co/"+p,timeout=60).read()
for r in ("prism-ml/Ternary-Bonsai-2-9B-gguf","prism-ml/Ternary-Bonsai-2-2B-gguf","ggml-org/Qwen3.5-4B-GGUF"):
    print("##",r)
    for x in json.loads(t(f"api/models/{r}/tree/main")):print(x["size"],x["path"],x.get("lfs",{}).get("oid"))
print(t("prism-ml/Ternary-Bonsai-2-9B-gguf/raw/main/README.md").decode()[:7000])
for m in json.loads(t("api/models?author=prism-ml&limit=60&sort=createdAt")):print(m["id"],m.get("createdAt","")[:10])
