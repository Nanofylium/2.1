import json,urllib.request as u
print([ (x["size"],x["path"]) for x in json.loads(u.urlopen("https://huggingface.co/api/models/prism-ml/Ternary-Bonsai-2-4B-gguf/tree/main").read())])
