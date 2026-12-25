import gzip
import json
import sqlite3
from datetime import date, timedelta

import pytest

from app import conferencia, leitor
from app import livro as L

HOJE = date.today().isoformat()
SENHA = "uma senha longa"


@pytest.fixture(autouse=True)
def scrypt_rapido(monkeypatch):
    monkeypatch.setattr(L, "_chave_da_senha", lambda s, sal: L.hashlib.sha256(sal + s.encode()).digest())


def compra(**k):
    return {"valor": 5000, "data": HOJE, "quem": "Depósito", "obra": "Obra A", "forma": "Pix", "desc": "Cimento", **k}


def entrada(**k):
    return {"valor": 100000, "data": HOJE, "quem": "Cliente", "obra": "Obra A", "forma": "Pix", **k}


def saldo(l):
    return sum(x["atual"] * {"entrada": 1, "compra": -1}.get(x["tipo"], 0) for x in l.lancamentos())


@pytest.fixture
def ana(tmp_path):
    l = L.Livro(str(tmp_path / "ana.db"))
    l.criar_socio("Ana", SENHA)
    return l


@pytest.fixture
def dupla(ana, tmp_path):
    bia = L.Livro(str(tmp_path / "bia.db"))
    assert bia.importar(ana.exportar())["confirmar"][0]["nome"] == "Ana"
    bia.importar(ana.exportar(), confirmar=True)
    bia.criar_socio("Bia", SENHA)
    ana.importar(bia.exportar(), confirmar=True)
    return ana, bia


def test_compra_baixa_saldo_e_correcao_mantem_original(ana):
    ana.registrar("entrada", entrada())
    h = ana.registrar("compra", compra())
    assert saldo(ana) == 95000
    ana.registrar("correcao", {"ref": h, "valor": 4000, "motivo": "desconto"})
    assert saldo(ana) == 96000
    c = next(x for x in ana.lancamentos() if x["hash"] == h)
    assert (c["valor"], c["atual"]) == (5000, 4000)
    assert ana.verificar() == []


@pytest.mark.parametrize("ruim", [{"valor": 0}, {"valor": -1}, {"valor": 1.5}, {"valor": True}, {"quem": " "}, {"data": "2026-13-01"},
                                  {"data": (date.today() + timedelta(1)).isoformat()}, {"nota": "x"}, {"nota": "a" * 64}])
def test_recusa_compra_invalida(ana, ruim):
    with pytest.raises(L.Erro):
        ana.registrar("compra", compra(**ruim))
    assert ana.lancamentos() == []


def test_senha(ana):
    pub = ana.eu
    ana.sair()
    with pytest.raises(L.Erro):
        ana.registrar("compra", compra())
    with pytest.raises(L.Erro, match="incorreta"):
        ana.entrar(pub, "outra senha qualquer")
    ana.entrar(pub, SENHA)
    ana.registrar("compra", compra())


def test_banco_recusa_alterar_e_apagar(ana):
    for sql in ("UPDATE registros SET corpo='x'", "DELETE FROM registros"):
        with pytest.raises(sqlite3.DatabaseError, match="permanente"):
            ana.db.execute(sql)


def sem_travas(l):
    for (n,) in l.db.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall():
        l.db.execute(f"DROP TRIGGER {n}")


@pytest.mark.parametrize("sql", [
    "UPDATE registros SET corpo=replace(corpo,'5000','1000') WHERE n=2",
    "DELETE FROM registros WHERE n=2", "DELETE FROM registros WHERE n=3"])
def test_detecta_fraude_direto_no_arquivo(ana, sql):
    ana.registrar("compra", compra())
    ana.registrar("compra", compra(quem="Outro"))
    sem_travas(ana)
    ana.db.execute(sql)
    assert ana.verificar()
    with pytest.raises(L.Erro):
        ana.exportar()


def test_troca_entre_socios(dupla):
    ana, bia = dupla
    ana.registrar("entrada", entrada())
    foto = bia.guardar_foto(b"jpeg")
    bia.registrar("compra", compra(nota=foto))
    bia.importar(ana.exportar())
    assert ana.importar(bia.exportar())["novos"] == 1
    assert ana.importar(bia.exportar())["novos"] == 0
    assert saldo(ana) == saldo(bia) == 95000
    assert ana.foto(foto) == b"jpeg"
    assert ana.verificar() == bia.verificar() == []


