import gzip
import json
import sqlite3
from datetime import date, timedelta

import pytest

from app import conferencia, documentos, extrato, leitor, relatorio
from app.main import OFX_TESTE
from app import livro as L

HOJE = date.today().isoformat()
SENHA = "uma senha longa"


@pytest.fixture(autouse=True)
def scrypt_rapido(monkeypatch):
    monkeypatch.setattr(L, "_chave_da_senha", lambda s, sal: L.hashlib.sha256(sal + s.encode()).digest())


def compra(**k):
    return {"valor": 5000, "data": HOJE, "quem": "Depósito", "obra": "Obra A", "forma": "Pix", "desc": "Cimento", "categoria": "Material", **k}


def entrada(**k):
    return {"valor": 100000, "data": HOJE, "quem": "Cliente", "obra": "Obra A", "forma": "Pix", **k}


def saldo(l):
    return sum(x["atual"] * {"entrada": 1, "compra": -1}.get(x["tipo"], 0) for x in l.lancamentos())


@pytest.fixture
def ana(tmp_path):
    l = L.Livro(str(tmp_path / "ana.db"))
    l.criar_socio("Ana", SENHA, True)
    return l


@pytest.fixture
def dupla(ana, tmp_path):
    bia = L.Livro(str(tmp_path / "bia.db"))
    assert bia.importar(ana.exportar())["confirmar"][0]["nome"] == "Ana"
    bia.importar(ana.exportar(), confirmar=True)
    bia.criar_socio("Bia", SENHA, True)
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
                                  {"data": (date.today() + timedelta(1)).isoformat()}, {"nota": "x"}, {"nota": "a" * 64},
                                  {"cnpj": "11.222.333/0001-82"}, {"categoria": "x"}])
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

    def sem_primeiro(p):
        del p["registros"][next(i for i, r in enumerate(p["registros"]) if json.loads(r["corpo"])["socio"] == bia.eu)]
    for ruim in (editar(bia.exportar(), muda), editar(bia.exportar(), sem_primeiro), b"lixo", gzip.compress(b"[]")):
        with pytest.raises(L.Erro):
            ana.importar(ruim)
    assert ana.lancamentos() == []


def test_terceiro_socio_e_outro_caixa_sao_recusados(dupla, tmp_path):
    ana, bia = dupla
    with pytest.raises(L.Erro):
        ana.criar_socio("Caio", SENHA, True)
    fora = L.Livro(str(tmp_path / "fora.db"))
    fora.criar_socio("Caio", SENHA, True)
    with pytest.raises(L.Erro, match="outro caixa"):
        ana.importar(fora.exportar(), confirmar=True)


def test_alertas(ana):
    velho = (date.today() - timedelta(30)).isoformat()
    ana.registrar("compra", compra())
    ana.registrar("compra", compra(data=velho, quem="B"))
    ana.registrar("compra", compra())
    ana.registrar("entrada", entrada(valor=2_000_000, forma="Dinheiro"))
    ana.registrar("entrada", entrada(valor=1_000_000, forma="Dinheiro", doc="12"))
    ana.registrar("compra", compra(valor=4_000_000, quem="Z", categoria="Outros"))
    f = ana.guardar_foto(b"n")
    lido = {"valores": [700], "data": "", "cnpj": ""}
    ana.registrar("compra", compra(quem="C", nota=f, lido=lido))
    ana.registrar("compra", compra(quem="D", valor=700, nota=f, lido=lido))
    ana.registrar("compra", compra(quem="E", valor=99000))
    t = {(a["titulo"], a["num"]) for a in conferencia.alertas(ana.lancamentos())}
    assert {("Saldo negativo", 0), ("Compra sem nota fiscal", 1), ("Declarada com atraso", 2), ("Possível compra repetida", 3),
            ("Entrada sem nota emitida", 4), ("Verificar declaração DME", 5),
            ("Valor diferente da nota", 7), ("Mesma nota usada duas vezes", 8), ("Valor fora do padrão", 9)} <= t
    assert not {("Valor diferente da nota", 8), ("Entrada sem nota emitida", 5)} & t


def test_documentos():
    assert documentos.valido("11222333000181") and documentos.valido("12ABC34501DE35") and documentos.valido("52998224725")
    assert not documentos.valido("12ABC34501DE36") and not documentos.valido("11111111111")


def test_termo_obrigatorio(tmp_path):
    with pytest.raises(L.Erro, match="termo"):
        L.Livro(str(tmp_path / "x.db")).criar_socio("Ana", SENHA, False)


