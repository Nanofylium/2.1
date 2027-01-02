"""Usa o botão Auto do CaixaAJ.exe como um sócio: baixa a IA, entrega duas fotos de manuscritos
inventados, compara o rascunho com o papel, corrige, confirma e confere os relatórios.

python tests/uso_auto.py CaixaAJ.exe
"""
import json
import os
import re
import subprocess
import sys
import time

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
import uso_real as U  # noqa: E402
from uso_real import UM, certo, igual  # noqa: E402

PEQUENO = os.environ.get("PEQUENO")  # outro .exe, sem a IA, para trocar depois do completo
FOTOS = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "manuscritos", n) for n in ("dezembro.jpg", "julho.jpg", "desarrumado.jpg")]
# o que está escrito nas fotos, na ordem de data
PAPEL = [("entrada", "2026-07-03", "2.600,00", "Roberto"), ("compra", "2026-07-05", "318,00", "Tintas Rio"),
         ("compra", "2026-07-16", "74,90", "Ferragem Lima"), ("compra", "2026-07-29", "450,00", "Loca Mais"),
         ("compra", "2026-10-05", "420,00", "Silva"), ("compra", "2026-10-08", "350,00", "Carlos"),
         ("entrada", "2026-10-19", "3.200,00", "Padaria Sol"), ("compra", "2026-10-28", "264,70", "Hidro Casa"),
         ("entrada", "2026-11-03", "7.400,00", "Hotel Mar"), ("compra", "2026-11-12", "489,90", "Loja das Cores"),
         ("compra", "2026-11-21", "150,00", "Posto"),
         ("compra", "2026-12-02", "87,50", "Ferragem Lima"), ("compra", "2026-12-04", "220,00", "João"),
         ("entrada", "2026-12-09", "5.300,00", "Clinica Vida"), ("compra", "2026-12-12", "96,00", "Bar do Zé"),
         ("compra", "2026-12-15", "2.118,40", "Casa do Telhado")]

# caderno em letra de forma: data no alto de cada parte, anotação em duas linhas e saldos do caixa que não fecham por R$ 12,00
CADERNO = [("compra", "2026-09-07", "640,00", "Casa Verde"), ("compra", "2026-09-07", "1.375,00", "Gesseiro Ivo"), ("compra", "2026-09-09", "83,50", "Ferragem Lima"),
           ("entrada", "2026-09-09", "2.900,00", "Mercado Bom"), ("compra", "2026-09-09", "310,00", "Loca Mais")]


def motores():
    return subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace").stdout.lower().count("llama-server.exe")


def espera(c, prazo):
    """Espera o rascunho. Depois de 10 minutos parado o programa pede a senha, e o sócio tem de voltar direto ao Auto."""
    fim, senhas = time.monotonic() + prazo, 0
    while not c.g.locator("#fo:not([hidden]) .lin").count():
        assert time.monotonic() < fim, c.texto("#o-det")
        if c.g.is_visible("#l-senha"):
            c.entrar(UM)
            c.dentro()
            c.g.wait_for_selector("#v-auto:not([hidden])")
            senhas += 1
        time.sleep(2)
    return f"senha pedida {senhas} vez(es)"


def extras(pasta):
    """A folha de dezembro fotografada de novo, o cupom de uma compra dela e um arquivo que não é foto."""
    from PIL import Image, ImageDraw, ImageEnhance, ImageFont
    n = [os.path.join(pasta, x) for x in ("de-novo.jpg", "cupom.jpg", "estragada.jpg")]
    ImageEnhance.Brightness(Image.open(FOTOS[0])).enhance(0.85).rotate(2, expand=True, fillcolor=(60, 50, 45)).save(n[0], quality=85)
    im = Image.new("RGB", (900, 1000), "white")
    for i, l in enumerate(("FERRAGEM LIMA LTDA", "CNPJ 11.222.333/0001-81", "CUPOM FISCAL ELETRONICO", "EMISSAO 02/12/2026 10:32", "1 PARAFUSO 50 UN X 1,75  87,50", "VALOR TOTAL R$ 87,50", "PAGAMENTO PIX")):
        ImageDraw.Draw(im).text((40, 60 + 110 * i), l, fill="black", font=ImageFont.load_default(38))
    im.save(n[1])
    with open(n[2], "w") as f:
        f.write("isto não é uma foto")
    return n


