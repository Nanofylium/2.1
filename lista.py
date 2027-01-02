import json,urllib.request as u
g=lambda p:json.loads(u.urlopen("https://huggingface.co/api/"+p,timeout=60).read())
for r in ("unsloth/Qwen3.5-4B-GGUF","bartowski/Qwen_Qwen3.5-4B-GGUF","mradermacher/Qwen3.5-4B-i1-GGUF","lmstudio-community/Qwen3.5-4B-GGUF","ggml-org/Qwen3.5-4B-GGUF"):
    try:
        print("##",r)
        for x in g(f"models/{r}/tree/main"):
            if x["path"].endswith(".gguf") or "imatrix" in x["path"]:print(round(x["size"]/1e9,3),x["path"])
    except Exception as e:print(r,e)
for q in ("sort=trendingScore&limit=40&pipeline_tag=image-text-to-text&library=gguf","sort=downloads&limit=40&pipeline_tag=image-text-to-text&library=gguf","sort=createdAt&limit=5&search=Qwen3.5-4B"):
    print("##",q)
    for m in g("models?"+q):print(m["id"],m.get("downloads"),m.get("createdAt","")[:10],[t for t in m["tags"] if "license" in t])
