"""Servidor dentro do programa e ligação direta entre os sócios."""
import os
import socket
import threading
import time
import urllib.request

import iroh
import pytest

from app import VERSAO, livro as L
from app import nuvem as N
from app import ligacao, servidor as S

from .test_caixa import SENHA, compra, entrada, saldo, scrypt_rapido  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("POCKETBASE"), reason="defina POCKETBASE")

def esperar(f, tempo=30):
    fim = time.monotonic() + tempo
    while not f():
        assert time.monotonic() < fim, "demorou demais"
        time.sleep(0.1)

@pytest.fixture
def local(monkeypatch):
    """Sem retransmissores nem busca de endereços: só o caminho direto, nesta máquina."""
    monkeypatch.setattr(ligacao, "PRESET", iroh.preset_minimal)
    monkeypatch.setattr(ligacao, "DICAS", {})

    class Atendente(ligacao.Atendente):
        def __init__(self, *a):
            super().__init__(*a)
            portas = [e.rsplit(":", 1)[1] for e in self.ponto.bound_sockets() if not e.startswith("[")]
            ligacao.DICAS[str(self.ponto.id())] = [f"127.0.0.1:{p}" for p in portas]
    monkeypatch.setattr(ligacao, "Atendente", Atendente)

@pytest.fixture
def casa(local, tmp_path):
    s = S.Servidor(str(tmp_path / "servidor"))
    codigo, fios = s.criar(), []

    def ligar():
        s._mudar(ativo=True)
        fios.append(threading.Thread(target=S.servir, args=(s.pasta,)))
        fios[-1].start()
        esperar(lambda: S._ler(s._estado) and S._responde(s.config()["porta"]))

    def desligar():
        s._mudar(ativo=False)
        fios[-1].join(30)
        assert not fios[-1].is_alive() and not s.rodando()
    ligar()
    yield s, codigo, ligar, desligar
    if fios[-1].is_alive():
        desligar()

def test_dois_socios_pela_ligacao_direta(casa, tmp_path):
    s, codigo, ligar, desligar = casa
    a, b = L.Livro(str(tmp_path / "a.db")), L.Livro(str(tmp_path / "b.db"))
    na, nb = N.Nuvem(a, s), N.Nuvem(b)
    a.criar_socio("Ana", SENHA, True)
    na.conectar(codigo)
    na.sincronizar()
    assert na.neste_computador() and not nb.neste_computador()
    nb.conectar(na.codigo())
    assert nb._ponte and not na._ponte
    assert nb.sincronizar()["confirmar"][0]["nome"] == "Ana"
    nb.sincronizar(confirmar=True)
    b.criar_socio("Bia", SENHA, True)
    nb.sincronizar()
    na.sincronizar()
    na.sincronizar(confirmar=True)
    a.registrar("entrada", entrada())
    foto = os.urandom(3_000_000)
    b.registrar("compra", compra(nota=b.guardar_foto(foto)))
    nb.sincronizar()
    na.sincronizar()
    assert a.foto(L._sha(foto)) == foto
    assert nb.sincronizar()["novos"] == 1 and saldo(a) == saldo(b)

    # Computador que serve desligado: os dois continuam lançando e nada se perde
    desligar()
    a.registrar("compra", compra(valor=700))
    b.registrar("compra", compra(valor=900))
    for n in (na, nb):
        with pytest.raises(N.SemConexao):
            n.sincronizar()
    ligar()
    na.sincronizar()
    assert nb.sincronizar()["novos"] == 1 and na.sincronizar()["novos"] == 1
    assert saldo(a) == saldo(b) and a.verificar() == b.verificar() == []
    nb.desconectar()

def test_sem_o_codigo_nao_alcanca_o_banco(casa):
    s, codigo, _, _ = casa
    conta = N.abrir_codigo(codigo)
    p = ligacao.Ponte(conta["url"][6:], "senha errada")
    try:
        with pytest.raises(OSError):
            urllib.request.urlopen(f"http://127.0.0.1:{p.porta}/api/health", timeout=20)
    finally:
        p.fechar()
    p = ligacao.Ponte(conta["url"][6:], conta["senha"])
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{p.porta}/api/health", timeout=20) as r:
            assert r.status == 200
    finally:
        p.fechar()

def test_porta_ocupada_e_segundo_servidor(casa):
    s, _, ligar, desligar = casa
    assert S.servir(s.pasta) == 1  # já há um ligado
    desligar()
    with socket.socket() as ocupa:
        ocupa.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        ocupa.bind(("127.0.0.1", s.config()["porta"]))
        ocupa.listen()
        antes = s.config()["porta"]
        ligar()
        assert s.config()["porta"] != antes

def test_processo_separado_liga_desliga_e_mantem_o_codigo(tmp_path):
    s = S.Servidor(str(tmp_path / "servidor"), VERSAO)
    codigo = s.criar()
    try:
        assert s.ligar() and s.situacao()["ligado"]
        n = N.Nuvem(L.Livro(str(tmp_path / "a.db")), s)
        n.conectar(codigo)
        assert s.ligar()
    finally:
        s.desligar()
    assert not s.rodando() and not S._responde(s.config()["porta"])
    assert s.criar() == codigo
    s.desligar()

