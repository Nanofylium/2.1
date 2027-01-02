"""A IA que viaja dentro do CaixaAJ.exe.

Os arquivos ficam entre o programa do Windows e o pacote do PyInstaller, e não dentro do pacote:
se estivessem no pacote, seriam descompactados de novo toda vez que o programa abre.
"""
import hashlib
import json
import os
import struct
import sys

MARCA = b"CAIXAAJ-IA-1\0\0\0\0"


def _fim_do_pe(f):
    """Onde termina o programa do Windows, pela tabela de seções."""
    f.seek(0)
    if f.read(2) != b"MZ":
        return None
    f.seek(0x3C)
    pe = struct.unpack("<I", f.read(4))[0]
    f.seek(pe)
    if f.read(4) != b"PE\0\0":
        return None
    secoes, opcional = struct.unpack("<2xH12xH2x", f.read(20))
    f.seek(pe + 24 + opcional)
    tabela = f.read(40 * secoes)
    return max(sum(struct.unpack_from("<II", tabela, 40 * i + 16)) for i in range(secoes))


def arquivos(exe=None):
    """{nome: (posição, tamanho)} do que há dentro do .exe. Vazio quando a IA não veio junto."""
    exe = exe or (sys.executable if getattr(sys, "frozen", False) else None)
    try:
        with open(exe, "rb") as f:
            p = _fim_do_pe(f)
            if p is None:
                return {}
            f.seek(p)
            if f.read(len(MARCA)) != MARCA:
                return {}
            n = struct.unpack("<I", f.read(4))[0]
            lista, p = json.loads(f.read(n)), p + len(MARCA) + 4 + n
    except (OSError, TypeError, ValueError, struct.error):
        return {}
    r = {}
    for nome, tamanho in lista:
        r[nome] = (p, tamanho)
        p += tamanho
    return r


def juntar(exe, modelo, pasta, saida):
    """Gera o .exe completo. modelo: lista de {nome, tamanho, sha256}."""
    with open(exe, "rb") as e, open(saida, "wb") as s:
        fim = _fim_do_pe(e)
        e.seek(fim)
        assert e.read(len(MARCA)) != MARCA, "a IA já está neste .exe"
        e.seek(0)
        s.write(e.read(fim))
        lista = json.dumps([[a["nome"], a["tamanho"]] for a in modelo]).encode()
        s.write(MARCA + struct.pack("<I", len(lista)) + lista)
        for a in modelo:
            h = hashlib.sha256()
            with open(os.path.join(pasta, a["nome"]), "rb") as f:
                while b := f.read(1 << 22):
                    h.update(b)
                    s.write(b)
            assert h.hexdigest() == a["sha256"], a["nome"]
        while b := e.read(1 << 22):
            s.write(b)
    assert os.path.getsize(saida) < 4 * 2**30 - 1, "o Windows e os pendrives FAT32 não aceitam 4 GB ou mais"


if __name__ == "__main__":  # python -m app.embutida dist/CaixaAJ.exe pasta-da-ia saida.exe
    from .manuscrito import MODELO
    juntar(sys.argv[1], MODELO["arquivos"], sys.argv[2], sys.argv[3])
    print(arquivos(sys.argv[3]), os.path.getsize(sys.argv[3]))
