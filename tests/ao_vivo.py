"""Confere o formato com os serviços públicos de verdade. Roda no GitHub, fora dos testes comuns.

Envia só um número sorteado e confere uma prova pública de exemplo do OpenTimestamps.
"""
import hashlib
import os
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import blockchain as B  # noqa: E402

p = B.registrar(os.urandom(32))
print("enviado,", sum(t == B.PENDENTE for _, t, _ in B.abrir(p)[1].folhas()), "calendários responderam")
exemplo = "https://raw.githubusercontent.com/opentimestamps/opentimestamps-client/master/examples/hello-world.txt"
texto, prova = (urllib.request.urlopen(exemplo + f, timeout=30).read() for f in ("", ".ots"))
assert B.abrir(prova)[0] == hashlib.sha256(texto).digest()
r = B.conferir(prova, zeros=64)  # bloco de 2015, com menos trabalho que os atuais
print("exemplo conferido:", r)
assert r[0] == 358391
