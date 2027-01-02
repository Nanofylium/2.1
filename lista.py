import json,urllib.request as u
t=lambda p:u.urlopen("https://huggingface.co/"+p,timeout=60).read()
for r,k in (("prithivMLmods/LightOnOCR-3-0.8B-GGUF",("Q8_0.gguf","mmproj-bf16","mmproj-q8")),("prism-ml/Ternary-Bonsai-2-2B-gguf",("Q2_0",)),("prism-ml/Ternary-Bonsai-2-4B-gguf",("Q2_0",)),("unsloth/Qwen3.5-2B-GGUF",("Q4_K_M",))):
    i=json.loads(t("api/models/"+r)); print("##",r,i["sha"],i.get("cardData",{}).get("license"),i.get("cardData",{}).get("base_model"))
    for x in json.loads(t(f"api/models/{r}/tree/main")):
        if any(q in x["path"] for q in k): print(x["path"],x["size"],x["lfs"]["oid"])
print(t("lightonai/LightOnOCR-3-0.8B/raw/main/README.md").decode()[:3500])