def test_historico_refeito_depois_de_enviado_e_flagrado(dupla):
    ana, bia = dupla
    antes = ana.db.execute("SELECT max(n) FROM registros").fetchone()[0]
    ana.registrar("compra", compra(valor=90000))
    bia.importar(ana.exportar())
    corrente = ana._config("corrente:" + ana.eu)
    sem_travas(ana)
    ana.db.execute("DELETE FROM registros WHERE corrente=? AND n>?", (corrente, antes))
    ana.registrar("compra", compra(valor=100))
    assert ana.verificar() == []  # sozinho, o computador da Ana parece correto
    with pytest.raises(L.Erro, match="duas versões"):
        bia.importar(ana.exportar())
    assert bia.incidentes()


def test_registros_apagados_voltam_pelo_outro_socio(dupla, tmp_path):
    ana, bia = dupla
    ana.registrar("compra", compra())
    bia.importar(ana.exportar())
    novo = L.Livro(str(tmp_path / "novo.db"))
    novo.importar(bia.exportar(), confirmar=True)
    novo.entrar(ana.eu, SENHA)
    novo.registrar("compra", compra(quem="Outro"))
    assert len(novo.lancamentos()) == 2 and novo.verificar() == []
    assert ana.importar(novo.exportar())["novos"] == 1


def editar(pacote, f):
    p = json.loads(gzip.decompress(pacote))
    f(p)
    return gzip.compress(json.dumps(p).encode())


def test_recusa_arquivo_adulterado(dupla):
    ana, bia = dupla
    bia.registrar("compra", compra())

    def muda(p):
        for r in p["registros"]:
            r["corpo"] = r["corpo"].replace('"valor":5000', '"valor":1000')
    for ruim in (editar(bia.exportar(), muda), editar(bia.exportar(), lambda p: p["registros"].pop(0)), b"lixo", gzip.compress(b"[]")):
        with pytest.raises(L.Erro):
            ana.importar(ruim)
    assert ana.lancamentos() == []


def test_terceiro_socio_e_outro_caixa_sao_recusados(dupla, tmp_path):
    ana, bia = dupla
    with pytest.raises(L.Erro):
        ana.criar_socio("Caio", SENHA)
    fora = L.Livro(str(tmp_path / "fora.db"))
    fora.criar_socio("Caio", SENHA)
    with pytest.raises(L.Erro, match="outro caixa"):
        ana.importar(fora.exportar(), confirmar=True)


def test_alertas(ana):
    velho = (date.today() - timedelta(30)).isoformat()
    ana.registrar("compra", compra())
    ana.registrar("compra", compra(data=velho, quem="B"))
    ana.registrar("compra", compra())
    f = ana.guardar_foto(b"n")
    lido = {"valores": [700], "data": "", "cnpj": ""}
    ana.registrar("compra", compra(quem="C", nota=f, lido=lido))
    ana.registrar("compra", compra(quem="D", valor=700, nota=f, lido=lido))
    ana.registrar("compra", compra(quem="E", valor=99000))
    t = {(a["titulo"], a["num"]) for a in conferencia.alertas(ana.lancamentos())}
    assert {("Saldo negativo", 0), ("Compra sem nota fiscal", 1), ("Declarada com atraso", 2), ("Possível compra repetida", 3),
            ("Valor diferente da nota", 4), ("Mesma nota usada duas vezes", 5), ("Valor fora do padrão", 6)} <= t
    assert ("Valor diferente da nota", 5) not in t


def test_interpreta_nota():
    r = leitor.interpretar(["CNPJ: 11.222.333/0001-81", "Emissão 05/01/2026 10:22", "AREIA 2 x 50,00  100,00",
                            "SUBTOTAL 1.334,56", "Desconto 100,00", "VALOR A PAGAR R$ 1.234,56", "Total de tributos 200,00", "Dinheiro 2.000,00"])
    assert (r["total"], r["data"], r["cnpj"]) == (123456, "2026-01-05", "11222333000181")
    assert leitor.interpretar(["11.222.333/0001-82"])["cnpj"] == ""


def test_recusa_foto_invalida():
    with pytest.raises(L.Erro):
        leitor.preparar_foto(b"nada")
