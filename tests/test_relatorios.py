import base64
import hashlib
import re
import zlib
from datetime import datetime, timedelta, timezone

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

from app import blockchain as B, certificado, livro as L, relatorio
from app.main import Api
from tests.test_caixa import ana, compra, dupla, entrada, scrypt_rapido  # noqa: F401

MES = "2026-01"
_conferir = B.conferir


class Rede:
    """Calendário e site de blocos de mentira, com o formato dos verdadeiros."""
    def __init__(self):
        self.pronto, self.enviados, self.fora = False, [], False

    @staticmethod
    def _atestado(tag, dado):
        return b"\x00" + tag + B._numero(len(dado)) + dado

    def cabecalho(self):
        raiz = hashlib.sha256(self.enviados[-1] + b"tx").digest()
        return b"\x02" + bytes(35) + raiz + (1769000000).to_bytes(4, "little") + bytes(8)

    def __call__(self, url, corpo=None, limite=0):
        if self.fora:
            raise B.SemRede("fora")
        if url.endswith("/digest"):
            if "b.pool" in url:
                raise B.SemRede("um calendário fora do ar não impede")
            self.enviados.append(corpo)
            uri = b"https://alice.btc.calendar.opentimestamps.org"
            return self._atestado(B.PENDENTE, B._numero(len(uri)) + uri)
        if "/timestamp/" in url:
            assert url.startswith("https://alice.btc.calendar.opentimestamps.org/timestamp/")
            if not self.pronto:
                raise B.SemRede("404")
            return b"\xf0\x02tx" + b"\x08" + self._atestado(B.BITCOIN, B._numero(900000))
        cab = self.cabecalho()
        h = hashlib.sha256(hashlib.sha256(cab).digest()).digest()[::-1].hex()
        return (h if "block-height" in url else cab.hex()).encode()


@pytest.fixture
def rede(monkeypatch):
    r = Rede()
    completar, conferir, registrar = B.completar, B.conferir, B.registrar
    monkeypatch.setattr(B, "registrar", lambda d: registrar(d, r))
    monkeypatch.setattr(B, "completar", lambda p: completar(p, r))
    monkeypatch.setattr(B, "conferir", lambda p: conferir(p, r, 0))
    return r


def pfx(emissor="ICP-Brasil", dias=9):
    k = rsa.generate_private_key(65537, 2048)
    n = x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, emissor), x509.NameAttribute(NameOID.COMMON_NAME, "FULANO DE TESTE")])
    h = datetime.now(timezone.utc)
    c = (x509.CertificateBuilder().subject_name(n).issuer_name(n).public_key(k.public_key()).serial_number(5)
         .not_valid_before(h - timedelta(99)).not_valid_after(h + timedelta(dias)).sign(k, hashes.SHA256()))
    return pkcs12.serialize_key_and_certificates(b"a", k, c, None, serialization.BestAvailableEncryption(b"123"))


@pytest.fixture
def apis(dupla):
    ana, bia = dupla
    ana.registrar("entrada", entrada(data=MES + "-10", valor=10000))
    ana.registrar("compra", compra(data=MES + "-11", valor=3000))
    bia.importar(ana.exportar())
    return Api(ana), Api(bia)


def troca(a, b):
    b._livro.importar(a._livro.exportar())
    a._livro.importar(b._livro.exportar())


def ok(r):
    assert r["ok"], r
    return r["dados"]


def lista(api):
    return ok(api.relatorios())["lista"]


