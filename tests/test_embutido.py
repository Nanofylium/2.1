"""Servidor dentro do programa e ligação direta entre os sócios."""
import asyncio
import base64
import os
import socket
import sqlite3
import threading
import time
import urllib.request

import iroh
import nostr_sdk
import pytest

from app import VERSAO, livro as L
from app import nuvem as N
from app import copia, correio, ligacao, servidor as S

from app.main import Api

from .test_caixa import SENHA, compra, entrada, saldo, scrypt_rapido  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("POCKETBASE"), reason="defina POCKETBASE")

def esperar(f, tempo=30):
    fim = time.monotonic() + tempo
    while not f():
        assert time.monotonic() < fim, "demorou demais"
        time.sleep(0.1)

@pytest.fixture
def relays():
    """Dois servidores Nostr de verdade, nesta máquina."""
    laco = asyncio.new_event_loop()
    threading.Thread(target=laco.run_forever, daemon=True).start()

    async def abrir():
        todos = [nostr_sdk.LocalRelay() for _ in range(2)]
        for r in todos:
            await r.run()
        return todos, [str(await r.url()) for r in todos]
    todos, urls = asyncio.run_coroutine_threadsafe(abrir(), laco).result(20)
    yield todos, urls
    for r in todos:
        r.shutdown()
    laco.call_soon_threadsafe(laco.stop)


@pytest.fixture
def local(monkeypatch, relays):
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
    monkeypatch.setattr(correio, "INTERVALO", 0.4)
    monkeypatch.setattr(correio, "SERVIDORES", relays[1])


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


def receber(c, outro):
    """Espera c ter tudo que o outro tem. A contagem de novos não serve: parte pode chegar junto com um envio."""
    tudo = {r[0] for r in outro.livro.db.execute("SELECT hash FROM registros")}

    def chegou():
        c.nuvem.sincronizar()
        return tudo <= {r[0] for r in c.livro.db.execute("SELECT hash FROM registros")}
    esperar(chegou)


def test_cada_um_com_o_seu_banco(dupla):
    a, b = dupla
    a.lancar("entrada", entrada())
    foto = os.urandom(3_000_000)
    b.lancar("compra", compra(nota=b.livro.guardar_foto(foto)))
    receber(a, b)
    receber(b, a)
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
    receber(fica, fora)
    receber(fora, fica)
    assert saldo(fora.livro) == saldo(fica.livro) and fora.livro.verificar() == fica.livro.verificar() == []


def test_troca_com_os_programas_fechados(dupla):
    """Só os processos de fundo: o que A gravou chega ao banco de B sem a janela de B."""
    a, b = dupla
    a.lancar("compra", compra(valor=1234))
    esperar(lambda: b.srv.situacao()["par"])
    time.sleep(2)
    a.desligar()  # agora A sai, e B ainda recebe do próprio banco
    receber(b, a)


def test_computador_perdido_volta_do_outro(dupla, computador):
    a, b = dupla
    a.lancar("entrada", entrada())
    receber(b, a)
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


def guardado(c, n=None):
    """Espera tudo de c estar nos servidores da rede."""
    def tudo():
        x = c.srv.situacao()["correio"] or {}
        return x.get("ligado") and x["total"] >= (n or len(c.livro._linhas())) and x["guardados"] == x["total"]
    esperar(tudo)


@pytest.fixture
def sem_direto(monkeypatch):
    """A ligação direta nunca funciona: sobra a rede."""
    monkeypatch.setattr(ligacao.Ligacao, "_canal", lambda *a: (_ for _ in ()).throw(OSError("sem caminho")))


def test_nunca_ligados_juntos(computador, sem_direto):
    a = computador()
    a.livro.criar_socio("Ana", SENHA, True)
    a.lancar("entrada", entrada())
    guardado(a)
    a.desligar()
    b = computador(a.codigo)
    assert b.nuvem.sincronizar()["confirmar"][0]["nome"] == "Ana"
    b.nuvem.sincronizar(confirmar=True)
    b.livro.criar_socio("Bia", SENHA, True)
    foto = os.urandom(200_000)
    b.lancar("compra", compra(nota=b.livro.guardar_foto(foto)))
    guardado(b)
    b.desligar()
    a.ligar()
    esperar(lambda: "confirmar" in a.nuvem.sincronizar())
    a.nuvem.sincronizar(confirmar=True)
    receber(a, b)
    assert a.livro.foto(L._sha(foto)) == foto and saldo(a.livro) == saldo(b.livro) and a.livro.verificar() == []
    assert b.srv.url()[6:] in a.srv.config()["pares"]


def test_tela_sabe_da_copia_na_rede(computador):
    a = computador()
    a.livro.criar_socio("Ana", SENHA, True)
    a.nuvem.sincronizar()
    guardado(a)
    s = Api(a.livro, a.srv).painel()["dados"]["servidor"]
    assert s["usaCorreio"] and s["correio"]["guardados"] == s["correio"]["total"] == 1
    a.livro.registrar("entrada", entrada())  # o correio ainda não viu
    s = Api(a.livro, a.srv).painel()["dados"]["servidor"]["correio"]
    assert s["guardados"] < s["total"] == 2


def test_os_dois_publicam_o_mesmo_item(relays):
    async def tudo():
        c = nostr_sdk.Client()
        u = nostr_sdk.RelayUrl.parse(relays[1][0])
        await c.add_relay(u)
        await c.try_connect()
        x = correio.Correio.__new__(correio.Correio)
        x.caixa, x.parar, x._descanso = correio.Caixa(b"1" * 32), threading.Event(), {}
        velho = x.caixa.fechar("registros", "item", {"t": "registros"})
        await asyncio.sleep(1.1)
        novo = x.caixa.fechar("registros", "item", {"t": "registros"})
        assert await x._mandar(c, relays[1][0], "registros", [novo])
        r = await c.send_event(velho, target=nostr_sdk.SendEventTarget.to([u]))
        assert not r.success, r
        print(list(r.failed.values()))
        assert await x._mandar(c, relays[1][0], "registros", [velho]) and x._acordado(relays[1][0])
        await c.shutdown()
    asyncio.run(tudo())


