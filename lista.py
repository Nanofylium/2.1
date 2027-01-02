import json,urllib.request as u
g=lambda p:json.loads(u.urlopen("https://huggingface.co/api/"+p,timeout=60).read())
vistos=set()
for a in ("Qwen","google","openbmb","HuggingFaceTB","PaddlePaddle","zai-org","tencent","lightonai","LiquidAI","mistralai","deepseek-ai","microsoft","OpenGVLab","ibm-granite","rednote-hilab","nvidia","meta-models","thinkingmachines"):
    try:
        for m in g(f"models?author={a}&sort=createdAt&direction=-1&limit=100&full=false&expand[]=safetensors&expand[]=pipeline_tag&expand[]=createdAt&expand[]=tags"):
            n=(m.get("safetensors") or {}).get("total",0)
            if m.get("pipeline_tag")=="image-text-to-text" and 0<n<6.5e9: print(m["id"],round(n/1e9,2),m["createdAt"][:10],[t[8:] for t in m["tags"] if t.startswith("license:")])
    except Exception as e: print(a,repr(e)[:200])
for q in ("OCR","VL"):
    for m in g(f"models?search={q}&library=gguf&sort=downloads&limit=40"): print("gguf",m["id"],m.get("downloads"),m.get("createdAt","")[:10])
