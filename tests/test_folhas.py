"""Várias fotos no mesmo rascunho do Auto."""
import json
import os

import pytest

from app import folhas as F
from app import leitor

from .test_caixa import scrypt_rapido  # noqa: F401
from .test_manuscrito import LIDO, api, certo, espera, foto, linha  # noqa: F401


def item(f, data, valor, quem, desc="", tipo="compra", pos=0, **k):
    return {"foto": f, "escrito": f"{data[8:]} {desc} {quem} {valor}", "tipo": tipo, "data": data, "valor": valor, "quem": quem, "desc": desc, "obra": "",
            "categoria": "Material", "forma": "Pix", "duvidas": [], "parte": "", "pos": pos, **k}


def rascunho(*fotos):
    return {"folhas": [{"foto": f, "nome": "", "estado": "fila", "aviso": ""} for f in fotos], "itens": [], "obra": ""}


def le(r, f, *itens, total=0):
    F.acrescentar(r, f, {"itens": list(itens), "titulo": "", "total": total})


A = [("2026-10-05", 42000, "Silva", "areia"), ("2026-10-08", 35000, "Carlos", "frete"), ("2026-10-19", 26470, "Hidro Casa", "cano")]


def folha_a(f):
    return [item(f, *x, pos=i) for i, x in enumerate(A)]


def test_fotos_fora_de_ordem_e_linha_sem_data_no_fim():
    r = rascunho("n", "o")
    le(r, "n", item("n", "2026-11-03", 100, "X", "tinta"), item("n", "", 200, "Y", "cal", pos=1))
    le(r, "o", *folha_a("o"))
    assert [x["data"] for x in r["itens"]] == ["2026-10-05", "2026-10-08", "2026-10-19", "2026-11-03", ""]


def test_mesma_folha_fotografada_duas_vezes_conta_uma_vez():
    r = rascunho("a", "b")
    le(r, "a", *folha_a("a"))
    outra = folha_a("b")
    outra[2]["valor"] = 26410  # a segunda foto foi lida de outro jeito
    le(r, "b", *outra, item("b", "2026-10-28", 999, "Posto", "gasolina", pos=3))
    f = F.folha(r, "b")
    assert f["estado"] == "repetida" and "foto 1" in f["aviso"]
    assert [x["valor"] for x in r["itens"]] == [42000, 35000, 26470, 999]  # a linha que só aparece na segunda entra
    cano = r["itens"][2]
    assert cano["outra"] == {"campo": "valor", "valor": 26410, "foto": "b"} and "valor" in cano["duvidas"]
    F.separar(r, "b")
    assert len(r["itens"]) == 7 and not any("outra" in x for x in r["itens"])
    assert not any(x["repetido"] for x in F.repetidos(r, []))


def test_folha_repetida_com_entrada_trocada_por_compra():
    r = rascunho("a", "b")
    le(r, "a", *folha_a("a"))
    outra = folha_a("b")
    outra[1].update(tipo="entrada", valor=85000)
    le(r, "b", *outra)
    assert len(r["itens"]) == 3 and r["itens"][1]["outra"]["valor"] == 85000 and r["itens"][1]["duvidas"] == ["tipo", "valor"]


def test_tirar_a_foto_original_faz_a_copia_valer():
    r = rascunho("a", "b")
    le(r, "a", *folha_a("a"))
    le(r, "b", *folha_a("b"))
    assert len(r["itens"]) == 3
    F.tirar(r, "a")
    assert [x["foto"] for x in r["itens"]] == ["b"] * 3 and r["folhas"][0]["estado"] == "lida"


def test_pagamento_mensal_igual_nao_e_folha_repetida():
    r = rascunho("o", "n")
    le(r, "o", item("o", "2026-10-05", 66000, "João", "pedreiro"), item("o", "2026-10-06", 45000, "Loca Mais", "betoneira"))
    le(r, "n", item("n", "2026-11-05", 66000, "João", "pedreiro"), item("n", "2026-11-06", 45000, "Loca Mais", "betoneira"))
    assert len(r["itens"]) == 4 and F.folha(r, "n")["estado"] == "lida"


