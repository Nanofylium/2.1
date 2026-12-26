from datetime import date

import pytest

from app import analista, livro as L, relatorio
from app.main import Api
from tests.test_caixa import SENHA, ana, compra, dupla, entrada, scrypt_rapido  # noqa: F401

HOJE = date(2026, 12, 26)


def achados(l, hoje=HOJE):
    return {a["id"]: a for a in analista.analisar(l.lancamentos(), hoje)["achados"]}


def mes_a_mes(l, valores):
    for m, v in valores.items():
        l.registrar("compra", compra(data=f"2026-{m:02d}-10", valor=v, doc="1"))


def test_caixa_vazio_nao_quebra(ana):
    r = analista.analisar([], HOJE)
    assert r["achados"] == r["graficos"] == r["dados"] == []


def test_obra_que_gasta_mais_do_que_recebe(ana):
    ana.registrar("entrada", entrada(valor=1000, obra="Casa"))
    ana.registrar("compra", compra(valor=1500, obra=" casa "))
    ana.registrar("compra", compra(valor=9000, obra="Escritório"))  # nunca recebe: não é prejuízo de obra
    a = achados(ana)
    assert "5,00" in a["obra:Casa"]["texto"] and not any("Escrit" in k for k in a)
    ana.registrar("correcao", {"ref": ana.lancamentos()[1]["hash"], "valor": 900, "motivo": "erro"})
    assert "obra:Casa" not in achados(ana)


def test_mes_acima_da_media_e_tipo_que_puxou(ana):
    mes_a_mes(ana, {9: 10000, 10: 10000, 11: 10000, 12: 13000})
    assert "mes:2026-12" not in achados(ana)  # 30% exatos ainda não avisam
    ana.registrar("compra", compra(data="2026-12-11", valor=5000, categoria="Combustível e transporte"))
    a = achados(ana)
    assert "80%" in a["mes:2026-12"]["texto"] and "tipo:2026-12:Combustível e transporte" in a


def test_um_mes_de_historico_nao_basta(ana):
    mes_a_mes(ana, {11: 100, 12: 100000})
    assert "mes:2026-12" not in achados(ana)


def test_limites_legais(ana):
    ana.registrar("entrada", entrada(data="2026-02-01", valor=287_999_99))
    assert "limite:2026" not in achados(ana)
    ana.registrar("entrada", entrada(data="2026-03-01", valor=1))
    assert achados(ana)["limite:2026"]["nivel"] == "atencao"
    ana.registrar("entrada", entrada(data="2026-03-01", valor=72_000_01))
    assert achados(ana)["limite:2026"]["nivel"] == "urgente"
    r = lambda v: ana.registrar("compra", compra(data="2026-12-05", valor=v, quem="Ana", categoria="Retirada de sócio"))
    r(50_000_00)
    assert "lucro:2026-12:Ana" not in achados(ana)
    r(1)
    assert "lucro:2026-12:Ana" in achados(ana)


def test_folego_do_caixa(ana):
    ana.registrar("entrada", entrada(data="2026-08-01", valor=100000))
    mes_a_mes(ana, {10: 30000, 11: 30000, 12: 20000})
    assert "22 dias" in achados(ana)["folego"]["texto"]  # sobram 20000, e saíram 80000 em 90 dias


def test_mesmo_resultado_para_os_dois_e_sem_gravar(dupla):
    ana, bia = dupla
    ana.registrar("entrada", entrada(obra="Casa", valor=100))
    bia.registrar("compra", compra(obra="Casa", valor=900))
    ana.importar(bia.exportar())
    bia.importar(ana.exportar())
    antes = ana._linhas()
    assert analista.analisar(ana.lancamentos(), HOJE) == analista.analisar(bia.lancamentos(), HOJE)
    assert ana._linhas() == antes


def test_grafico_do_que_foi_encontrado_vem_primeiro(ana):
    mes_a_mes(ana, {12: 1})
    for i in range(6):
        ana.registrar("compra", compra(data="2026-12-10", valor=100 + i, quem=f"L{i}"))
    r = analista.analisar(ana.lancamentos(), HOJE)
    assert r["achados"][0]["id"] == "semnota" and r["graficos"][0]["id"] == "nota"
    nomes = {c["fid"] for c in r["campos"]}
    assert all(set(d) == nomes for d in r["dados"])


def test_prestacao_de_contas(dupla):
    ana, bia = dupla
    a, b = Api(ana), Api(bia)
    ana.registrar("entrada", entrada(data="2026-01-10", valor=10000))
    ana.registrar("compra", compra(data="2026-01-11", valor=3000))
    bia.importar(ana.exportar())
    r = a.contas("2026-01")["dados"]
    assert (r["entrou"], r["saiu"], r["final"], r["encerrado"]) == (10000, 3000, 7000, True)
    assert r["selo"] == b.contas("2026-01")["dados"]["selo"]
    assert a.assinar_contas("2026-01", r["selo"], True, "")["ok"]
    assert "já assinou" in a.assinar_contas("2026-01", r["selo"], True, "")["erro"]
    assert "ressalva" in b.assinar_contas("2026-01", r["selo"], False, " ")["erro"]
    bia.importar(ana.exportar())
    assert b.assinar_contas("2026-01", r["selo"], False, "falta nota")["ok"]
    ana.importar(bia.exportar())
    s = a.contas("2026-01")["dados"]["socios"]
    assert [x["assinatura"]["vale"] for x in s] == [True, True] and {x["assinatura"]["acordo"] for x in s} == {True, False}
    assert a._gerar_livro("2026-01", "pdf").startswith(b"%PDF") and "falta nota" in " ".join(a._assinaturas("2026-01"))
    # Uma compra atrasada, mesmo em mês anterior, derruba as assinaturas
    bia.registrar("compra", compra(data="2025-12-30", valor=1))
    ana.importar(bia.exportar())
    r2 = a.contas("2026-01")["dados"]
    assert [x["assinatura"]["vale"] for x in r2["socios"]] == [False, False]
    assert "mudou" in a.assinar_contas("2026-01", r["selo"], True, "")["erro"]
    assert a.assinar_contas("2026-01", r2["selo"], True, "")["ok"] and ana.verificar() == []


def test_nao_assina_mes_aberto_nem_pela_porta_comum(ana):
    a, mes = Api(ana), date.today().isoformat()[:7]
    assert "terminou" in a.assinar_contas(mes, a.contas(mes)["dados"]["selo"], True, "")["erro"]
    assert not a.registrar("ciencia", {"mes": "2026-01", "selo": "0" * 64, "saldo": 1, "acordo": True, "motivo": ""})["ok"]
    for ruim in ({"mes": "2026-13"}, {"selo": "x"}, {"saldo": "1"}, {"acordo": 1}):
        with pytest.raises(L.Erro):
            L.limpar("ciencia", {"mes": "2026-01", "selo": "0" * 64, "saldo": 1, "acordo": True, "motivo": "", **ruim})
