"""Junta as licenças de tudo que vai dentro do .exe. Roda antes da geração."""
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


if __name__ == "__main__":
    partes = [Path("TERCEIROS.md").read_text(encoding="utf-8"), Path("app/web/fontes/LICENSE-OFL.txt").read_text(encoding="utf-8")]
    for d in dependencias():
        m = d.metadata
        texto = [f"{'=' * 70}\n{m['Name']} {d.version}\nLicença: {m.get('License-Expression') or (m.get('License') or 'ver abaixo').splitlines()[0]}"]
        for f in d.files or []:
            if ".dist-info" in str(f) and any(p in f.name.upper() for p in ("LICEN", "NOTICE", "COPYING")):
                texto.append(Path(d.locate_file(f)).read_text(encoding="utf-8", errors="replace"))
        partes.append("\n\n".join(texto))
    partes.append(Path("app/web/painel-licencas.txt").read_text(encoding="utf-8"))
    Path("app/web/licencas.txt").write_text("\n\n".join(partes), encoding="utf-8")
    print(len(partes) - 3, "pacotes")