def test_sai_sozinho_quando_os_dois_assinam_e_volta_o_comprovante(apis, tmp_path):
    a, b = apis
    selo = ok(a.contas(MES))["selo"]
    assert ok(a.assinar_contas(MES, selo, True, "")) is False and not lista(a)
    troca(a, b)
    assert ok(b.assinar_contas(MES, selo, False, "falta nota")) is True
    r = b._livro.importar(a._livro.exportar())
    r = a._livro.importar(b._livro.exportar())
    assert [x["tipo"] for x in r["recebidos"]] == ["ciencia", "relatorio"] and r["recebidos"][1]["mes"] == MES
    x, = lista(a)
    assert not x["meu"] and x["atual"] and x["copia"] and not x["aberto"]
    a._dialogo = lambda *_, **k: str(tmp_path / "r")
    ok(a.salvar_relatorio(x["hash"]))
    ok(a.salvar_relatorio(x["hash"]))  # salvar de novo não repete o comprovante
    assert (tmp_path / "r.pdf").read_bytes().startswith(b"%PDF")
    troca(a, b)
    y, = lista(b)
    assert [z["socio"] for z in y["aberto"]] == ["Ana"] and y["meu"]
    assert "nada mudou" in b.enviar_relatorio(MES)["erro"]
    b._livro.registrar("compra", compra(data=MES + "-20", valor=1))
    assert not lista(b)[0]["atual"]
    ok(b.enviar_relatorio(MES))
    assert len(lista(b)) == 2 and b._livro.verificar() == [] == a._livro.verificar()


def test_blockchain_do_envio_ate_o_bloco(apis, rede):
    a, b = apis
    ok(a.enviar_relatorio(MES))
    rede.fora = True
    assert ok(a.carimbar()) == 0 and lista(a)[0]["carimbo"] is None
    rede.fora, a._tentou = False, {}
    assert ok(a.carimbar()) == 1
    x = lista(a)[0]
    assert x["carimbo"]["bloco"] == 0 and x["arquivo"] not in [e.hex() for e in rede.enviados]  # o resumo do arquivo não sai
    assert ok(a.carimbar()) == 0
    a._tentou = {}
    assert ok(a.carimbar()) == 0  # o bloco ainda não saiu
    rede.pronto, a._tentou = True, {}
    assert ok(a.carimbar()) == 1 and lista(a)[0]["carimbo"]["bloco"] == 900000
    troca(a, b)
    assert ok(b.conferir_carimbo(x["hash"]))["bloco"] == 900000 and ok(b.carimbar()) == 0
    ok(b.usar_blockchain(False))
    ok(b.enviar_relatorio("2026-02"))
    assert ok(b.carimbar()) == 0


def test_bloco_falso_e_recusado(rede):
    rede.pronto = True
    p = B.completar(B.registrar(b"1" * 32))
    assert B.alturas(p) and B.abrir(p)[0] == b"1" * 32
    with pytest.raises(B.ProvaInvalida):  # cabeçalho sem trabalho de mineração
        _conferir(p, rede)
    for ruim in (b"", p[:-1], p + b"x", p[:65] + b"\xee" + p[66:]):
        with pytest.raises(B.ProvaInvalida):
            B.abrir(ruim)


def test_carimbo_de_outro_arquivo_ou_bloco_inventado(apis, rede):
    a, _ = apis
    ok(a.enviar_relatorio(MES))
    ref = lista(a)[0]["hash"]
    prova = base64.b64encode(B.registrar(b"2" * 32)).decode()
    with pytest.raises(L.Erro, match="outro arquivo"):
        a._livro.registrar("carimbo", {"ref": ref, "prova": prova, "bloco": 0, "quando": ""})
    with pytest.raises(L.Erro, match="inválido"):
        L.limpar("carimbo", {"ref": ref, "prova": prova, "bloco": 5, "quando": "2026-01-01T00:00:00+00:00"})
    for t in ("relatorio", "abertura", "carimbo"):
        assert not a.registrar(t, {"ref": ref})["ok"]