def test_perda_dos_dois_computadores(dupla, computador, sem_direto, relays):
    a, b = dupla
    fotos = [os.urandom(60_000) for _ in range(2)]
    a.lancar("entrada", entrada())
    for f in fotos:
        a.lancar("compra", compra(nota=a.livro.guardar_foto(f)))
    guardado(a)
    antes, codigo, eu = saldo(a.livro), a.codigo, a.livro.eu
    a.desligar()
    b.desligar()
    novo = computador(codigo)
    assert len(novo.nuvem.sincronizar()["confirmar"]) == 2
    novo.nuvem.sincronizar(confirmar=True)
    assert saldo(novo.livro) == antes and all(novo.livro.foto(L._sha(f)) == f for f in fotos)
    novo.livro.entrar(eu, SENHA)  # a mesma senha volta a valer
    novo.lancar("compra", compra(valor=100))
    assert novo.livro.verificar() == []


def test_servidor_da_rede_so_ve_dados_cifrados(computador, relays):
    a = computador()
    a.livro.criar_socio("Ana", SENHA, True)
    a.lancar("compra", compra(quem="Fornecedor Secreto"))
    guardado(a)

    async def tudo():
        c = nostr_sdk.Client()
        u = nostr_sdk.RelayUrl.parse(relays[1][0])
        await c.add_relay(u)
        await c.try_connect()
        e = await (await c.relay(u)).fetch_events(nostr_sdk.Filter().kind(correio.TIPO))
        await c.shutdown()
        return list(e)
    eventos = asyncio.run(tudo())
    assert len(eventos) >= 2
    chave = bytes.fromhex(N.abrir_codigo(a.codigo)["chave"])
    for e in eventos:
        cru = e.as_json()
        assert "Secreto" not in cru and not any(h in cru for (h, *_) in a.livro._linhas())
        assert correio.Caixa(chave).abrir(e) and correio.Caixa(b"x" * 32).abrir(e) is None


def test_o_que_o_servidor_apaga_e_publicado_de_novo(computador, monkeypatch):
    a = computador()
    a.livro.criar_socio("Ana", SENHA, True)
    a.nuvem.sincronizar()
    guardado(a)
    monkeypatch.setattr(correio, "CONFERIR", -10)
    real, sumiu, mandou = correio.Correio._existem, [], []

    async def existem(self, cliente, s, tabela, nomes):
        if not sumiu:
            sumiu.append(nomes)
            return set()
        return await real(self, cliente, s, tabela, nomes)
    mandar = correio.Correio._mandar

    async def mandado(self, *x):
        mandou.append(x[1])
        return await mandar(self, *x)
    async def ler(self, cliente, local):  # o servidor já não devolve o item
        return True
    monkeypatch.setattr(correio.Correio, "_ler", ler)
    monkeypatch.setattr(correio.Correio, "_existem", existem)
    monkeypatch.setattr(correio.Correio, "_mandar", mandado)
    esperar(lambda: sumiu and mandou)
    guardado(a)


def test_foto_apagada_por_um_servidor_volta():
    """O registro continua em todos; só a foto sumiu de um deles."""
    class Local:
        tem = {"registros": {}, "fotos": {"f" * 64}}

        def ler(self, tabela, h):
            return base64.b64encode(b"foto").decode()
    x = correio.Correio.__new__(correio.Correio)
    x.caixa, x.parar, x._descanso, x.servidores = correio.Caixa(b"1" * 32), threading.Event(), {}, ["a", "b"]
    x.db = sqlite3.connect(":memory:")
    x.db.execute("CREATE TABLE publicado(hash TEXT, servidor TEXT, tabela TEXT, partes INTEGER, quando INTEGER, PRIMARY KEY(hash, servidor))")
    x._marcar("fotos", "f" * 64, "a", 1)
    mandou = []

    async def mandar(cliente, s, tabela, eventos):
        mandou.append((s, tabela))
        return True

    async def existem(*a):
        return set()
    x._mandar, x._existem = mandar, existem
    asyncio.run(x._publicar(None, Local()))
    assert mandou == [("b", "fotos")]


def test_foto_que_sumiu_nao_trava_a_recuperacao(computador, sem_direto, monkeypatch):
    a = computador()
    a.livro.criar_socio("Ana", SENHA, True)
    foto = os.urandom(50_000)
    a.lancar("compra", compra(nota=a.livro.guardar_foto(foto)))
    a.lancar("compra", compra(valor=300))
    guardado(a)
    a.desligar()
    monkeypatch.setattr(correio, "DESISTIR", 2)
    real = correio.Correio._guardar

    def sem_foto(self, evento, local, s=None):
        aberto = self.caixa.abrir(evento)
        if aberto and aberto[0]["t"] == "fotos":
            return
        real(self, evento, local, s)
    monkeypatch.setattr(correio.Correio, "_guardar", sem_foto)
    novo = computador(a.codigo)
    novo.nuvem.sincronizar(confirmar=True)
    assert saldo(novo.livro) == saldo(a.livro) and novo.livro.verificar() == []
    assert novo.livro.fotos_perdidas() == {L._sha(foto)} and novo.livro.incidentes()
    assert L.Livro(":memory:").importar(novo.livro.exportar(), True)["novos"] == 2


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

