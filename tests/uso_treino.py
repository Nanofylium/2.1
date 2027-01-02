"""Faz os guias do treino no CaixaAJ.exe como quem nunca usou: lê cada balão e só mexe onde ele aponta.

python tests/uso_treino.py CaixaAJ.exe
"""
import os
import sys
import time

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
import uso_real as U  # noqa: E402
from uso_real import UM, certo, igual  # noqa: E402

ATIVO = "(()=>{const s=guiaAtual?.getActiveStep(),e=guiaAtual?.getActiveElement();return s&&e?{n:guiaAtual.getActiveIndex(),tipo:s.data.tipo,t:s.popover.title,ex:typeof s.data.ex==='function'?s.data.ex():s.data.ex||''}:null})()"


def seguir(g, foto=None):
    """Segue o guia aberto até o fim. Devolve os títulos dos passos."""
    feitos, fim = [], time.monotonic() + 120
    while True:
        certo(time.monotonic() < fim, f"parou depois de {feitos}")
        if g.is_visible("#g-fim"):
            return feitos
        p = g.evaluate(ATIVO)
        if not p or len(feitos) != p["n"]:
            g.wait_for_timeout(100)
            continue
        g.wait_for_selector(".driver-popover", state="visible")
        certo(p["t"] in g.inner_text(".driver-popover"), p["t"])
        caixa = g.evaluate("(()=>{const r=document.querySelector('.driver-popover').getBoundingClientRect();return [r.left,r.top,innerWidth-r.right,innerHeight-r.bottom]})()")
        certo(min(caixa) >= -1, f"balão fora da tela em {p['t']}: {caixa}")
        if foto:
            foto(p)
        if p["tipo"] == "campo":
            # digita no que o guia deixou em foco, sem procurar o campo
            g.wait_for_function("guiaAtual.getActiveElement().contains(document.activeElement)")
            if p["ex"]:
                tipo = g.evaluate("document.activeElement.type")
                if tipo == "month":
                    g.evaluate("v=>{const e=document.activeElement;e.value=v;e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}))}", p["ex"])
                    g.wait_for_timeout(400)
                else:
                    g.evaluate("document.activeElement.select()")
                    g.keyboard.type(p["ex"])
        feitos.append(p["t"])
        if p["tipo"] == "clique":
            c = g.evaluate("(()=>{const r=guiaAtual.getActiveElement().getBoundingClientRect();return [r.left+r.width/2,r.top+r.height/2]})()")
            g.mouse.click(*c)
        elif p["tipo"] == "campo" and len(feitos) % 2:
            g.keyboard.press("Enter")
        else:
            g.click(".driver-popover-next-btn")


def treino(c):
    g, p = c.g, c.passo

    def abre(botao):
        g.click(botao)
        fim = time.monotonic() + 60
        while True:
            jan = [x for x in c.navegador.contexts[0].pages if x != g and "index.html" in x.url]
            if jan:
                break
            certo(time.monotonic() < fim, "a janela do treino não abriu")
            time.sleep(0.5)
        t = jan[0]
        t.set_default_timeout(15000)
        t.on("pageerror", lambda e: c.erros_js.append("treino: " + str(e)))
        t.wait_for_selector("#faixa-treino:not([hidden])")
        return t

    def sem_conta():
        t = abre("#p-treino")
        t.wait_for_selector("#v-aprender:not([hidden])")
        c.tela_inteira("treino-aberto")
        c.t = t
        return t.inner_text("#g-conta")
    p("Abrir o treino antes de criar a conta", sem_conta)

    guias = c.t.evaluate("TODOS.filter(g=>g.passos).map(g=>g.id)")
    for n, guia in enumerate(guias):
        def um():
            t = c.t
            if not t.is_visible(f"[data-pratica={guia}]"):
                t.click(f"#g-lista [data-g={guia}] summary")
            t.click(f"#g-lista [data-pratica={guia}]")
            passos = seguir(t)
            t.wait_for_timeout(300)
            return f"{len(passos)} passos. {t.inner_text('#g-conta')}"
        p(f"Guia {n + 1}: {guia}", um)

    def fecha():
        c.t.click("#b-sair")
        fim = time.monotonic() + 20
        while len([x for x in c.navegador.contexts[0].pages if "index.html" in x.url]) > 1:
            certo(time.monotonic() < fim, "o treino não fechou")
            time.sleep(0.5)
        certo(c.processo.poll() is None, "fechar o treino fechou o programa")
    p("Fechar só o treino", fecha)

    def conta():
        c.criar(UM, U.SENHAS[UM])
        c.dentro()
        certo(not g.is_visible("#cx-ola"), "ofereceu o treino a quem já praticou")
        igual(c.texto("#saldo"), "R$ 0,00")
        igual(g.evaluate("P.lancamentos.length"), 0)
        c.ir("aprender")
        igual(g.locator("#g-lista .ok-feito").count(), len(guias))
        c.ir("compra")
        g.click("#v-compra .ajuda")
        g.wait_for_selector("#g-lista [data-g=compra][open]")
        c.foto("aprender")
        return "caixa da empresa vazio"
    p("O caixa da empresa não recebeu nada do treino", conta)

    def pelo_guia():
        t = abre("#g-lista [data-pratica=compra]")
        t.wait_for_selector(".driver-popover")
        c.tela_inteira("guia-da-compra")
        c.fechar()  # fecha o caixa com o treino aberto: o programa todo termina
        igual(c.processo.poll() is not None, True)
        sobras = [n for n in os.listdir(os.environ.get("TEMP", "/tmp")) if n.startswith("caixaaj-treino-")]
        igual(sobras, [])
    p("Abrir um guia direto e fechar o programa com o treino aberto", pelo_guia)


if __name__ == "__main__":
    U.PAPEIS["treino"] = treino
    sys.exit(U.principal("treino", sys.argv[1]))