def test_certificado_e_anexo(apis, tmp_path):
    a, b = apis
    ok(a.enviar_relatorio(MES))
    ref = lista(a)[0]["hash"]
    arq = tmp_path / "c.pfx"
    a._dialogo = b._dialogo = lambda *_, **k: str(arq)
    arq.write_bytes(pfx("Outra"))
    assert "ICP-Brasil" in a.assinar_relatorio(ref, "123")["erro"]
    arq.write_bytes(pfx(dias=-1))
    assert "vencido" in a.assinar_relatorio(ref, "123")["erro"]
    arq.write_bytes(pfx())
    assert "senha" in a.assinar_relatorio(ref, "errada")["erro"]
    assert ok(a.assinar_relatorio(ref, "123")) and "já está" not in str(lista(a))
    troca(a, b)
    s = next(x for x in lista(b) if x["origem"] == "certificado")
    assert s["copia"] and s["assinado"][0] | {"quando": ""} == {"nome": "FULANO DE TESTE", "icp": True, "integra": True, "quando": ""}
    # O segundo sócio assina por cima, e as duas assinaturas continuam válidas
    ok(b.assinar_relatorio(s["hash"], "123"))
    assert max(len(x["assinado"]) for x in lista(b)) == 2 and all(q["integra"] for x in lista(b) for q in x["assinado"])
    original = a._relatorio(ref)[1]
    arq.write_bytes(original)
    assert "Não encontrei" in a.anexar_assinado(ref)["erro"]
    fora = certificado.assinar(original, pfx("Gov-Br"), "123", exigir_icp=False)
    ruim = bytearray(fora)
    ruim[200] ^= 1
    arq.write_bytes(bytes(ruim))
    assert not a.anexar_assinado(ref)["ok"]
    arq.write_bytes(fora)
    ok(a.anexar_assinado(ref))
    x = next(x for x in lista(a) if x["origem"] == "anexado")
    assert x["copia"] and x["assinado"][0]["icp"] is False


def _texto(pdf):
    partes = re.findall(rb"stream\r?\n(.*?)endstream", pdf, re.S)
    return b"\n".join(zlib.decompress(base64.a85decode(p.strip().removesuffix(b"~>"))) for p in partes if p.strip().endswith(b"~>")).decode("latin-1")


def test_horario_da_emissao_no_pdf():
    antes = datetime.now(relatorio.BRASILIA).replace(microsecond=0)
    normal, rascunho = (_texto(relatorio.em_pdf(0, [], 0, 2026, 1, "AJ", "", rascunho=r)) for r in (False, True))
    achado = re.findall(r"rio emitido em (\d\d/\d\d/\d{4} \S+ \d\d:\d\d:\d\d) ", normal)
    assert len(achado) == 2  # no alto e no rodapé da folha
    assert antes <= datetime.strptime(re.sub(r" \S+ ", " ", achado[0]), "%d/%m/%Y %H:%M:%S").replace(tzinfo=relatorio.BRASILIA) <= datetime.now(relatorio.BRASILIA)
    assert "Rascunho gerado em" in rascunho and "emitido" not in rascunho


def test_pdf_soma_cada_dia_sem_juntar_as_compras():
    import io
    import pypdfium2
    l = lambda dia, nome, entrada, saida, saldo: [dia, "selo", nome, "", "", "", "Ana", entrada, saida, saldo]
    linhas = [l("05/01/2026", "Cliente", "2.000,00", "", "2.000,00"), l("05/01/2026", "Tinta", "", "1.100,50", "899,50"), l("05/01/2026", "Areia", "", "99,50", "800,00"),
              l("06/01/2026", "Carreto", "", "50,00", "750,00"), l("06/01/2026", "Correção", "", "-10,00", "760,00")]
    texto = lambda *a: "\n".join(p.get_textpage().get_text_range() for p in pypdfium2.PdfDocument(io.BytesIO(relatorio.em_pdf(*a, 2026, 1, "X", "")))).replace("\r", "")
    t = texto(0, linhas, 76000)
    assert all(x in t for x in ("Tinta", "Areia", "Carreto"))
    assert "Total do dia 05/01/2026 2.000,00 1.200,00 800,00" in t and "Total do dia 06/01/2026 40,00 760,00" in t and "Total do mês 2.000,00 1.240,00" in t
    assert "Total" not in texto(0, [], 0)
    assert texto(0, linhas * 30, 0).count("Total do dia") == 60  # passa de uma folha para outra sem erro
