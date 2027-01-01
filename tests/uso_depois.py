"""Continua o uso do CaixaAJ.exe dias depois do roteiro uso_real.py: recupera o mesmo caixa em um
computador novo, confere o bloco do Bitcoin, assina com um certificado no formato ICP-Brasil,
abre PDFs públicos já assinados e usa o programa com a internet caindo.

python tests/uso_depois.py CaixaAJ.exe   (com troca/ e a pasta pdfs/)
"""
import json
import os
import subprocess
import sys
import time
import urllib.request

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
import uso_real as U  # noqa: E402
from uso_real import UM, certo, igual  # noqa: E402


# atos públicos assinados com certificado ICP-Brasil; o do Diário Oficial foi alterado depois da assinatura
G = "https://www.gov.br/iti/pt-br/assuntos/legislacao/"
PDFS = {"resolucao.pdf": G + "resolucoes/resolucoes-old/Resoluo_CGICPBrasil_182Dec10139Etapa3DOC15_assinada.pdf",
        "alterado.pdf": "https://www.gov.br/pf/pt-br/assuntos/licitacoes/2026/sergipe/contratos/contrato-no-09-2026-sr-pf-se/publicacao_no_dou.pdf"}


def baixar():
    import io
    from reportlab.pdfgen.canvas import Canvas
    from test_assinaturas import _carimbar
    os.makedirs("pdfs", exist_ok=True)
    b = io.BytesIO()
    c = Canvas(b)
    c.drawString(50, 700, "Assinado por dois, do jeito do gov.br")
    c.save()
    with open(os.path.join("pdfs", "dois-socios.pdf"), "wb") as f:
        f.write(_carimbar(_carimbar(b.getvalue(), "PAULA EXEMPLO", "Signature1", 50, True), "MARCOS EXEMPLO", "Signature2", 250, False))
    for n, u in PDFS.items():
        for _ in range(4):
            try:
                b = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=60).read()
                open(os.path.join("pdfs", n), "wb").write(b)
                print(n, len(b))
                break
            except OSError as e:
                print(n, e)
                time.sleep(20)


def certificado_icp(caminho):
    """Mesmo formato de um A1 da ICP-Brasil, mas emitido aqui: serve só para o teste."""
    from datetime import datetime
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12
    N = x509.NameOID
    nome = lambda *v: x509.Name([x509.NameAttribute(t, x) for t, x in v])
    ac, k = rsa.generate_private_key(65537, 4096), rsa.generate_private_key(65537, 2048)
    de = nome((N.COUNTRY_NAME, "BR"), (N.ORGANIZATION_NAME, "ICP-Brasil"), (N.ORGANIZATIONAL_UNIT_NAME, "TESTE"), (N.COMMON_NAME, "AC DE TESTE"))
    c = x509.CertificateBuilder().subject_name(nome((N.COUNTRY_NAME, "BR"), (N.ORGANIZATION_NAME, "ICP-Brasil"), (N.COMMON_NAME, "AJ EXEMPLO LTDA:11222333000181"))).issuer_name(de)
    c = c.public_key(k.public_key()).serial_number(7).not_valid_before(datetime(2026, 1, 1)).not_valid_after(datetime(2099, 1, 1)).sign(ac, hashes.SHA256())
    with open(caminho, "wb") as f:
        f.write(pkcs12.serialize_key_and_certificates(b"a", k, c, None, serialization.BestAvailableEncryption("senha é 1".encode())))


def internet(c, ligada):
    """Bloqueia só o programa no firewall, como se o cabo saísse."""
    subprocess.run(["netsh", "advfirewall", "set", "allprofiles", "state", "on"], capture_output=True, check=True)
    subprocess.run(["netsh", "advfirewall", "firewall", "delete", "rule", "name=semrede"], capture_output=True)
    if not ligada:
        subprocess.run(["netsh", "advfirewall", "firewall", "add", "rule", "name=semrede", "dir=out", "action=block", "program=" + c.exe], capture_output=True, check=True)
    time.sleep(2)


