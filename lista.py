import json,urllib.request as u
t=lambda p:u.urlopen("https://huggingface.co/"+p,timeout=60).read()
for q in ("PaddleOCR-VL-1.8","PaddleOCR-VL-1.6","MiniCPM-OCR","LightOnOCR-3","GLM-OCR","surya-ocr-2.5","Unlimited-OCR-2","OCRia","Qwen3.5-2B","LFM3-VL-2B","InternVL3_5-2B"):
    try:
        for m in json.loads(t(f"api/models?search={q}&library=gguf&sort=downloads&limit=8")):
            if "gguf" in m["id"].lower():
                f=[(round(x["size"]/1e9,2),x["path"]) for x in json.loads(t(f"api/models/{m['id']}/tree/main")) if x["path"].endswith(".gguf")]
                print(m["id"],m.get("downloads"),[x[8:] for x in m["tags"] if x.startswith("license:")],f[:14])
    except Exception as e: print(q,repr(e)[:100])
