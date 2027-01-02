"""Do manuscrito ao relatório, com uma IA de mentira no lugar do modelo."""
import base64
import hashlib
import io
import json
import os
import stat
import struct
import sys
import time
import zipfile
from datetime import date

import pytest
from PIL import Image

from app import embutida
from app import livro as L
from app import manuscrito as M
from app.folhas import em_ordem
from app.main import Api

from .test_caixa import SENHA, entrada, saldo, scrypt_rapido  # noqa: F401

HOJE = date(2027, 1, 1)

FALSA = '''#!%s
import base64, hashlib, json, os, sys, http.server
a = sys.argv
class H(http.server.BaseHTTPRequestHandler):
    def log_message(*a): pass
    def manda(h, d):
        h.send_response(200); h.end_headers(); h.wfile.write(json.dumps(d).encode())
    def do_GET(h): h.manda({})
    def do_POST(h):
        assert h.headers["Authorization"] == "Bearer " + os.environ["LLAMA_API_KEY"]
        u = json.loads(h.rfile.read(int(h.headers["Content-Length"])))["messages"][0]["content"][0]["image_url"]["url"]
        t = open(os.environ["FALSA"], encoding="utf-8").read()
        if "por_foto" in t:
            t = json.dumps(json.loads(t)["por_foto"][hashlib.sha256(base64.b64decode(u.split(",")[1])).hexdigest()], ensure_ascii=False)
        h.manda({"choices": [{"finish_reason": "stop", "message": {"content": t}, "logprobs": {"content": [{"token": c, "logprob": 0} for c in t]}}]})
http.server.HTTPServer(("127.0.0.1", int(a[a.index("--port") + 1])), H).serve_forever()
''' % sys.executable


def linha(**k):
    return {"escrito": "", "data": "", "tipo": "compra", "quem": "", "descricao": "", "obra": "", "categoria": "Material", "forma": "", "valor": "", **k}


LIDO = {"lancamentos": [
    linha(escrito="10/11 tinta Loja das Cores 489,90", data="10/11/2026", quem="Loja das Cores", descricao="tinta", valor="489,90"),
    linha(escrito="03/11 recebi Condomínio Aurora 12.000,00", data="03/11/2026", tipo="entrada", quem="Condomínio Aurora", valor="12.000,00"),
    linha(escrito="08/12 gasolina Posto 150", data="08/12", quem="Posto", descricao="gasolina", categoria="Combustível e transporte", forma="Pix", valor="150")]}


def foto(cor="white", nome="a.jpg"):
    b = io.BytesIO()
    Image.new("RGB", (80, 60), cor).save(b, "JPEG")
    return {"nome": nome, "dados": base64.b64encode(b.getvalue()).decode()}


