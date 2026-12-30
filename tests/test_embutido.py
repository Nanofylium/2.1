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
from app import copia, ligacao, servidor as S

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

    class Ligacao(ligacao.Ligacao):
        def __init__(self, *a):
            super().__init__(*a)
            ligacao.DICAS[str(self.ponto.id())] = ["127.0.0.1:" + e.rsplit(":", 1)[1] for e in self.ponto.bound_sockets() if not e.startswith("[")]
    monkeypatch.setattr(ligacao, "Ligacao", Ligacao)
    monkeypatch.setattr(ligacao, "ESPERA", 2)
    monkeypatch.setattr(copia, "INTERVALO", 0.3)


class Computador:
    """O computador de um sócio: livro-caixa, banco de dados e processo do servidor (aqui, em um fio)."""
    def __init__(self, pasta, codigo=None):
        self.srv = S.Servidor(str(pasta / "servidor"))
        self.livro = L.Livro(str(pasta / "caixa.db"))
        self.codigo, self.fio = self.srv.criar(codigo), None
        self.ligar()
        if codigo:
            assert self.srv.esperar_par(30)
        self.nuvem = N.Nuvem(self.livro, self.srv)
        self.nuvem.conectar(self.codigo)

    def ligar(self):
        self.srv._mudar(ativo=True)
        self.fio = threading.Thread(target=S.servir, args=(self.srv.pasta,))
        self.fio.start()
        esperar(lambda: S._ler(self.srv._estado) and S._responde(self.srv.config()["porta"]))

    def desligar(self):
        if self.fio.is_alive():
            self.srv._mudar(ativo=False)
            self.fio.join(30)
        assert not self.fio.is_alive() and not self.srv.rodando()

    def lancar(self, tipo, dados):
        self.livro.registrar(tipo, dados)
        self.nuvem.sincronizar()


@pytest.fixture
def computador(local, tmp_path):
    todos = []

    def novo(codigo=None):
        pasta = tmp_path / str(len(todos))
        pasta.mkdir()
        todos.append(Computador(pasta, codigo))
        return todos[-1]
    yield novo
    for c in todos:
        c.desligar()


@pytest.fixture
def dupla(computador):
    a = computador()
    a.livro.criar_socio("Ana", SENHA, True)
    a.nuvem.sincronizar()
    b = computador(a.codigo)
    assert b.nuvem.sincronizar()["confirmar"][0]["nome"] == "Ana"
    b.nuvem.sincronizar(confirmar=True)
    b.livro.criar_socio("Bia", SENHA, True)
    b.nuvem.sincronizar()
    esperar(lambda: "confirmar" in a.nuvem.sincronizar())
    a.nuvem.sincronizar(confirmar=True)
    return a, b


def receber(c, n):
    total = 0

    def chegou():
        nonlocal total
        total += c.nuvem.sincronizar()["novos"]
        return total >= n
    esperar(chegou)
    assert total == n


def test_cada_um_com_o_seu_banco(dupla):
    a, b = dupla
    a.lancar("entrada", entrada())
    foto = os.urandom(3_000_000)
    b.lancar("compra", compra(nota=b.livro.guardar_foto(foto)))
    receber(a, 1)
    receber(b, 1)
    assert a.livro.foto(L._sha(foto)) == foto and saldo(a.livro) == saldo(b.livro)
    # o primeiro computador aprendeu sozinho o endereço do segundo
    assert a.srv.config()["pares"] == [b.srv.url()[6:]] and b.srv.config()["pares"] == [a.srv.url()[6:]]


@pytest.mark.parametrize("sai", [0, 1])
def test_qualquer_um_pode_desligar(dupla, sai):
    fora, fica = dupla[sai], dupla[1 - sai]
    fora.desligar()
    fica.lancar("compra", compra(valor=700))  # quem ficou lança sem erro
    fora.livro.registrar("compra", compra(valor=900))
    with pytest.raises(N.SemConexao):
        fora.nuvem.sincronizar()
    esperar(lambda: not fica.srv.situacao()["par"])
    fora.ligar()
    fora.nuvem.sincronizar()
    receber(fica, 1)
    receber(fora, 1)
    assert saldo(fora.livro) == saldo(fica.livro) and fora.livro.verificar() == fica.livro.verificar() == []


def test_troca_com_os_programas_fechados(dupla):
    """Só os processos de fundo: o que A gravou chega ao banco de B sem a janela de B."""
    a, b = dupla
    a.lancar("compra", compra(valor=1234))
    esperar(lambda: b.srv.situacao()["par"])
    time.sleep(2)
    a.desligar()  # agora A sai, e B ainda recebe do próprio banco
    receber(b, 1)


def test_computador_perdido_volta_do_outro(dupla, computador):
    a, b = dupla
    a.lancar("entrada", entrada())
    receber(b, 1)
    a.desligar()
    novo = computador(b.codigo)
    novo.nuvem.sincronizar(confirmar=True)
    assert saldo(novo.livro) == saldo(b.livro) and len(novo.livro.socios()) == 2


def test_sem_o_codigo_nao_alcanca_o_banco(computador):
    a = computador()
    conta = N.abrir_codigo(a.codigo)
    for senha, passa in (("senha errada", False), (conta["senha"], True)):
        r = ligacao.Ligacao(ligacao.novo_segredo()[0], senha, 1)
        try:
            url = f"http://127.0.0.1:{r.ponte(conta['url'][6:])}/api/health"
            if passa:
                with urllib.request.urlopen(url, timeout=20) as x:
                    assert x.status == 200
            else:
                with pytest.raises(OSError):
                    urllib.request.urlopen(url, timeout=20)
                assert a.srv.config()["pares"] == []
        finally:
            r.fechar()


def test_codigo_do_proprio_computador(computador):
    a = computador()
    with pytest.raises(L.Erro, match="deste computador"):
        a.srv.criar(a.codigo)


def test_porta_ocupada_e_segundo_servidor(computador):
    a = computador()
    assert S.servir(a.srv.pasta) == 1  # já há um ligado
    a.desligar()
    with socket.socket() as ocupa:
        antes = a.srv.config()["porta"]
        ocupa.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        ocupa.bind(("127.0.0.1", antes))
        ocupa.listen()
        a.ligar()
        assert a.srv.config()["porta"] != antes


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



# ---- diagnóstico
import faulthandler, sys, traceback  # noqa
_t0 = time.monotonic()
_g, _l, _h = copia.Banco.gravar, copia.Banco.ler, copia.Banco._http


def _http(self, m, c, corpo=None):
    t = time.monotonic()
    try:
        r = _h(self, m, c, corpo)
        x = "ok"
        return r
    except BaseException as e:
        x = repr(e)[:150]
        raise
    finally:
        d = time.monotonic() - t
        if d > 1 or x != "ok" or m == "POST":
            print(f"[{t - _t0:.1f}] {threading.current_thread().name} {self.base[17:22]} {m} {c[:40]} {x} {d:.2f}s", flush=True)


copia.Banco._http = _http
_e = esperar


def esperar(f, tempo=30):  # noqa
    try:
        _e(f, tempo)
    except AssertionError:
        print("PAROU", time.monotonic() - _t0, flush=True)
        faulthandler.dump_traceback(file=sys.__stderr__, all_threads=True)
        raise