def auto(c, troca):
    g, p = c.g, c.passo

    def conta():
        c.criar(UM, U.SENHAS[UM])
        c.dentro()
    p("Criar a conta", conta)

    def baixa():
        g.click("#b-auto")
        g.wait_for_selector("#o-baixar")
        c.foto("preparar")
        g.click("#o-baixar")
        g.wait_for_timeout(6000)
        c.foto("baixando")
        g.click("#o-para")
        g.wait_for_selector("#o-baixar", timeout=30000)
        ia = os.path.join(c.dados, "ia")
        meio = sum(os.path.getsize(os.path.join(ia, n)) for n in os.listdir(ia))
        certo(meio > 0, "o que já veio foi perdido")
        g.click("#o-baixar")
        g.wait_for_selector("#o-foto", timeout=900000)
        return f"pausado com {meio / 1e6:.0f} MB, no fim {sum(os.path.getsize(os.path.join(ia, n)) for n in os.listdir(ia)) / 1e9:.2f} GB"

    def guarda():
        """A IA veio no .exe: aparece pronta sozinha, com o endereço do download bloqueado."""
        inicio = time.monotonic()
        c.ir("auto")
        g.wait_for_selector("#o-anda:not([hidden]), #o-pede:not([hidden])")
        c.foto("guardando")
        visto = c.texto("#o-anda") if g.is_visible("#o-anda") else ""
        g.wait_for_selector("#o-foto", timeout=600000)
        c.foto("ia-pronta")
        certo("Baixando" not in visto and not g.is_visible("#o-baixar"), visto)
        return f"{time.monotonic() - inicio:.0f} s. {visto}"
    if PEQUENO:
        p("Abrir o .exe completo e achar a IA pronta, sem download", guarda)
    else:
        p("Clicar em Auto, baixar a IA, pausar e continuar", baixa)

    def le():
        antes = c.saldo()
        c.ir("auto")
        inicio = time.monotonic()
        g.set_input_files("#o-fotos", FOTOS + extras(c.casa))
        g.wait_for_selector("#o-anda")
        c.foto("lendo")
        senhas = espera(c, 2600)
        seg = time.monotonic() - inicio
        g.wait_for_timeout(1500)
        g.screenshot(path=os.path.join(c.fotos, "50-rascunho.jpg"), type="jpeg", quality=80, full_page=True)
        c.foto("rascunho")
        igual(motores(), 0)
        igual(c.saldo(), antes)  # o rascunho não mexe no caixa
        c.ir("auto")
        t = c.texto("#o-folhas")
        certo("folha repetida" in t and "nota fiscal" in t and "Não consegui abrir" in t and "Ligada à nota fiscal" in c.texto("#o-linhas"), t)
        return f"{seg:.0f} s para cinco fotos, {senhas}. {t}"
    p("Entregar seis arquivos e receber o rascunho, sem mexer no saldo", le)

    def compara():
        lido = [tuple(l.locator(f"[data-k={k}]").input_value() for k in ("tipo", "data", "valor", "quem")) for l in g.locator("#o-linhas .lin").all()]
        print("PAPEL", " / ".join(g.locator("#o-linhas .lido").all_inner_texts()))
        print("LIDO", json.dumps(lido, ensure_ascii=False))
        print("TEXTO", c.texto("#o-falta"), "|", c.texto("#o-meses"))
        datas = [x[1] for x in lido if x[1]]
        igual(datas, sorted(datas))
        igual(len(lido), len(PAPEL))
        campos = sum(a == b for x, y in zip(lido, PAPEL) for a, b in zip(x, y))
        duvidas = g.locator("#o-linhas .duv").count()
        certo(campos >= 54, f"só {campos} de 64 campos certos")
        return f"{campos} de 64 campos iguais ao papel, {duvidas} destacados"
    p("Comparar com o papel, em ordem de data", compara)

    def corrige():
        g.fill("#o-obra", "Obra de exemplo")
        for l, certos in zip(g.locator("#o-linhas .lin").all(), PAPEL):
            for k, v in zip(("tipo", "data", "valor", "quem"), certos):
                e = l.locator(f"[data-k={k}]")
                if e.input_value() != v:
                    (e.select_option if k == "tipo" else e.fill)(v)
                    e.press("Tab")
            for k in ("desc",):
                e = l.locator(f"[data-k={k}]")
                if e.count() and not e.input_value():
                    e.fill("conforme o papel")
                    e.press("Tab")
        while g.locator("[data-a=tira]:has-text('mesmo')").count():
            g.locator("[data-a=dois]").first.click()
            g.wait_for_timeout(300)
        while g.locator("[data-a=certo]").count():
            g.locator("[data-a=certo]").first.click()
        g.wait_for_timeout(1500)
        t = c.texto("#o-meses")
        certo("07/2026" in t and "12/2026" in t and "1.757,10" in t, t)
        return t
    p("Corrigir e ver o rascunho dos dois relatórios", corrige)

    def reabre():
        c.fechar()
        c.abrir()
        c.entrar(UM)
        c.dentro()
        c.g.click("#b-auto")
        c.g.wait_for_selector("#o-linhas .lin")
        igual(c.g.locator("#o-linhas .lin").count(), len(PAPEL))
    p("Fechar o programa e achar o rascunho no lugar", reabre)
    g = c.g

    def confirma():
        g.click("#fo .pri")
        g.wait_for_selector("#v-relatorios:not([hidden])", timeout=60000)
        g.wait_for_timeout(1500)
        c.foto("relatorios")
        t = c.texto("#v-relatorios")
        certo("07/2026" in t and "12/2026" in t, t[:400])
        s = c.saldo()
        igual(re.sub(r"\s", " ", s), "R$ 13.460,60")
        h = c.historico()
        certo("Histórico íntegro" in c.texto("#integ"))
        certo("Casa do Telhado" in h)
        c.foto("historico")
        return s
    p("Confirmar, com saldo e relatórios certos", confirma)

    def caderno():
        c.ir("auto")
        g.set_input_files("#o-fotos", os.path.join(os.path.dirname(FOTOS[0]), "caderno.jpg"))
        espera(c, 900)
        g.wait_for_timeout(1500)
        g.screenshot(path=os.path.join(c.fotos, "60-caderno.jpg"), type="jpeg", quality=80, full_page=True)
        c.foto("caderno")
        g.evaluate("document.getElementById('o-saldos').scrollIntoView()")
        c.foto("caderno-saldos")
        lido = [tuple(l.locator(f"[data-k={k}]").input_value() for k in ("tipo", "data", "valor", "quem")) for l in g.locator("#o-linhas .lin").all()]
        t = c.texto("#o-saldos")
        print("CADERNO", json.dumps(lido, ensure_ascii=False), "|", t)
        igual([x[:3] for x in lido], [x[:3] for x in CADERNO])
        certo("3.214,80" in t and "3.694,30" in t and "12,00" in t, t)
        return f"{sum(y[3].lower() in x[3].lower() for x, y in zip(lido, CADERNO))} de 5 nomes certos. {t}"
    p("Ler um caderno com saldos e avisar que a conta não fecha", caderno)

    def taxas():
        from app.main import pdf_teste
        e = os.path.join(c.casa, "extrato.pdf")
        linhas = [("15/09/2026", ["Tarifa Avulsa Envio Pix", "14/09/2026"], "- R$ 3,10", "R$ 90,00"), ("10/09/2026", ["Tarifa Avulsa Envio Pix", "09/09/2026"], "- R$ 2,10", "R$ 93,10"),
                  ("09/09/2026", ["Pix Enviado Ferragem", "Lima"], "- R$ 83,50", "R$ 95,20"), ("08/09/2026", ["Tarifa Avulsa Envio Pix", "07/09/2026"], "- R$ 3,40", "R$ 178,70")]
        with open(e, "wb") as f:
            f.write(pdf_teste(linhas))
        g.click("#o-taxas")
        c.dialogo(e)
        c.aviso("2 taxas avulsas no rascunho, R$")
        c.livre()
        igual(g.locator("#o-linhas .lin").count(), len(CADERNO) + 2)
        certo("6,50" in c.texto("#o-saldos"), c.texto("#o-saldos"))  # dos R$ 12,00 que faltavam, 5,50 eram taxas
        g.evaluate("document.querySelectorAll('#o-linhas .lin')[2].scrollIntoView()")
        c.foto("taxas-no-rascunho")
        c.ir("banco")
        g.click("#b-ofx")
        c.dialogo(e)
        c.aviso("4 movimentos importados")
        c.livre()
        t = c.texto("#bk-taxas")
        certo("1 taxa avulsa, R$" in t and "3,10" in t and "2,10" not in t, t)  # as do rascunho não são oferecidas de novo
        c.foto("taxas-no-banco")
        g.click("#bk-taxas [data-t]")
        c.aviso("1 taxa avulsa no relatório de 09/2026")
        c.livre()
        igual(c.texto("#bk-taxas"), "")
        return t
    p("Pôr as taxas do extrato só no relatório da folha", taxas)

    def outra_versao():
        ia = os.path.join(c.dados, "ia")
        antes = {n: os.stat(os.path.join(ia, n)).st_mtime_ns for n in os.listdir(ia) if n.endswith(".gguf")}
        c.fechar()
        c.exe = PEQUENO
        c.abrir()
        c.entrar(UM)
        c.dentro()
        e = c.g.evaluate("window.pywebview.api.auto_estado()")["dados"]
        igual((e["pronta"], e["dentro"], e["etapa"], len(antes)), (True, False, "", 3))
        igual({n: os.stat(os.path.join(ia, n)).st_mtime_ns for n in antes}, antes)
        c.ir("auto")
        certo(not c.g.is_visible("#o-baixar"), "pediu a IA de novo")
        c.foto("outra-versao")
    if PEQUENO:
        p("Trocar o .exe e continuar com a IA que já está no computador", outra_versao)


if __name__ == "__main__":
    U.PAPEIS["auto"] = auto
    sys.exit(U.principal("auto", sys.argv[1]))