def test_livro_caixa(ana):
    hoje = date.today()
    antes = hoje.replace(day=1) - timedelta(1)
    ana.registrar("entrada", entrada(data=antes.isoformat(), valor=123456))
    ana.registrar("compra", compra(data=antes.isoformat(), valor=3456))
    h = ana.registrar("compra", compra(quem="=1+1", desc="<b>areia</b> & brita"))
    ana.registrar("correcao", {"ref": h, "valor": 4000, "motivo": "desconto"})
    anterior, linhas, final = relatorio.montar(ana.lancamentos(), hoje.year, hoje.month)
    assert (anterior, final) == (120000, 116000) and final == saldo(ana)
    assert [l[8] for l in linhas] == ["50,00", "-10,00"] and h[:12] in linhas[1][2]
    texto = relatorio.em_csv(anterior, linhas, final).decode("utf-8-sig")
    assert ";'=1+1" in texto and "1.200,00" in texto
    assert relatorio.em_pdf(anterior, linhas, final, hoje.year, hoje.month, "A & B", "").startswith(b"%PDF")


CHAVE = "29261211222333000181650010000012341123456780"


def test_chave_da_nota(ana):
    assert documentos.chave_valida(CHAVE) and not documentos.chave_valida(CHAVE[:-1] + "1")
    assert documentos.da_chave(CHAVE) == {"cnpj": "11222333000181", "numero": "1234"}
    lido = {"valores": [5000], "data": "", "cnpj": "", "chave": CHAVE}
    a, b = ana.guardar_foto(b"a"), ana.guardar_foto(b"b")
    ana.registrar("compra", compra(nota=a, lido=lido))
    ana.registrar("compra", compra(nota=b, lido=lido, quem="Outro", cnpj="52998224725"))
    t = {(x["titulo"], x["num"]) for x in conferencia.alertas(ana.lancamentos())}
    assert {("Mesma nota usada duas vezes", 2), ("Fornecedor diferente da nota", 2)} <= t


def itens(*v):
    return [{"id": str(i), "data": d.isoformat(), "valor": c, "texto": t} for i, (d, c, t) in enumerate(v)]


def test_extrato_aponta_o_que_nao_foi_declarado(dupla):
    ana, bia = dupla
    d = date.today() - timedelta(20)
    ana.registrar("entrada", entrada(data=d.isoformat()))
    ana.registrar("compra", compra(data=d.isoformat()))
    ana.registrar("compra", compra(data=d.isoformat(), valor=777))
    ana.registrar("compra", compra(data=d.isoformat(), valor=888, forma="Dinheiro"))
    e = {"banco": "001", "conta": "3456", "inicio": d.isoformat(), "fim": HOJE,
         "itens": itens((d, 100000, "cliente"), (d + timedelta(2), -5000, "loja"), (d, -5000, "loja"), (d, -30000, "saque"))}
    h = ana.registrar("extrato", e)
    with pytest.raises(L.Erro, match="já foi"):
        ana.registrar("extrato", e)
    ana.registrar("extrato", {**e, "itens": e["itens"][:3]})  # período repetido não duplica
    r = extrato.conferir(ana.lancamentos(), ana.do_tipo("extrato"), [])
    assert sorted(m["valor"] for m in r["pendentes"]) == [-30000, -5000]
    assert (r["conferidos"], r["total"], r["semBanco"]) == (2, 4, [3])
    bia.importar(ana.exportar())
    bia.registrar("justificativa", {"ref": h, "item": 3, "motivo": "saque para o caixa"})
    ana.importar(bia.exportar())
    r = extrato.conferir(ana.lancamentos(), ana.do_tipo("extrato"), ana.do_tipo("justificativa"))
    assert [m["valor"] for m in r["pendentes"]] == [-5000] and r["justificados"][0]["motivo"]["socio"] == "Bia"
    assert ana.verificar() == []


def test_ler_ofx():
    e = extrato.ler_ofx(OFX_TESTE)[0]
    assert (e["conta"], e["inicio"], e["fim"]) == ("3456", "2026-01-01", "2026-01-31")
    assert e["itens"] == [{"id": "1", "data": "2026-01-05", "valor": -123456, "texto": "PIX LOJA"}]
    br = OFX_TESTE.replace(b"-1234.56", b"-1.234,56").replace(b"20260105", b"20260105000000[-3:BRT]").replace(b"PIX LOJA", "PADARIA S\u00c3O JO\u00c3O".encode("cp1252"))
    i = extrato.ler_ofx(br)[0]["itens"][0]
    assert (i["valor"], i["data"], i["texto"]) == (-123456, "2026-01-05", "PADARIA SÃO JOÃO")
    for ruim in (b"", b"a;b;c", b"<OFX>", OFX_TESTE.replace(b"-1234.56", b"abc")):
        with pytest.raises(L.Erro):
            extrato.ler_ofx(ruim)


def test_interpreta_nota():
    r = leitor.interpretar(["CNPJ: 11.222.333/0001-81", "Emissão 05/01/2026 10:22", "AREIA 2 x 50,00  100,00",
                            "SUBTOTAL 1.334,56", "Desconto 100,00", "VALOR A PAGAR R$ 1.234,56", "Total de tributos 200,00", "Dinheiro 2.000,00"])
    assert (r["total"], r["data"], r["cnpj"]) == (123456, "2026-01-05", "11222333000181")
    assert leitor.interpretar(["11.222.333/0001-82"])["cnpj"] == ""


