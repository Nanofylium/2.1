"""Testes com um PocketBase de verdade. Rodam quando POCKETBASE aponta para o programa."""
import json
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request

import pytest

from app import livro as L
from app import nuvem as N

from .test_caixa import SENHA, compra, entrada, saldo, scrypt_rapido, sem_travas  # noqa: F401

PB = os.environ.get("POCKETBASE")
pytestmark = pytest.mark.skipif(not PB, reason="defina POCKETBASE")
CONTA = ("caixa@aj.local", "senha-do-servidor-de-teste")
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def pedir(url, metodo="GET", corpo=None, token=None):
    r = urllib.request.Request(url, method=metodo, data=corpo and json.dumps(corpo).encode(),
                               headers={"Content-Type": "application/json", **({"Authorization": token} if token else {})})
    try:
        with urllib.request.urlopen(r, timeout=10) as x:
            t = x.read()
            return x.status, json.loads(t) if t else None
    except urllib.error.HTTPError as e:
        return e.code, None


@pytest.fixture
def servidor(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        porta = s.getsockname()[1]
    dados = tmp_path / "pb"

    def ligar():
        p = subprocess.Popen([os.path.abspath(PB), "serve", f"--http=127.0.0.1:{porta}", f"--dir={dados}", f"--migrationsDir={RAIZ}/servidor/pb_migrations"],
                             env={**os.environ, "CAIXA_EMAIL": CONTA[0], "CAIXA_SENHA": CONTA[1]}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                if pedir(f"http://127.0.0.1:{porta}/api/health")[0] == 200:
                    return p
            except OSError:
                time.sleep(0.1)
        p.kill()
        raise AssertionError("o servidor não abriu")
    p = ligar()
    ctx = {"url": f"http://127.0.0.1:{porta}", "ligar": ligar, "p": p, "dados": dados}
    yield ctx
    ctx["p"].kill()
    ctx["p"].wait()


@pytest.fixture
def dupla(servidor, tmp_path):
    a, b = L.Livro(str(tmp_path / "a.db")), L.Livro(str(tmp_path / "b.db"))
    na, nb = N.Nuvem(a), N.Nuvem(b)
    a.criar_socio("Ana", SENHA, True)
    na.conectar(N.novo_codigo(servidor["url"], *CONTA))
    na.sincronizar()
    nb.conectar(na.codigo())
    assert nb.sincronizar()["confirmar"][0]["nome"] == "Ana"
    nb.sincronizar(confirmar=True)
    b.criar_socio("Bia", SENHA, True)
    nb.sincronizar()
    assert na.sincronizar()["confirmar"][0]["nome"] == "Bia"
    na.sincronizar(confirmar=True)
    return a, na, b, nb


def test_compra_chega_ao_outro_socio(dupla):
    a, na, b, nb = dupla
    a.registrar("entrada", entrada())
    foto = b"foto" * 1000
    h = a.registrar("compra", compra(nota=a.guardar_foto(foto)))
    na.sincronizar()
    r = nb.sincronizar()
    assert [x["tipo"] for x in r["recebidos"]] == ["entrada", "compra"] and r["recebidos"][0]["socio"] == "Ana"
    assert b.foto(L._sha(foto)) == foto
    b.registrar("correcao", {"ref": h, "valor": 4000, "motivo": "desconto"})
    nb.sincronizar()
    assert na.sincronizar()["novos"] == 1 and na.sincronizar()["novos"] == 0
    assert saldo(a) == saldo(b) == 96000 and a.verificar() == b.verificar() == []


def test_sem_conexao_guarda_e_envia_depois(dupla, servidor):
    a, na, b, nb = dupla
    servidor["p"].kill()
    servidor["p"].wait()
    a.registrar("compra", compra())
    with pytest.raises(N.SemConexao):
        na.sincronizar()
    servidor["p"] = servidor["ligar"]()
    na.sincronizar()
    assert nb.sincronizar()["novos"] == 1


def test_servidor_nao_deixa_alterar_ler_nem_cadastrar(dupla, servidor):
    a, na, _, _ = dupla
    a.registrar("compra", compra(quem="Fornecedor Secreto"))
    na.sincronizar()
    api = servidor["url"] + "/api/collections"
    assert pedir(f"{api}/registros/records")[1]["items"] == []
    assert pedir(f"{api}/users/records", "POST", {"email": "x@x.com", "password": "12345678ab", "passwordConfirm": "12345678ab"})[0] in (400, 403)
    assert pedir(f"{api}/registros/records", "POST", {"hash": "a" * 64, "dados": "x"})[0] in (400, 403)
    item = pedir(f"{api}/registros/records", token=na.token)[1]["items"][0]
    for metodo in ("PATCH", "DELETE"):
        assert pedir(f"{api}/registros/records/{item['id']}", metodo, {"dados": "x"}, na.token)[0] == 403
    bruto = b"".join(f.read_bytes() for f in servidor["dados"].glob("data.db*"))
    assert item["hash"].encode() in bruto and b"Fornecedor Secreto" not in bruto


def test_historico_refeito_e_flagrado_pelo_servidor(dupla):
    a, na, b, nb = dupla
    antes = a.db.execute("SELECT max(n) FROM registros").fetchone()[0]
    a.registrar("compra", compra(valor=90000))
    na.sincronizar()
    nb.sincronizar()
    sem_travas(a)
    a.db.execute("DELETE FROM registros WHERE corrente=? AND n>?", (a._config("corrente:" + a.eu), antes))
    a.registrar("compra", compra(valor=100))
    with pytest.raises(L.Erro, match="duas versões"):
        na.sincronizar()
    assert nb.sincronizar()["novos"] == 0 and a.incidentes()


def test_dado_plantado_no_servidor_e_recusado(dupla, servidor):
    _, na, b, nb = dupla
    n = len(b._linhas())
    assert pedir(servidor["url"] + "/api/collections/registros/records", "POST", {"hash": "b" * 64, "dados": "AAAA"}, na.token)[0] == 200
    with pytest.raises(L.Erro):
        nb.sincronizar()
    assert len(b._linhas()) == n


def test_muitas_paginas(dupla, monkeypatch):
    a, na, b, nb = dupla
    monkeypatch.setattr(N, "PAGINA", 7)
    for i in range(1, 31):
        a.registrar("compra", compra(valor=i))
    na.sincronizar()
    assert nb.sincronizar()["novos"] == 30


@pytest.mark.parametrize("url", ["http://exemplo.com", "https://a@b.com", "ftp://x", "https://x.com/caminho", ""])
def test_endereco_recusado(url):
    with pytest.raises(L.Erro):
        N.novo_codigo(url, *CONTA)


def test_senha_errada(servidor, tmp_path):
    n = N.Nuvem(L.Livro(str(tmp_path / "x.db")))
    with pytest.raises(L.Erro, match="recusou"):
        n.conectar(N.novo_codigo(servidor["url"], CONTA[0], "errada"))
    assert n.codigo() == ""