@pytest.fixture
def api(tmp_path, monkeypatch):
    motor, lido = tmp_path / "motor", tmp_path / "lido.json"
    motor.write_text(FALSA)
    motor.chmod(motor.stat().st_mode | stat.S_IEXEC)
    lido.write_text(json.dumps(LIDO, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(M, "_motor", lambda pasta: str(motor))
    monkeypatch.setenv("FALSA", str(lido))
    monkeypatch.setattr(M, "memoria", lambda: 16 * 10**9)
    dados = os.urandom(3000)
    (tmp_path / "origem").write_bytes(dados)
    arq = {"url": (tmp_path / "origem").as_uri(), "sha256": hashlib.sha256(dados).hexdigest(), "tamanho": 3000}
    monkeypatch.setattr(M, "MODELO", {"nome": "teste", "arquivos": [{"nome": "m.gguf", **arq}, {"nome": "p.gguf", **arq}]})
    monkeypatch.setattr("app.main.pasta_dados", lambda: str(tmp_path))
    a = Api(L.Livro(str(tmp_path / "c.db")))
    a._livro.criar_socio("Ana", SENHA, True)
    return a


def certo(r):
    assert r["ok"], r
    return r["dados"]


def espera(a):
    for _ in range(200):
        e = certo(a.auto_estado())
        if not e["etapa"]:
            return e
        time.sleep(0.05)
    raise AssertionError(e)


def ler(a):
    certo(a.auto_baixar())
    assert espera(a)["pronta"]
    certo(a.auto_ler([foto()]))
    assert espera(a)["erro"] == ""
    return certo(a.auto_rascunho())


@pytest.mark.skipif(os.name == "nt", reason="a IA de mentira é um roteiro com #!")
def test_do_manuscrito_ao_relatorio(api):
    r = ler(api)
    assert [x["data"][5:] for x in r["itens"]] == ["11-03", "11-10", "12-08"]
    assert [x["duvidas"] for x in r["itens"]] == [[], [], ["data"]]  # a última não diz o ano
    assert api._livro.lancamentos() == [] and api._livro.foto(r["folhas"][0]["foto"]) is None  # nada entrou no caixa
    itens = [{**x, "obra": "Reforma"} for x in r["itens"]]
    meses = certo(api.auto_salvar(itens))["meses"]
    assert [(m["mes"], m["entrou"], m["saiu"], m["final"]) for m in meses] == [("2026-11", 1200000, 48990, 1151010), ("2026-12", 0, 15000, 1136010)]
    assert "Confira" in api.auto_gravar(itens, True)["erro"] and api._livro.lancamentos() == []
    itens[2]["duvidas"] = []
    assert certo(api.auto_gravar(itens, True)) == {"gravados": 3, "emitidos": ["2026-11", "2026-12"]}
    l = api._livro.lancamentos()
    assert [x["quem"] for x in sorted(l, key=lambda x: x["data"])] == ["Condomínio Aurora", "Loja das Cores", "Posto"]
    assert all(api._livro.foto(x["manuscrito"]) for x in l) and saldo(api._livro) == 1136010 and api._livro.verificar() == []
    assert len(api._livro.do_tipo("relatorio")) == 2 and certo(api.auto_rascunho()) is None
    # a mesma foto de novo nem é lida; se o sócio insistir, cada linha pergunta se é outra
    certo(api.auto_ler([foto()]))
    (f,) = certo(api.auto_rascunho())["folhas"]
    assert f["estado"] == "usada" and "já está no caixa" in f["aviso"]
    certo(api.auto_folha(f["foto"], "reler"))
    espera(api)
    r = certo(api.auto_rascunho())["itens"]
    assert all("já está no caixa" in x["repetido"] for x in r)
    r = [{**x, "obra": "Reforma", "duvidas": []} for x in r]
    assert "mesmo lançamento" in api.auto_gravar(r, False)["erro"]
    assert certo(api.auto_gravar([{**r[0], "distinto": True}], False))["gravados"] == 1


@pytest.mark.skipif(os.name == "nt", reason="a IA de mentira é um roteiro com #!")
def test_rascunho_pertence_ao_socio_e_grava_tudo_ou_nada(api):
    r = ler(api)
    itens = [{**x, "obra": "Reforma", "duvidas": []} for x in r["itens"]]
    itens[2]["valor"] = 0
    assert "Linha 3" in api.auto_gravar(itens, False)["erro"] and api._livro.lancamentos() == []
    itens[2].update(valor=100, foto="a" * 64)
    assert "manuscrito" in api.auto_gravar(itens, False)["erro"] and api._livro.lancamentos() == []
    certo(api.auto_descartar())
    assert "rascunho" in api.auto_gravar(itens, False)["erro"]


def test_registro_com_manuscrito_chega_ao_outro_socio_com_a_foto(api, tmp_path):
    h = api._livro.guardar_foto(b"papel")
    api._livro.registrar_varios([("entrada", {**entrada(), "manuscrito": h})])
    assert L.anexo(api._livro.lancamentos()[0]) == h
    api.registrar("entrada", {**entrada(), "manuscrito": h})
    assert "manuscrito" not in api._livro.lancamentos()[1]  # só o Auto liga um lançamento a um manuscrito
    with pytest.raises(L.Erro):
        L.limpar("entrada", {**entrada(), "manuscrito": "x"})


def test_download_com_defeito_e_descartado(api, monkeypatch):
    M.MODELO["arquivos"][0]["sha256"] = "0" * 64
    certo(api.auto_baixar())
    e = espera(api)
    assert "defeito" in e["erro"] and not e["pronta"] and os.listdir(api._ia.pasta) == []


def test_ia_dentro_do_exe_e_guardada_sem_internet(api, tmp_path, monkeypatch):
    # um .exe de mentira: cabeçalho, uma seção de 100 bytes na posição 512 e o pacote do PyInstaller no fim
    pe = bytearray(612)
    pe[:2], pe[0x3C:0x40], pe[64:68] = b"MZ", struct.pack("<I", 64), b"PE\0\0"
    struct.pack_into("<H", pe, 70, 1)
    struct.pack_into("<II", pe, 64 + 24 + 16, 100, 512)
    (tmp_path / "pequeno.exe").write_bytes(pe + b"PACOTE")
    os.makedirs(tmp_path / "de")
    for a in M.MODELO["arquivos"]:
        (tmp_path / "de" / a["nome"]).write_bytes((tmp_path / "origem").read_bytes())
        a["url"] = "http://127.0.0.1:9/nada"
    exe = str(tmp_path / "completo.exe")
    embutida.juntar(str(tmp_path / "pequeno.exe"), M.MODELO["arquivos"], str(tmp_path / "de"), exe)
    b = open(exe, "rb").read()
    assert b[:612] == pe and b.endswith(b"PACOTE") and embutida.arquivos(str(tmp_path / "pequeno.exe")) == {}
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "pequeno.exe"))
    api._ia.guardar()
    assert not certo(api.auto_estado())["dentro"] and not api._ia.pronta()
    monkeypatch.setattr(sys, "executable", exe)
    assert certo(api.auto_estado())["dentro"]
    api._ia.guardar()
    e = espera(api)
    assert e["pronta"] and not e["erro"] and sorted(os.listdir(api._ia.pasta)) == ["m.gguf", "p.gguf"]
    antes = os.stat(os.path.join(api._ia.pasta, "m.gguf")).st_mtime_ns
    api._ia.guardar()  # a próxima versão já encontra a IA e não copia de novo
    assert not api._ia.etapa and os.stat(os.path.join(api._ia.pasta, "m.gguf")).st_mtime_ns == antes


