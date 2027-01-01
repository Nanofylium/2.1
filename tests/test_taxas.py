import json
from datetime import date

import pytest

from app import conferencia, extrato as X, folhas as F
from app.livro import Erro, limpar
from app.main import EXTRATO_TESTE, pdf_teste

from .test_caixa import scrypt_rapido  # noqa: F401
from .test_folhas import item, rascunho
from .test_manuscrito import api, certo  # noqa: F401


@pytest.fixture
def banco():
    return X.ler(pdf_teste())[0]


def folha(**k):
    r = rascunho("a")
    F.folha(r, "a").update(estado="lida", saldos=[{"data": "2026-02-27", "valor": 1}])
    r["itens"] = [item("a", "2026-02-24", 4800, "Loja")]
    return r


def test_le_o_pdf_e_acha_as_taxas(banco):
    assert (banco["conta"], banco["inicio"], banco["fim"], len(banco["itens"])) == ("1234", "2026-02-24", "2026-03-02", 9)
    assert banco["itens"][-2]["id"] == "17474354" and banco["itens"][-2]["texto"] == "Pix Enviado Jardim Exemplo Ltda"
    t = X.tarifas(banco)
    assert [(x["cobrada"], x["dia"], x["certo"], x["valor"]) for x in t] == [
        ("2026-02-25", "2026-02-24", True, 280), ("2026-02-27", "2026-02-25", True, 175), ("2026-02-27", "2026-02-26", True, 175), ("2026-03-02", "2026-02-27", False, 990)]
    assert len({x["codigo"] for x in t}) == 4


def test_pdf_que_nao_fecha_ou_de_outro_tipo_e_recusado():
    errado = [list(l) for l in EXTRATO_TESTE]
    errado[3][2] = "- R$ 7,75"
    with pytest.raises(Erro, match="não fecham"):
        X.ler(pdf_teste(errado))
    with pytest.raises(Erro, match="Não achei"):
        X.ler(pdf_teste([]))
    with pytest.raises(Erro, match="abrir este PDF"):
        X.ler(b"%PDF-1.4 quebrado")
    assert len(X.ler(pdf_teste(EXTRATO_TESTE[::-1]))[0]["itens"]) == 9  # o mais antigo em cima também serve


def test_so_entram_as_taxas_do_periodo_e_uma_vez(banco):
    r, t = folha(), X.tarifas(banco)
    assert F.por_tarifas(r, t[:3], {}, set()) == {"postas": 3, "soma": 630, "outras": 0, "usadas": 0}
    assert F.por_tarifas(r, t[:3], {}, set())["postas"] == 0 and len(r["itens"]) == 4
    assert [x["data"] for x in r["itens"]] == ["2026-02-24", "2026-02-24", "2026-02-25", "2026-02-26"]
    assert not any(x["repetido"] for x in F.repetidos(r, []))
    outra = folha()
    outra["itens"][0]["data"] = outra["folhas"][0]["saldos"][0]["data"] = "2026-01-10"
    assert F.por_tarifas(outra, t, {}, set()) == {"postas": 0, "soma": 0, "outras": 4, "usadas": 0}
    # a que já está em outro relatório não entra, e a que o sócio tirou não volta sozinha
    nova = folha()
    assert F.por_tarifas(nova, t[:3], {t[0]["codigo"]: {}}, set())["usadas"] == 1
    nova["itens"] = nova["itens"][:1]
    assert F.por_tarifas(nova, t[:3], {}, set(), de_novo=False)["postas"] == 1


def test_mes_assinado_nao_muda(banco):
    r, t = folha(), X.tarifas(banco)
    r["folhas"][0]["saldos"][0]["data"] = "2026-03-05"
    F.por_tarifas(r, t[3:], {}, {"2026-02"})
    assert [x["data"] for x in r["itens"] if x.get("tarifa")] == ["2026-03-02"]