def test_duas_compras_iguais_no_mesmo_dia_perguntam():
    r = rascunho("o", "n")
    le(r, "o", *folha_a("o"))
    le(r, "n", item("n", *A[0]))
    assert len(r["itens"]) == 4
    x = F.repetidos(r, [])
    assert [bool(i["repetido"]) for i in x] == [False, True, False, False] and "foto 1" in x[1]["repetido"]
    x[1]["distinto"] = True
    assert not any(i["repetido"] for i in F.repetidos(r, []))
    assert "caixa" in F.repetidos(r, [{"tipo": "compra", "data": A[2][0], "atual": A[2][1], "num": 7, "quem": "Hidro"}])[3]["repetido"]


@pytest.mark.parametrize("ordem", [("a", "b"), ("b", "a")])
def test_linha_que_continua_em_outra_folha(ordem):
    r = rascunho(*ordem)
    linhas = {"a": [item("a", *A[0]), item("a", "2026-10-08", 0, "Carlos", "frete da", pos=1, duvidas=["valor"])],
              "b": [item("b", "", 35000, "", "areia", duvidas=["data", "quem"]), item("b", *A[2], pos=1)]}
    for f in ordem:
        le(r, f, *linhas[f])
    assert len(r["itens"]) == 3
    x = r["itens"][1]
    assert (x["data"], x["valor"], x["quem"], x["foto"], x["foto2"], x["duvidas"]) == ("2026-10-08", 35000, "Carlos", "b", "a", ["valor"])


NOTA = {"total": 42000, "data": "2026-10-04", "cnpj": "11222333000181", "chave": "", "numero": "12", "valores": [42000]}


@pytest.mark.parametrize("nota_antes", [True, False])
def test_nota_e_caderno_da_mesma_compra_contam_uma_vez(nota_antes):
    r = rascunho("c", "n")
    if nota_antes:
        F.acrescentar_nota(r, "n", NOTA)
    le(r, "c", *folha_a("c"))
    if not nota_antes:
        F.acrescentar_nota(r, "n", NOTA)
    assert len(r["itens"]) == 3
    x = r["itens"][0]
    assert x["nota"] == "n" and x["quem"] == "Silva" and x["cnpj"] == NOTA["cnpj"] and not x.get("so_nota")
    F.tirar(r, "n")
    assert len(r["itens"]) == 3 and "nota" not in r["itens"][0]


def test_nota_sem_linha_no_caderno_vira_compra_para_completar():
    r = rascunho("n")
    F.acrescentar_nota(r, "n", {**NOTA, "data": ""})
    assert r["itens"][0]["valor"] == 42000 and r["itens"][0]["duvidas"] == ["data", "desc", "quem"]


def test_total_escrito_no_papel():
    r = rascunho("a")
    le(r, "a", *folha_a("a"), total=42000 + 35000 + 26470)
    assert F.totais(r) == {}
    r["itens"].pop()
    assert "1.034,70" in F.totais(r)["a"] and "770,00" in F.totais(r)["a"]


def test_foto_sem_lancamento_pede_outra():
    r = rascunho("a")
    F.acrescentar(r, "a", {"itens": [], "titulo": "", "total": 0, "escura": True})
    assert r["folhas"][0]["estado"] == "ruim" and "escura" in r["folhas"][0]["aviso"]