@pytest.mark.parametrize("t,v", [("1.345,80", 134580), ("R$ 220", 22000), ("3.200", 320000), ("87.50", 8750), ("1,234.56", 123456), ("12 mil", 1200000), ("", 0), ("1.2.3", 0), ("350,-", 35000)])
def test_centavos(t, v):
    assert M.centavos(t) == v


def test_datas():
    assert M.dia("03/11/2026", HOJE) == ("2026-11-03", True) and M.dia("3-11-26", HOJE) == ("2026-11-03", True)
    assert M.dia("15/12", HOJE) == ("2026-12-15", False)
    assert M.dia("15/12", HOJE, "dezembro 2028") == M.dia("15/12/28", HOJE) == ("2026-12-15", False)  # ano no futuro é leitura errada
    assert M.dia("31/02/2026", HOJE) == M.dia("05/01/2027", HOJE) == M.dia("ontem", HOJE) == ("", False)


def test_duvidas():
    def d(certezas=(), **k):
        return M.rascunho([linha(escrito="05/11 areia Silva 90,00", **{"data": "05/11/2026", "quem": "Silva", "descricao": "areia", "valor": "90,00", **k})], list(certezas), "f", HOJE)[0]["duvidas"]
    assert d() == []
    assert d(valor="80,00") == ["valor"] and d(data="06/11/2026") == ["data"] and d(tipo="incerto") == ["tipo"] and d(quem="") == ["quem"]
    assert d([{"valor": 0.4, "quem": 0.99}]) == ["valor"]
    t = [("{\"lancamentos\":[{\"escrito\": \"a\", \"data\": \"", -1e-9), ("05", -0.01), ("/11", -2.0), ("\", \"valor\": \"", 0), ("9", 0), ("\"}]}", 0)]
    c = M._certezas([{"token": a, "logprob": b} for a, b in t])
    assert len(c) == 1 and c[0]["data"] < 0.2 and c[0]["valor"] == 1