@pytest.mark.parametrize("linhas,total,dia", [
    (["Total  R$ 26.12", "Desconto  R$ 6.01", "A pagar  R$ 20.11", "CARTÃO DE CREDITO  R$ 20.11"], 2011, ""),
    (["VALOR TOTAL R$  203,02", "DESCONTO R$  7,00", "VALOR A PAGAR R$  196,02"], 19602, ""),
    (["0,980 KG X 5.49 5.38", "Valor total Rs  25.95", "Cartao 50.00", "Troco 24.05"], 2595, ""),
    (["25/08/26 12:59:15 LJ 00053", "Valor a Pagar R$ 1.076.98"], 107698, "2026-08-25"),
    (["05/07/202419:25", "TOTAL 14.86"], 1486, "2024-07-05"),
    (["28/05/2024, 15:09 Portal", "Data de Emissão 25/04/2024", "VALOR TOTAL DA NOTA 601,92"], 60192, "2024-04-25"),
])
def test_interpreta_como_as_notas_reais(linhas, total, dia):
    r = leitor.interpretar(linhas)
    assert (r["total"], r["data"]) == (total, dia)


def test_nota_torta_e_em_quadros():
    def caixa(x0, x1, y):  # papel inclinado: desce 8 pontos a cada 100
        return [[x0, y + x0 * .08], [x1, y + x1 * .08], [x1, y + 20 + x1 * .08], [x0, y + 20 + x0 * .08]]
    caixas = [caixa(0, 250, 0), caixa(500, 570, 0), caixa(0, 250, 30), caixa(500, 570, 30), caixa(0, 250, 60), caixa(500, 570, 60)]
    textos = ["VALOR TOTAL R$", "177.67", "DESCONTO R$", "5.94", "VALOR A PAGAR R$", "171.73"]
    assert leitor._em_linhas(caixas, textos) == ["VALOR TOTAL R$  177.67", "DESCONTO R$  5.94", "VALOR A PAGAR R$  171.73"]
    caixas, textos = [caixa(0, 200, 0), caixa(300, 500, 0), caixa(0, 90, 30), caixa(300, 400, 30)], ["DATA DA EMISSÃO", "VALOR TOTAL DA NOTA", "05/06/2026", "9.392,00"]
    r = leitor.interpretar(leitor._em_linhas(caixas, textos), list(leitor._pares(caixas, textos)))
    assert (r["total"], r["data"]) == (939200, "2026-06-05")


def test_recusa_foto_invalida():
    with pytest.raises(L.Erro):
        leitor.preparar_foto(b"nada")


def test_arquivo_cifrado_com_o_codigo(tmp_path):
    from app import nuvem as N
    from app.main import Api
    a, b = Api(L.Livro(str(tmp_path / "a.db"))), Api(L.Livro(str(tmp_path / "b.db")))
    a._livro.criar_socio("Ana", SENHA, True)
    assert not a._exportar().startswith(N.CIFRADO)
    codigo = N.novo_codigo("https://exemplo.com", "x@x.com", "senha")
    a._livro._gravar_config("nuvem", codigo)
    bruto = a._exportar()
    assert bruto.startswith(N.CIFRADO) and b._abrir_arquivo(bruto) is None
    assert b._livro.importar(b._abrir_arquivo(bruto, codigo))["confirmar"][0]["nome"] == "Ana"
    with pytest.raises(L.Erro, match="outro caixa"):
        b._abrir_arquivo(bruto, N.novo_codigo("https://exemplo.com", "x@x.com", "senha"))


def test_ficha_de_recuperacao():
    from app import nuvem as N, relatorio
    assert relatorio.ficha("AJ & Cia", N.novo_codigo("p2p://" + "a" * 64, "caixa@aj.local", "s" * 43), ["Ana", "Bia"]).startswith(b"%PDF")


def test_dados_da_empresa_valem_para_os_dois(ana, tmp_path):
    ana.registrar("dados_empresa", {"razao": "AJ LTDA", "cnpj": "11222333000181"})
    b = L.Livro(str(tmp_path / "outro.db"))
    b.importar(ana.exportar(), confirmar=True)
    assert b.dados_empresa() == {"razao": "AJ LTDA", "cnpj": "11222333000181"}
    with pytest.raises(L.Erro):
        ana.registrar("dados_empresa", {"razao": "AJ", "cnpj": "11222333000182"})


def test_saldo_negativo_aparece_primeiro(ana):
    for _ in range(10):
        ana.registrar("compra", compra())
    from app import conferencia
    assert conferencia.alertas(ana.lancamentos())[0]["titulo"] == "Saldo negativo"