@pytest.mark.skipif(os.name == "nt", reason="a IA de mentira é um roteiro com #!")
def test_foto_ruim_foto_repetida_e_foto_acrescentada_depois(api, tmp_path, monkeypatch):  # noqa: F811
    import base64
    import hashlib
    cod = lambda f: hashlib.sha256(leitor.preparar_foto(base64.b64decode(f["dados"]))).hexdigest()
    um, dois, nada = foto("white", "um.jpg"), foto("red", "dois.jpg"), foto("blue", "parede.jpg")
    (tmp_path / "lido.json").write_text(json.dumps({"por_foto": {
        cod(um): LIDO, cod(nada): {"folha": "outro", "titulo": "", "total": "", "lancamentos": []},
        cod(dois): {"titulo": "", "lancamentos": [linha(escrito="20/11 cal Silva 30,00", data="20/11/2026", quem="Silva", descricao="cal", valor="30,00")]}}}), encoding="utf-8")
    certo(api.auto_baixar())
    espera(api)
    assert certo(api.auto_ler([um, um, {"nome": "x.heic", "dados": "AAAA"}, nada])) == 1  # a repetida é ignorada
    assert espera(api)["erro"] == ""
    r = certo(api.auto_rascunho())
    assert [f["estado"] for f in r["folhas"]] == ["lida", "ruim", "ruim"] and len(r["itens"]) == 3
    # o sócio corrige, e só depois lembra de outra foto
    r["itens"][0]["quem"] = "Corrigido"
    certo(api.auto_salvar(r["itens"], "Obra Sol"))
    certo(api.auto_ler([dois]))
    espera(api)
    r = certo(api.auto_rascunho())
    assert [x["quem"] for x in r["itens"]] == ["Corrigido", "Loja das Cores", "Silva", "Posto"] and r["obra"] == "Obra Sol"
    # girar uma foto troca a imagem e lê de novo
    certo(api.auto_folha(r["folhas"][1]["foto"], "tirar"))
    assert len(certo(api.auto_rascunho())["folhas"]) == 3
    certo(api.auto_descartar())
    assert not api._livro.db.execute("SELECT 1 FROM config WHERE chave LIKE 'autofoto_%'")


@pytest.mark.skipif(os.name == "nt", reason="a IA de mentira é um roteiro com #!")
def test_programa_fechado_no_meio_continua(api, monkeypatch):  # noqa: F811
    certo(api.auto_baixar())
    espera(api)
    with monkeypatch.context() as m:
        m.setattr(api._ia, "ler", lambda *a: None)  # fechou antes de ler
        certo(api.auto_ler([foto()]))
    r = certo(api.auto_rascunho())
    assert r["folhas"][0]["estado"] == "fila" and r["itens"] == []
    certo(api.auto_continuar())
    espera(api)
    assert len(certo(api.auto_rascunho())["itens"]) == 3


def test_saldos_escritos_no_papel():
    r = rascunho("a")
    F.acrescentar(r, "a", {"itens": folha_a("a"), "titulo": "", "total": 0, "saldos": [{"data": "2026-10-05", "valor": 200000}, {"data": "2026-10-20", "valor": 96530}]})
    assert F.saldos(r) == "" and F.saldo_inicial(r, [])["valor"] == 200000  # 2.000,00 menos as três compras
    r["folhas"][0]["saldos"][1]["valor"] = 138530  # o saldo já sem a compra do primeiro dia também vale
    assert F.saldos(r) == ""
    r["folhas"][0]["saldos"][1]["valor"] = 95830
    assert "faltam R$ 7,00" in F.saldos(r) and "965,30" in F.saldos(r)
    r["itens"].append(item("a", "2026-10-05", 200000, "Saldo inicial do caixa", tipo="entrada", inicial=True))
    assert "faltam R$ 7,00" in F.saldos(r) and F.saldo_inicial(r, []) is None


@pytest.mark.parametrize("sem_data", ["primeira", "segunda"])
def test_mesma_folha_com_as_datas_ilegiveis_em_uma_foto(sem_data):
    r, limpa, ruim = rascunho("a", "b"), folha_a("a"), folha_a("b")
    for x in limpa if sem_data == "primeira" else ruim:
        x["data"] = ""
    le(r, "a", *limpa)
    le(r, "b", *ruim)
    assert F.folha(r, "b")["estado"] == "repetida"
    assert [(x["data"], x["valor"]) for x in r["itens"]] == [x[:2] for x in A]