def test_motor_e_aberto_e_refeito(tmp_path, monkeypatch):
    (tmp_path / "app" / "ia").mkdir(parents=True)
    with zipfile.ZipFile(tmp_path / "app" / "ia" / "motor.zip", "w") as z:
        z.writestr("llama-server.exe", b"motor")
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    pasta = tmp_path / "dados"
    (pasta / "motor-antigo").mkdir(parents=True)
    c = M._motor(str(pasta))
    with open(c, "wb") as f:
        f.write(b"trocado")
    assert M._motor(str(pasta)) == c and open(c, "rb").read() == b"motor"
    assert not (pasta / "motor-antigo").exists()


def test_titulo_da_folha_completa_a_data():
    lidos = [linha(escrito="Julho 2026", data="", valor=""), linha(escrito="05/07 tinta 318,00", data="05/07", valor="318,00")]
    (x,) = M.rascunho(lidos, [], "f", HOJE, "julho 2026")
    assert x["data"] == "2026-07-05" and "data" not in x["duvidas"]
    (x,) = M.rascunho(lidos[1:], [], "f", HOJE, "julho 2020")
    assert x["data"] == "2020-07-05" and "data" in x["duvidas"]


def test_folha_desarrumada_usa_o_titulo_de_cada_parte():
    assert M.dia("dia 3", HOJE, "Obra Sol, setembro 2026 ") == ("2026-09-03", True)
    assert M.dia("3 de out", HOJE, "setembro 2026") == ("2026-10-03", True)
    assert M.dia("31 set", HOJE, "2026") == ("", False) and M.dia("7", HOJE, "Obra Sol") == ("", False)
    x, y = M.rascunho([linha(secao="Outubro 2026", escrito="Outubro 2026"), linha(secao="Outubro 2026", escrito="5/10 areia 90,00", data="5/10", valor="90,00"),
                       linha(secao="Setembro 2026", escrito="12 cal 30,00", data="12", valor="30,00")], [], "f", HOJE, "Caixa")
    assert (x["data"], y["data"]) == ("2026-10-05", "2026-09-12") and "data" not in x["duvidas"] + y["duvidas"]
    assert em_ordem([x, y]) == [y, x] and y["escrito"] == "Setembro 2026: 12 cal 30,00"


def test_data_no_alto_da_parte_e_valor_cortado_na_borda():
    a, b, c = M.rascunho([linha(secao="DATA 18-11-26", escrito="DEPOSITO SOL DUAS LATAS VALOR R$ 48,00", quem="Depósito Sol", descricao="latas", valor="R$ 48,00"),
                          linha(secao="DATA 19-11-26", escrito="JOSE R$ 1.00", data="19/11/2026", quem="José", descricao="diária", valor="1.00"),
                          linha(secao="DATA 19-11-26", escrito="ANA 2.650", data="19/11/2026", quem="Ana", descricao="grade", valor="2.650")], [], "f", HOJE)
    assert (a["data"], a["valor"], a["duvidas"]) == ("2026-11-18", 4800, [])
    assert b["duvidas"] == ["valor"] and (c["valor"], c["duvidas"]) == (265000, [])


def test_saldo_repetido_como_compra_sai_do_rascunho():
    x = lambda escrito, valor, data="2026-09-07": {"escrito": escrito, "valor": valor, "data": data}
    compra = [x("07-09-26: TINTA VALOR R$ 10,00", 1000), x("Caixa de ferramenta valor 90,00", 9000), x("Caixa setembro: 05/09 150,00", 15000)]
    itens = [*compra, x("07-09-26: VALOR NO CAIXA DA EMPRESA NA DATA 07-09-26", 321480), x("CAIXA DA EMPRESA NESTA DATA 11-09-2026: VALOR R$ 3.694,30", 369430, "2026-09-11")]
    saldos = [{"data": "2026-09-07", "valor": 321480}]
    assert M.separa_saldos(itens, saldos, 369430) == (compra, [*saldos, {"data": "2026-09-11", "valor": 369430}], 0)
    assert M.separa_saldos(compra, [], 25000) == (compra, [], 25000)
