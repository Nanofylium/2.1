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

FOTOS = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "manuscritos", n) for n in ("dezembro.jpg", "julho.jpg")]
# o que está escrito nas fotos, na ordem de data
PAPEL = [("entrada", "2026-07-03", "2.600,00", "Roberto"), ("compra", "2026-07-05", "318,00", "Tintas Rio"),
         ("compra", "2026-07-16", "74,90", "Ferragem Lima"), ("compra", "2026-07-29", "450,00", "Loca Mais"),
         ("compra", "2026-12-02", "87,50", "Ferragem Lima"), ("compra", "2026-12-04", "220,00", "João"),
         ("entrada", "2026-12-09", "5.300,00", "Clinica Vida"), ("compra", "2026-12-12", "96,00", "Bar do Zé"),
         ("compra", "2026-12-15", "2.118,40", "Casa do Telhado")]


def motores():
    return subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace").stdout.lower().count("llama-server.exe")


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
    p("Clicar em Auto, baixar a IA, pausar e continuar", baixa)

    def le():
        antes = c.saldo()
        c.ir("auto")
        inicio = time.monotonic()
        g.set_input_files("#o-fotos", FOTOS)
        g.wait_for_selector("#o-anda")
        c.foto("lendo")
        g.wait_for_selector("#o-linhas .lin", timeout=1500000)
        seg = time.monotonic() - inicio
        g.wait_for_timeout(1500)
        g.screenshot(path=os.path.join(c.fotos, "50-rascunho.jpg"), type="jpeg", quality=80, full_page=True)
        igual(motores(), 0)
        igual(c.saldo(), antes)  # o rascunho não mexe no caixa
        c.ir("auto")
        return f"{seg:.0f} s para duas fotos"
    p("Entregar as fotos e receber o rascunho, sem mexer no saldo", le)

    def compara():
        lido = [tuple(l.locator(f"[data-k={k}]").input_value() for k in ("tipo", "data", "valor", "quem")) for l in g.locator("#o-linhas .lin").all()]
        print("LIDO", json.dumps(lido, ensure_ascii=False))
        print("TEXTO", c.texto("#o-falta"), "|", c.texto("#o-meses"))
        datas = [x[1] for x in lido if x[1]]
        igual(datas, sorted(datas))
        igual(len(lido), len(PAPEL))
        campos = sum(a == b for x, y in zip(lido, PAPEL) for a, b in zip(x, y))
        duvidas = g.locator("#o-linhas .duvida").count()
        certo(campos >= 30, f"só {campos} de 36 campos certos")
        return f"{campos} de 36 campos iguais ao papel, {duvidas} destacados"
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
        igual(re.sub(r"\s", " ", s), "R$ 4.535,20")
        h = c.historico()
        certo("Histórico íntegro" in c.texto("#integ"))
        certo("Casa do Telhado" in h)
        c.foto("historico")
        return s
    p("Confirmar, com saldo e relatórios certos", confirma)


if __name__ == "__main__":
    U.PAPEIS["auto"] = auto
    sys.exit(U.principal("auto", sys.argv[1]))