def test_taxa_presa_a_um_relatorio_no_caixa(api, tmp_path):  # noqa: F811
    (tmp_path / "e.pdf").write_bytes(pdf_teste())
    api._dialogo = lambda *a, **k: str(tmp_path / "e.pdf")
    assert certo(api.importar_extrato()) == 9
    livres = certo(api.painel())["taxas"]
    assert [t["dia"] for t in livres] == ["2026-02-24", "2026-02-25", "2026-02-26", "2026-02-27"]
    assert certo(api.lancar_taxas("2026-02")) == 4
    p = certo(api.painel())
    assert p["taxas"] == [] and not any(m["tarifa"] for m in p["banco"]["pendentes"]) and p["saiu"] == 1620
    assert not any(a["num"] for a in p["alertas"])  # taxa não tem nota nem é compra repetida
    assert "Não há taxas novas" in api.lancar_taxas("2026-02")["erro"]
    # o mesmo código é recusado mesmo que a tela insista
    x = next(x for x in p["lancamentos"] if x.get("tarifa"))
    de_novo = {k: x[k] for k in limpar("compra", x)}
    with pytest.raises(Erro, match="já está no relatório de 02/2026"):
        api._livro.registrar_varios([("compra", de_novo)])
    # anulada, fica livre
    certo(api.registrar("correcao", {"ref": x["hash"], "valor": 0, "motivo": "teste"}))
    assert [t["codigo"] for t in certo(api.painel())["taxas"]] == [x["tarifa"]]


def test_taxas_do_extrato_no_rascunho_do_auto(api, tmp_path):  # noqa: F811
    (tmp_path / "e.pdf").write_bytes(pdf_teste())
    api._dialogo = lambda *a, **k: str(tmp_path / "e.pdf")
    assert "Leia a folha antes" in api.auto_taxas()["erro"]
    r = rascunho("a")
    F.folha(r, "a").update(estado="lida", titulo="", saldos=[{"data": "2026-02-26", "valor": 1}])
    r["itens"] = [item("", "2026-02-24", 4800, "Loja", "tinta", obra="Casa")]
    api._guardar_rascunho(r)
    assert certo(api.auto_taxas()) == {"postas": 3, "soma": 630, "outras": 1, "usadas": 0, "achadas": 4}
    itens = certo(api.auto_rascunho())["itens"]
    assert certo(api.auto_salvar(itens))["meses"][0]["saiu"] == 5430
    assert certo(api.auto_gravar(itens, False))["gravados"] == 4
    assert sum(1 for x in api._livro.lancamentos() if x.get("tarifa")) == 3
    # a mesma folha e o mesmo extrato em outro relatório: nenhuma taxa volta
    api._guardar_rascunho(json.loads(json.dumps({**r, "itens": r["itens"][:1]})))
    assert certo(api.auto_taxas())["usadas"] == 3


def test_ofx_e_pdf_do_mesmo_periodo_nao_dobram(banco):
    ofx = {**banco, "banco": "0033", "hash": "b", "itens": [{**i, "id": f"x{n}", "texto": i["texto"].upper()} for n, i in enumerate(banco["itens"])]}
    c = X.conferir([], [{**banco, "hash": "a"}, ofx], [])
    assert c["total"] == 9 and {t["codigo"] for t in X.tarifas(ofx)} == {t["codigo"] for t in X.tarifas(banco)}


def test_os_dois_lancam_a_mesma_taxa_sem_internet():
    x = {"num": 1, "tipo": "compra", "tarifa": "a" * 64, "atual": 175, "valor": 175, "data": "2026-02-25", "quem": "Banco", "socio": "Ana", "nota": "", "lido": None, "cnpj": "", "em": "2026-02-25T10:00:00+00:00"}
    a = conferencia.alertas([x, {**x, "num": 2}])
    assert [y["titulo"] for y in a if y["num"]] == ["Mesma taxa lançada duas vezes"]


def test_taxa_lancada_a_mao_nao_entra_de_novo(api, tmp_path):  # noqa: F811
    (tmp_path / "e.pdf").write_bytes(pdf_teste())
    api._dialogo = lambda *a, **k: str(tmp_path / "e.pdf")
    certo(api.registrar("compra", {"valor": 280, "data": "2026-02-25", "quem": "Banco", "obra": "Taxas", "forma": "Pix", "desc": "tarifa", "categoria": "Tarifa bancária"}))
    certo(api.importar_extrato())
    assert [t["valor"] for t in certo(api.painel())["taxas"]] == [175, 175, 990]
    r = rascunho("a")
    F.folha(r, "a").update(estado="lida", saldos=[{"data": "2026-02-26", "valor": 1}])
    r["itens"] = [item("", "2026-02-24", 4800, "Loja")]
    api._guardar_rascunho(r)
    assert certo(api.auto_taxas()) == {"postas": 2, "soma": 350, "outras": 1, "usadas": 1, "achadas": 4}
