"""Junta as licenças de tudo que vai dentro do .exe. Roda antes da geração."""
import json
import re
import subprocess
from importlib.metadata import distribution, requires
from pathlib import Path

from packaging.requirements import Requirement

FORA = {"pip", "setuptools", "wheel"}


def dependencias():
    fila = [Requirement(l) for l in Path("requirements.txt").read_text().splitlines() if l.strip()]
    vistos = {}
    while fila:
        r = fila.pop()
        nome = r.name.lower().replace("_", "-")
        if nome in vistos or nome in FORA or (r.marker and not r.marker.evaluate({"extra": ""})):
            continue
        vistos[nome] = distribution(r.name)
        fila += [Requirement(x) for x in requires(r.name) or []]
    return [vistos[k] for k in sorted(vistos)]


def do_go(programa):
    """Licenças de tudo que o Go juntou no PocketBase."""
    ver = lambda *a: subprocess.run(["go", *a], check=True, capture_output=True, text=True, encoding="utf-8").stdout
    cache, raiz = (Path(x) for x in ver("env", "GOMODCACHE", "GOROOT").splitlines())
    partes = ["PocketBase: Go\n\n" + (raiz / "LICENSE").read_text(encoding="utf-8")]
    modulos = []
    for l in ver("version", "-m", programa).splitlines():
        c = l.strip().split("\t")
        if c[0] in ("mod", "dep"):
            modulos.append(c[1:3])
        elif c[0] == "=>":
            modulos[-1] = c[1:3]
    for nome, versao in modulos:
        pasta = cache / (re.sub("[A-Z]", lambda m: "!" + m[0].lower(), nome) + "@" + versao)
        textos = [f.read_text(encoding="utf-8", errors="replace") for f in sorted(pasta.iterdir()) if f.is_file() and re.match("(licen|notice|copying)", f.name, re.I)]
        if not textos:
            raise SystemExit(f"Sem licença: {nome} {versao}")
        if any(re.search(r"GNU (AFFERO |LESSER )?GENERAL PUBLIC LICENSE", t) for t in textos):
            raise SystemExit(f"Licença fora do combinado: {nome} {versao}")
        partes.append(f"{'=' * 70}\nPocketBase: {nome} {versao}\n\n" + "\n\n".join(textos))
    return partes


def do_iroh():
    """O iroh traz pronta a lista do que foi compilado nele."""
    d = distribution("iroh")
    lista = json.loads(next(Path(d.locate_file(f)) for f in d.files if str(f).endswith(".cyclonedx.json")).read_text(encoding="utf-8"))
    linhas = []
    for c in lista["components"]:
        tipo = " ".join(x.get("expression") or x["license"].get("id") or x["license"]["name"] for x in c.get("licenses", []))
        if not tipo or ("GPL" in tipo and "MIT" not in tipo):
            raise SystemExit(f"Licença fora do combinado: {c['name']} {tipo}")
        linhas.append(f"{c['name']} {c['version']}: {tipo}. Código em https://crates.io/crates/{c['name']}/{c['version']}")
    return "Partes do iroh, sem alterações\n\n" + "\n".join(sorted(linhas))


def do_llama():
    """Licença do llama.cpp e das bibliotecas que ele traz."""
    f = Path("llama-fonte")
    textos = [f / "LICENSE", *sorted((f / "licenses").glob("*")), *sorted(x for x in (f / "vendor").rglob("*") if re.match("(licen|copying)", x.name, re.I)), *sorted(Path("motor").glob("LICENSE*"))]
    # as bibliotecas de um arquivo só trazem a licença no começo ou no fim dele
    soltas = [x for x in sorted((f / "vendor").rglob("*.h*")) if re.search("licen[sc]e|public domain", x.read_text(encoding="utf-8", errors="replace"), re.I)]
    partes = []
    for x in textos:
        if x.is_file():
            partes.append(f"{'=' * 70}\nllama.cpp: {x.as_posix()}\n\n" + x.read_text(encoding="utf-8", errors="replace"))
    for x in soltas:
        t = x.read_text(encoding="utf-8", errors="replace")
        linhas = t.splitlines()
        partes.append(f"{'=' * 70}\nllama.cpp: {x.as_posix()}\n\n" + "\n".join(linhas[:30] + ["..."] + linhas[-45:] if len(linhas) > 80 else linhas))
    if any(re.search(r"GNU (AFFERO |LESSER )?GENERAL PUBLIC LICENSE", p) for p in partes):
        raise SystemExit("Licença fora do combinado: llama.cpp")
    print("llama.cpp:", [x.as_posix() for x in textos + soltas])
    return partes


if __name__ == "__main__":
    partes = [Path("TERCEIROS.md").read_text(encoding="utf-8"), Path("app/web/fontes/LICENSE-OFL.txt").read_text(encoding="utf-8")]
    for d in dependencias():
        m = d.metadata
        texto = [f"{'=' * 70}\n{m['Name']} {d.version}\nLicença: {m.get('License-Expression') or (m.get('License') or 'ver abaixo').splitlines()[0]}"]
        for f in d.files or []:
            if ".dist-info" in str(f) and any(p in f.name.upper() for p in ("LICEN", "NOTICE", "COPYING")):
                texto.append(Path(d.locate_file(f)).read_text(encoding="utf-8", errors="replace"))
        partes.append("\n\n".join(texto))
    partes += do_go("servidor/pocketbase.exe") + [do_iroh()] + do_llama()
    partes.append(Path("app/web/painel-licencas.txt").read_text(encoding="utf-8"))
    Path("app/web/licencas.txt").write_text("\n\n".join(partes), encoding="utf-8")
    print(len(partes) - 3, "pacotes")