def depois(c, troca):
    g, p = c.g, c.passo
    D = lambda n: os.path.join(c.casa, n)
    antes = json.load(open(os.path.join(troca, "dois.json"), encoding="utf-8"))
    p("Recuperar dias depois, só com a ficha", lambda: U.conectar(c, U.codigo_da_ficha(os.path.join(troca, "ficha.pdf")), antes["codigos"]))

    def entra():
        c.entrar(UM)
        c.dentro()
        s = c.saldo()
        c.foto("recuperado-depois")
        h = c.historico()
        for t in ("Andaimes Exemplo", "Depósito Exemplo", "Compra do Marcos", "Compra da Paula"):
            certo(t in h, f"falta {t}")
        certo("Histórico íntegro" in c.texto("#integ"))
        igual(g.locator("#lista [data-f]").count(), 2)
        g.locator("#lista [data-f]").first.click()
        g.wait_for_selector("#df[open]")
        certo(g.evaluate("document.getElementById('df-img').decode().then(()=>document.getElementById('df-img').naturalWidth)") > 300)
        return f"{s}, {g.evaluate('P.lancamentos.length')} lançamentos"
    p("Achar saldo, lançamentos e fotos", entra)

    def bloco():
        c.ir("relatorios")
        g.wait_for_selector("#z-lista [data-z=ver]", timeout=120000)
        c.livre()
        c.foto("bloco")
        t = c.texto("#z-lista")
        g.locator("#z-lista [data-z=ver]").first.click()
        c.aviso("A prova confere", 60)
        return g.evaluate("_avisos.at(-1)") + " | " + t[:500]
    p("Ver a confirmação do Bitcoin e conferir o bloco", bloco)

    def icp():
        certificado_icp(D("a1.pfx"))
        c.ir("relatorios")
        g.locator("#z-lista [data-z=icp]").last.click()
        g.fill("#p-senha", "errada")
        g.click("#fp .pri")
        c.dialogo(D("a1.pfx"))
        c.livre()
        r = c.texto("#p-err")
        certo("senha" in r, r)
        g.fill("#p-senha", "senha é 1")
        g.click("#fp .pri")
        c.dialogo(D("a1.pfx"))
        c.aviso("PDF assinado com o certificado")
        c.livre()
        certo("AJ EXEMPLO LTDA" in c.texto("#z-lista") and "informa ICP-Brasil" in c.texto("#z-lista"), c.texto("#z-lista"))
        c.foto("icp-simulado")
        return r
    p("Assinar com certificado A1 no formato ICP-Brasil (e recusar senha errada)", icp)

    def reais():
        saida = []
        for n in sorted(os.listdir("pdfs")):
            c.ir("relatorios")
            g.locator("#z-lista [data-z=anexo]").last.click()
            c.dialogo(os.path.abspath(os.path.join("pdfs", n)))
            if n == "alterado.pdf":
                c.aviso("alterado depois de assinado", 60)
            else:
                try:
                    c.aviso("PDF assinado anexado", 60)
                except AssertionError:  # o roteiro já rodou antes com este mesmo caixa
                    c.aviso("já está nos relatórios", 1)
            c.livre()
            saida.append(n + ": " + c.texto("#z-lista .rel")[:330])
        certo(saida, "nenhum PDF para testar")
        c.foto("pdf-publico-assinado")
        return " || ".join(saida)
    p("Abrir PDFs públicos com assinatura real", reais)

    def cai():
        c.guardado(240)
        internet(c, False)
        antes = c.saldo()
        c.compra(valor="10,00", quem="Compra sem internet", data="2026-12-28", obra="Pintura da escola", desc="Teste", categoria="Material")
        g.click("#fc .pri")
        c.aviso("Compra declarada")
        c.livre()
        depois = c.saldo()
        certo(depois != antes)
        time.sleep(35)
        c.ir("socios")
        g.click("#n-agora")
        c.aviso("Guardado neste computador", 60)
        c.livre()
        t = c.texto("#n-copia")
        certo(not t.startswith("Todos os"), "disse que guardou na rede sem internet: " + t)
        c.foto("sem-internet")
        return f"{antes} para {depois}. {t}"
    p("Lançar uma compra sem internet", cai)

    def reabre():
        c.fechar()
        c.desligar_computador()
        t = c.abrir()
        c.entrar(UM)
        c.dentro()
        certo("Compra sem internet" in c.historico())
        c.ir("socios")
        c.foto("reaberto-sem-internet")
        return f"Abriu em {t:.0f} s. {c.texto('#n-copia')}"
    p("Desligar o computador e abrir de novo, ainda sem internet", reabre)

    def volta():
        internet(c, True)
        return c.guardado(900)
    p("A internet volta e o que faltava sobe sozinho", volta)


if __name__ == "__main__":
    if sys.argv[1] == "--baixar":
        sys.exit(baixar())
    U.PAPEIS["depois"] = depois
    sys.exit(U.principal("depois", sys.argv[1]))
