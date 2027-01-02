"""O treino não pode tocar no caixa da empresa nem na rede."""
import hashlib
import inspect
import os
import time

import pytest

from app import livro, main as M, treino
from app.livro import Livro
from app.main import Api


@pytest.fixture(autouse=True)
def senha_rapida(monkeypatch):
    monkeypatch.setattr(livro, "_chave_da_senha", lambda s, sal: hashlib.sha256(sal + s.encode()).digest())


@pytest.fixture
def t():
    x = treino.Treino()
    yield x
    x._encerrar()


def certo(r):
    assert r["ok"], r
    return r["dados"]


def test_comeca_com_um_mes_que_falta_so_uma_assinatura(t):
    p = certo(t.painel())
    assert (p["entrou"] - p["saiu"], p["falhas"], p["nuvem"], p["servidor"]) == (1_161_500, [], False, None)
    mes = treino._mes_passado(1)[:7]
    c = certo(t.contas(mes))
    assert [(s["eu"], bool(s["assinatura"])) for s in c["socios"]] == [(False, True), (True, False)]
    assert certo(t.assinar_contas(mes, c["selo"], True, "")) is True  # a segunda assinatura emite o relatório
    r = certo(t.relatorios())
    assert [x["mes"] for x in r["lista"]] == [mes] and r["blockchain"] is False and certo(t.carimbar()) == 0


def test_o_que_sai_do_computador_fica_desligado(t):
    # quem criar uma ação nova em Api precisa decidir aqui se ela pode existir no treino
    podem = {"abrir_treino", "anexar_assinado", "aprender", "assinar_contas", "auto_cancelar", "auto_continuar", "auto_descartar", "auto_estado", "auto_folha", "auto_foto", "auto_gravar", "auto_ler", "auto_pdf",
             "auto_rascunho", "auto_salvar", "auto_taxas", "carimbar", "contas", "dispensar_boasvindas", "enviar_relatorio", "foto", "importar_extrato", "inicio", "lancar_taxas", "ler_foto",
             "licencas", "livro_caixa", "painel", "registrar", "relatorios", "salvar_relatorio", "servidor_situacao"} - set(treino.DESLIGADOS)
    todas = {n for n, _ in inspect.getmembers(Api, callable) if not n.startswith("_")}
    assert todas == podem | set(treino.DESLIGADOS)
    for n in treino.DESLIGADOS:
        r = getattr(t, n)()
        assert not r["ok"] and "No treino" in r["erro"], n


def test_salvar_avisa_no_nome_e_no_pdf_que_e_treino(t, tmp_path):
    pedidos = []

    class Janela:
        def create_file_dialog(self, tipo, **k):
            pedidos.append(k["save_filename"])
            return str(tmp_path / k["save_filename"])
    t._janela = Janela()
    mes = treino._mes_passado(1)[:7]
    assert certo(t.livro_caixa(mes, "pdf"))
    assert pedidos == [f"TREINO-livro-caixa-{mes}.pdf"]
    import pypdfium2
    d = pypdfium2.PdfDocument(str(tmp_path / pedidos[0]))
    assert treino.RAZAO in d[0].get_textpage().get_text_bounded()
    d.close()


def test_auto_le_a_folha_de_exemplo_com_um_erro_para_corrigir(t):
    certo(t.auto_ler([{"nome": "x", "dados": "qualquer coisa"}]))
    fim = time.monotonic() + 20
    while certo(t.auto_estado())["etapa"]:
        assert time.monotonic() < fim
        time.sleep(0.1)
    itens = certo(t.auto_rascunho())["itens"]
    assert [x["valor"] for x in itens] == [87_50, 270_00, 5_300_00, 96_00, 2_118_40] and [x["duvidas"] for x in itens] == [[], ["valor"], [], [], []]
    for x in itens:
        x.update(obra=x["obra"] or "Obra")
    assert "destacados" in t.auto_gravar(itens, True)["erro"]
    itens[1].update(valor=220_00, duvidas=[])
    assert certo(t.auto_gravar(itens, True)) == {"gravados": 5, "emitidos": ["2026-12"]}


def test_extrato_de_exemplo_deixa_quatro_movimentos(t):
    assert certo(t.importar_extrato()) == 9
    p = certo(t.painel())
    assert sorted(m["texto"].split()[0] for m in p["banco"]["pendentes"]) == ["Pix", "Saque", "Tarifa", "Tarifa"] and not p["banco"]["semBanco"]
    assert certo(t.lancar_taxas(treino._mes_passado(1)[:7])) == 2


def test_recomecar_volta_ao_inicio(t):
    compra = treino._compra(1_00, treino._mes_passado(2), "Loja", "Obra", "Prego")
    certo(t.registrar(*compra))
    certo(t.recomecar("anular"))
    p = certo(t.painel())
    assert len(p["lancamentos"]) == 7 and [a["titulo"] for a in p["alertas"]].count("Possível compra repetida") == 1
    certo(t.recomecar("compra"))
    assert len(certo(t.painel())["lancamentos"]) == 6


def test_nota_de_exemplo_e_lida_de_verdade(t):
    r = certo(t.ler_foto(certo(t.exemplo("nota"))))
    assert r["total"] == 348_90 and r["cnpj"] == "11222333000181"


def test_janela_separada_e_progresso(tmp_path, monkeypatch):
    import webview

    class Evento(list):
        def __iadd__(self, f):
            self.append(f)
            return self

    class Janela:
        def __init__(self, titulo, url, js_api, **k):
            self.titulo, self.api, self.js = titulo, js_api, []
            self.events = type("E", (), {"closed": Evento()})()

        def restore(self):
            pass
        show = restore

        def evaluate_js(self, s):
            self.js.append(s)
    abertas = []
    monkeypatch.setattr(webview, "create_window", lambda *a, **k: abertas.append(Janela(*a, **k)) or abertas[-1])
    monkeypatch.setattr(M, "pasta_dados", lambda: str(tmp_path))
    api = Api(Livro(str(tmp_path / "c.db")))
    assert certo(api.aprender()) == {"feitos": [], "boasvindas": True}
    certo(api.abrir_treino("compra"))  # sem senha
    j = abertas[0]
    assert "TREINO" in j.titulo and certo(j.api.inicio())["guia"] == "compra" and certo(j.api.inicio())["treino"]
    certo(api.abrir_treino("entrada"))
    certo(api.abrir_treino("x');alert('"))  # nome inválido não vira código
    assert len(abertas) == 1 and j.js == ["comecaGuia('entrada')"]
    certo(j.api.guia_feito("compra"))
    certo(j.api.registrar(*treino._compra(1_00, treino._mes_passado(2), "Loja", "Obra", "Prego")))
    assert certo(api.aprender()) == {"feitos": ["compra"], "boasvindas": False}
    assert api._livro.lancamentos() == [] and api._livro.socios() == {}  # o caixa da empresa não viu nada
    pasta = j.api._pasta
    for f in j.events.closed:
        f()
    assert not os.path.exists(pasta)
    certo(api.abrir_treino())
    assert len(abertas) == 2
    abertas[1].api._encerrar()
