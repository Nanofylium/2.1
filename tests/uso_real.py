"""Usa o CaixaAJ.exe pelas telas, como os sócios, em computadores Windows diferentes.

Roda no GitHub (.github/workflows/uso.yml): python tests/uso_real.py <papel> <CaixaAJ.exe>
Papéis, nesta ordem: socio1, socio2 e, ao mesmo tempo, novo1 e novo2 (computadores novos,
depois de os dois primeiros terem sumido). A pasta troca/ leva só o que os sócios dariam
um ao outro em mãos. Todos os dados são inventados.
"""
import base64
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import traceback

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
SENHAS = {"Marcos Exemplo": "tijolo azul 4821", "Paula Exemplo": "janela verde 7730"}
UM, DOIS = SENHAS
CHAVE = "29261211222333000181650010000012341123456780"


class Computador:
    """Um computador com o .exe aberto e uma pessoa na frente."""
    def __init__(self, exe, casa):
        self.exe, self.casa = exe, casa
        self.fotos, self.passos = os.path.join(casa, "prints"), []
        os.makedirs(self.fotos, exist_ok=True)
        self.dados = os.path.join(os.environ.get("LOCALAPPDATA", casa), "CaixaAJ")

    # ---------- Windows ----------
    def abrir(self):
        # O .exe é o mesmo que os sócios baixam. Quem abre a porta de controle é uma regra do Windows para o navegador embutido.
        for raiz in ("HKLM", "HKCU"):
            subprocess.run(["reg", "add", raiz + r"\SOFTWARE\Policies\Microsoft\Edge\WebView2\AdditionalBrowserArguments", "/v", "*",
                            "/d", "--remote-debugging-port=9222 --remote-allow-origins=*", "/f"], capture_output=True, check=True)
        self.processo = subprocess.Popen([self.exe])
        inicio = time.monotonic()
        while True:
            try:
                self.navegador = self.pw.chromium.connect_over_cdp("http://127.0.0.1:9222")
                self.g = next(p for p in self.navegador.contexts[0].pages if "index.html" in p.url)
                break
            except Exception:
                if time.monotonic() - inicio > 60:
                    self.tela_inteira("nao-abriu")
                    print(subprocess.run(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process | ? {$_.Name -match 'webview|Caixa|pocket'} | % {$_.Name + ' ' + $_.CommandLine}"], capture_output=True, text=True, errors="replace").stdout[:6000])
                    raise
                time.sleep(1)
        self._pronta()
        return time.monotonic() - inicio

    def _pronta(self):
        self.erros_js = []
        self.g.on("pageerror", lambda e: self.erros_js.append(str(e)))
        self.g.set_default_timeout(12000)
        self.vistos = 0
        self.g.evaluate("window._avisos=[];new MutationObserver(()=>_avisos.push(document.getElementById('toast').textContent)).observe(document.getElementById('toast'),{childList:true})")
        self.g.wait_for_function("document.body.dataset.pronto=='login'", timeout=60000)

    def fechar(self):
        """Fecha no X da janela."""
        import win32con
        import win32gui
        self.navegador.close()
        win32gui.PostMessage(win32gui.FindWindow(None, "Caixa AJ"), win32con.WM_CLOSE, 0, 0)
        self.processo.wait(30)

    def desligar_computador(self):
        subprocess.run(["taskkill", "/F", "/T", "/IM", os.path.basename(self.exe)], capture_output=True)
        subprocess.run(["taskkill", "/F", "/IM", "pocketbase.exe"], capture_output=True)
        time.sleep(3)

    def processos(self):
        s = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace").stdout
        return {n: s.lower().count(f'"{n.lower()}"') for n in (os.path.basename(self.exe), "pocketbase.exe")}

    def dialogo(self, caminho):
        """Escreve o caminho na janela Abrir ou Salvar do Windows e confirma."""
        import win32con
        import win32gui
        from pywinauto import Desktop
        nossa = lambda w: (d := win32gui.GetWindow(w.handle, win32con.GW_OWNER)) and win32gui.GetWindowText(d) == "Caixa AJ"  # o GitHub deixa outra janela aberta
        fim = time.monotonic() + 30
        while True:
            jan = [w for w in Desktop(backend="win32").windows(class_name="#32770", visible_only=True) if w.is_enabled() and nossa(w)]
            if jan:
                break
            assert time.monotonic() < fim, "a janela do Windows não abriu"
            time.sleep(0.5)
        from pywinauto.keyboard import send_keys
        time.sleep(2)
        self.tela_inteira("windows-" + re.sub(r"\W", "", os.path.basename(caminho))[:20])
        try:
            win32gui.SetForegroundWindow(jan[0].handle)
        except win32gui.error:
            pass  # já está na frente
        teclas = re.sub(r"([{}()+^%~\[\]])", r"{\1}", caminho)
        if os.path.isdir(caminho):  # vai até a pasta pela barra de endereço e a escolhe
            send_keys("%d", pause=0.1)
            send_keys(teclas + "{ENTER}", with_spaces=True, pause=0.01)
            time.sleep(2)
            win32gui.PostMessage(jan[0].handle, win32con.WM_COMMAND, 1, 0)
        else:  # o cursor já está no nome do arquivo
            send_keys("^a" + teclas + "{ENTER}", with_spaces=True, pause=0.01)
        fim = time.monotonic() + 20
        while win32gui.IsWindow(jan[0].handle) and win32gui.IsWindowVisible(jan[0].handle):
            assert time.monotonic() < fim, "a janela do Windows não fechou"
            time.sleep(0.3)

    def _fechar_dialogos(self):
        import win32con
        import win32gui
        from pywinauto import Desktop
        for w in Desktop(backend="win32").windows(class_name="#32770", visible_only=True):
            win32gui.PostMessage(w.handle, win32con.WM_CLOSE, 0, 0)
        time.sleep(1)

    def tela_inteira(self, nome):
        from PIL import ImageGrab
        ImageGrab.grab().convert("RGB").save(os.path.join(self.fotos, f"{len(os.listdir(self.fotos)):02d}-{nome}.jpg"), quality=70)

    def copiado(self):
        return subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"], capture_output=True, text=True).stdout.strip()

    def colar(self, onde, texto):
        subprocess.run(["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value $env:TEXTO"], env={**os.environ, "TEXTO": texto}, check=True)
        self.g.click(onde)
        self.g.keyboard.press("Control+V")
        assert self.g.input_value(onde).strip() == texto

    # ---------- tela ----------
    def passo(self, nome, f):
        inicio = time.monotonic()
        try:
            nota, certo = f() or "", True
        except Exception as e:
            nota, certo = f"{type(e).__name__}: {str(e)[:600]}", False
            traceback.print_exc()
            try:
                self.tela_inteira("falha")
            except Exception:
                pass
        self.passos.append({"passo": nome, "ok": certo, "nota": str(nota), "segundos": round(time.monotonic() - inicio, 1)})
        print("OK   " if certo else "FALHA", nome, "|", nota, f"({self.passos[-1]['segundos']} s)", flush=True)
        try:  # não deixa um passo atrapalhar o próximo
            if not certo:
                self._fechar_dialogos()
            self.g.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close())")
        except Exception:
            pass

    def livre(self):
        self.g.wait_for_timeout(300)
        self.g.wait_for_function("!document.querySelector('#b-sair').disabled", timeout=60000)
        self.g.wait_for_timeout(200)

    def ir(self, vista):
        self.g.click(f'nav a[href="#{vista}"]')
        self.g.wait_for_selector(f"#v-{vista}:not([hidden])")
        self.g.wait_for_timeout(500)

    def foto(self, nome):
        self.g.screenshot(path=os.path.join(self.fotos, f"{len(os.listdir(self.fotos)):02d}-{nome}.jpg"), type="jpeg", quality=70)

    def texto(self, sel):
        return re.sub(r"\s+", " ", self.g.inner_text(sel)).strip()

    def aviso(self, trecho, espera=20):
        """Espera a mensagem que aparece no canto da tela, mesmo que outra tome o lugar dela logo depois."""
        try:
            self.vistos = self.g.wait_for_function("([t,n])=>{const i=_avisos.findIndex((x,i)=>i>=n&&x.includes(t));return i<0?0:i+1}", arg=[trecho, self.vistos], timeout=espera * 1000).json_value()
        except Exception:
            raise AssertionError(f"não apareceu {trecho!r}. Últimos avisos: {self.g.evaluate('_avisos.slice(-6)')}") from None

    def preencher(self, p, **k):
        for c, v in k.items():
            if c in ("forma", "categoria"):
                self.g.select_option(f"#{p}-{c}", label=v)
            else:
                self.g.fill(f"#{p}-{c}", v)

    def saldo(self):
        self.ir("caixa")
        return self.texto("#saldo")

    def criar(self, nome, senha):
        self.preencher("k", nome=nome, senha=senha, senha2=senha)
        self.g.check("#k-aceite")
        self.g.click("#f-criar .pri")

    def entrar(self, nome, senha=None):
        self.g.select_option("#l-socio", label=nome)
        self.g.fill("#l-senha", senha or SENHAS[nome])
        self.g.click("#f-entrar .pri")

    def dentro(self):
        self.g.wait_for_function("document.body.dataset.pronto=='caixa'", timeout=30000)
        self.livre()

    def entrada(self, **k):
        self.ir("entrada")
        self.preencher("e", **k)
        self.g.click("#fe .pri")

    def compra(self, nota=None, **k):
        self.ir("compra")
        lido = ""
        if nota:
            self.g.click("#c-nota")
            self.dialogo(nota)
            self.g.wait_for_function("!/^(Lendo|Sem a foto)/.test(document.getElementById('c-lido').textContent)", timeout=90000)
            lido = self.texto("#c-lido")
        self.preencher("c", **k)
        return lido

    def historico(self):
        self.ir("historico")
        return self.texto("#lista")

    def guardado(self, espera=180):
        """Espera a tela dizer que tudo está na rede."""
        self.ir("socios")
        fim = time.monotonic() + espera
        while True:
            self.g.click("#n-agora")
            self.livre()
            t = self.texto("#n-copia")
            if t.startswith("Todos os"):
                return f"{t} Levou {espera - (fim - time.monotonic()):.0f} s."
            assert time.monotonic() < fim, t
            time.sleep(3)


def igual(a, b):
    assert a == b, f"esperado {b!r}, veio {a!r}"


def certo(cond, msg="não aconteceu o esperado"):
    assert cond, msg


def recibo(caminho, linhas, chave=None):
    import numpy
    import zxingcpp
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (760, 900), "#f7f5ee")
    d = ImageDraw.Draw(im)
    for i, s in enumerate(linhas):
        d.text((40, 40 + i * 50), s, fill="#222", font=ImageFont.load_default(30))
    if chave:
        qr = zxingcpp.create_barcode("http://exemplo.invalid/qrcode?p=" + chave + "|2|1|1|AA", zxingcpp.BarcodeFormat.QRCode).to_image(scale=6)
        im.paste(Image.fromarray(numpy.array(qr)).convert("RGB"), (230, 60 + 50 * len(linhas)))
    im.rotate(1.5, fillcolor="#777").save(caminho, quality=88)


def extrato(caminho):
    from app.main import OFX_TESTE
    t = lambda dia, v, i, m: f"<STMTTRN><TRNTYPE>OTHER<DTPOSTED>202611{dia}<TRNAMT>{v}<FITID>{i}<MEMO>{m}</STMTTRN>\n"
    o = OFX_TESTE.decode()
    with open(caminho, "w") as f:
        f.write(o[:o.index("<STMTTRN>")].replace("20260101", "20261101").replace("20260131", "20261130")
                + t("03", "38000.00", 1, "TED CONDOMINIO EXEMPLO") + t("06", "-1200.00", 2, "PIX DEPOSITO EXEMPLO")
                + t("14", "-300.00", 3, "SAQUE") + t("16", "-950.00", 4, "PIX MATERIAL ELETRICO") + o[o.index("</BANKTRANLIST>"):])


def certificado(pasta):
    """Certificado comum, fora da ICP-Brasil: o programa tem de recusar no botão de certificado."""
    from datetime import datetime
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12
    k, n = rsa.generate_private_key(65537, 2048), x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "CERTIFICADO DE EXEMPLO")])
    c = x509.CertificateBuilder().subject_name(n).issuer_name(n).public_key(k.public_key()).serial_number(5).not_valid_before(
        datetime(2026, 1, 1)).not_valid_after(datetime(2099, 1, 1)).sign(k, hashes.SHA256())
    pfx = pkcs12.serialize_key_and_certificates(b"a", k, c, None, serialization.BestAvailableEncryption(b"123"))
    with open(os.path.join(pasta, "certificado.pfx"), "wb") as f:
        f.write(pfx)
    return pfx


def contem(caminho, comeco, minimo=500):
    with open(caminho, "rb") as f:
        b = f.read()
    certo(b.startswith(comeco) and len(b) >= minimo, f"arquivo inesperado: {b[:20]!r}, {len(b)} bytes")
    return b


def codigo_da_ficha(caminho):
    """Lê o QR da ficha impressa."""
    import pypdfium2
    import zxingcpp
    im = pypdfium2.PdfDocument(caminho)[0].render(scale=3).to_pil()
    return zxingcpp.read_barcodes(im)[0].text


# ---------- os papéis ----------
def socio1(c, troca):
    g, D = c.g, lambda n: os.path.join(c.casa, n)
    p = c.passo

    def cria():
        g.click("#f-criar .pri")
        c.livre()
        vazio = c.texto("#k-err")
        c.preencher("k", nome=UM, senha="curta", senha2="diferente")
        g.click("#f-criar .pri")
        c.livre()
        igual(c.texto("#k-err"), "As senhas não são iguais.")
        c.preencher("k", senha="curta", senha2="curta")
        g.check("#k-aceite")
        g.click("#f-criar .pri")
        c.livre()
        certo("pelo menos" in c.texto("#k-err"), c.texto("#k-err"))
        c.criar(UM, SENHAS[UM])
        c.foto("criar-acesso")
        c.dentro()
        c.foto("caixa-vazio")
        return "Recusou: " + vazio
    p("Criar o acesso do primeiro sócio (e recusar senha curta ou diferente)", cria)

    def empresa():
        c.ir("livro")
        c.preencher("r", razao="AJ Serviços de Construção LTDA", cnpj="11.222.333/0001-82")
        g.click("#fr button")
        c.livre()
        igual(c.texto("#r2-err"), "O CNPJ está incorreto.")
        g.fill("#r-cnpj", "11.222.333/0001-81")
        g.click("#fr button")
        c.aviso("Dados da empresa salvos")
    p("Salvar os dados da empresa (e recusar CNPJ errado)", empresa)

    def entradas():
        c.entrada(valor="abc", quem="Condomínio Exemplo", data="2026-11-03", obra="Reforma da fachada")
        c.livre()
        certo("Informe um valor" in c.texto("#e-err"), c.texto("#e-err"))
        g.fill("#e-valor", "38.000,00")
        g.fill("#e-data", "2099-01-01")
        g.click("#fe .pri")
        c.livre()
        igual(c.texto("#e-err"), "A data não pode ser no futuro.")
        g.fill("#e-data", "2026-11-03")
        g.fill("#e-doc", "104")
        c.foto("entrada")
        g.click("#fe .pri")
        c.aviso("Entrada registrada")
        c.livre()
        c.entrada(valor="9000", quem="Escola Modelo", data="2026-12-05", obra="Pintura da escola", forma="Transferência", doc="105")
        c.aviso("Entrada registrada")
        c.livre()
        igual(c.saldo(), "R$ 47.000,00")
        return c.texto("#saldo")
    p("Registrar duas entradas com a empresa que pagou (e recusar valor e data errados)", entradas)

    def compra_foto():
        recibo(D("nota.jpg"), ["DEPOSITO EXEMPLO LTDA", "CNPJ 11.222.333/0001-81", "Emissao 06/11/2026", "", "Cimento 20 x 42,00  840,00", "Areia 3 x 120,00  360,00", "", "VALOR TOTAL R$ 1.200,00"], CHAVE)
        lido = c.compra(D("nota.jpg"), quem="Depósito Exemplo", obra="Reforma da fachada", desc="Cimento e areia", categoria="Material")
        c.foto("compra-com-foto")
        igual((g.input_value("#c-valor"), g.input_value("#c-data"), g.input_value("#c-cnpj")), ("1.200,00", "2026-11-06", "11.222.333/0001-81"))
        certo("45.800,00" in c.texto("#c-depois"), c.texto("#c-depois"))
        g.dblclick("#fc .pri")  # clique duplo não pode declarar duas vezes
        c.aviso("Compra declarada")
        c.livre()
        igual(c.saldo(), "R$ 45.800,00")
        return lido
    p("Declarar compra com foto da nota, lida pelo programa, com baixa no saldo (clique duplo conta uma vez)", compra_foto)

    def compra_sem():
        c.compra(valor="800,00", quem="Loja de Tintas Exemplo", data="2026-12-08", obra="Pintura da escola", desc="Tinta", categoria="Material", forma="Cartão de débito")
        g.click("#fc .pri")
        c.aviso("Compra declarada")
        c.livre()
        igual(c.saldo(), "R$ 45.000,00")
        certo("sem nota" in c.texto("#alertas").lower(), "não apontou a compra sem nota")
        c.foto("caixa")
    p("Declarar compra sem foto (fica marcada para conferir)", compra_sem)

    def foto_ruim():
        with open(D("falsa.jpg"), "wb") as f:
            f.write(b"isto nao e uma foto")
        r = c.compra(D("falsa.jpg"), valor="10,00", quem="X", data="2026-12-08", obra="Y", desc="Z")
        g.click("#fc .pri")
        c.livre()
        certo("não foi aceita" in c.texto("#c-err"), c.texto("#c-err"))
        g.evaluate("document.getElementById('fc').reset();limpaNota()")
        return r
    p("Recusar um arquivo que não é foto", foto_ruim)

    def correcao():
        c.ir("historico")
        g.fill("#h-q", "Tintas")
        igual(g.locator("#lista .row").count(), 1)
        g.click("#lista [data-c]")
        c.preencher("d", valor="780,00", motivo="Desconto na loja")
        c.foto("corrigir")
        g.click("#fd .pri")
        c.aviso("Correção registrada")
        c.livre()
        g.fill("#h-q", "")
        certo("Correção do lançamento" in c.texto("#lista") and "R$ 800,00" in c.texto("#lista"), "o original não ficou no histórico")
        g.select_option("#h-t", value="compra")
        igual(g.locator("#lista .row").count(), 2)
        g.select_option("#h-t", value="")
        g.click("#lista [data-f]")
        g.wait_for_selector("#df[open]")
        certo(g.evaluate("document.getElementById('df-img').decode().then(()=>document.getElementById('df-img').naturalWidth)") > 300, "a foto não abriu")
        g.click("#df-x")
        g.click("#b-ver")
        c.aviso("Verificação concluída")
        certo("Histórico íntegro" in c.texto("#integ"))
        c.foto("historico")
        igual(c.saldo(), "R$ 45.020,00")
    p("Corrigir um lançamento, buscar, filtrar, ver a nota e verificar o histórico", correcao)

    def banco():
        extrato(D("extrato.ofx"))
        c.ir("banco")
        g.click("#b-ofx")
        c.dialogo(D("extrato.ofx"))
        c.aviso("4 movimentos importados")
        c.livre()
        r = c.texto("#bk-res")
        certo(r.startswith("2 de 4"), r)
        c.foto("banco")
        g.click("#bk-pend .row:has-text('SAQUE') [data-j]")
        g.fill("#j-motivo", "Saque para o caixa da obra")
        g.click("#fj .pri")
        c.aviso("Justificativa registrada")
        c.livre()
        g.click("#bk-pend .row:has-text('ELETRICO') [data-d]")
        igual((g.input_value("#c-valor"), g.input_value("#c-data")), ("950,00", "2026-11-16"))
        c.preencher("c", quem="Elétrica Exemplo", obra="Reforma da fachada", desc="Fios", categoria="Material")
        g.click("#fc .pri")
        c.aviso("Compra declarada")
        c.livre()
        c.ir("banco")
        fim = c.texto("#bk-res")
        certo("Nada pendente" in fim, fim)
        g.click("#b-ofx")
        c.dialogo(D("extrato.ofx"))
        c.aviso("já foi importado")
        c.livre()
        return r + " Depois: " + fim
    p("Importar o extrato do banco, justificar um saque, declarar o que faltava e recusar extrato repetido", banco)

    def painel():
        c.ir("painel")
        g.locator("#a-grafs canvas, #a-grafs svg").first.wait_for(timeout=40000)
        g.wait_for_timeout(3000)
        c.foto("painel")
        g.locator("#a-grafs").scroll_into_view_if_needed()
        g.evaluate("document.getElementById('a-grafs').scrollIntoView()")
        g.wait_for_timeout(1500)
        c.foto("graficos")
        g.click("#a-explorar")
        g.wait_for_timeout(5000)
        c.foto("montar-graficos")
        certo(g.evaluate("document.querySelector('#de-gw').childElementCount") > 0, "o montador de gráficos ficou vazio")
        g.click("#de-x")
        return c.texto("#a-resumo")
    p("Ver a análise automática, os gráficos e o montador de gráficos", painel)

    def livro():
        c.ir("livro")
        g.fill("#r-mes", "2026-11")
        c.livre()
        g.click("#fl .pri")
        c.dialogo(D("livro.pdf"))
        c.aviso("Livro-caixa salvo")
        c.livre()
        contem(D("livro.pdf"), b"%PDF")
        g.click("#r-csv")
        c.dialogo(D("livro.csv"))
        c.livre()
        t = contem(D("livro.csv"), b"", 100).decode("utf-8-sig")
        certo("Condomínio Exemplo" in t and "38000" in t.replace(".", ""), t[:300])
        c.foto("livro-caixa")
        return c.texto("#t-res")[:200]
    p("Salvar o livro-caixa de novembro em PDF e em planilha", livro)

    def assina():
        c.ir("livro")
        g.fill("#r-mes", time.strftime("%Y-%m"))
        c.livre()
        certo("ainda não terminou" in c.texto("#t-res"), "deixou assinar mês aberto")
        g.fill("#r-mes", "2026-11")
        c.livre()
        g.click("#t-sim")
        c.aviso("Mês assinado")
        c.livre()
        certo("De acordo" in c.texto("#t-res"))
    p("Assinar a prestação de contas de novembro (o mês atual ainda não pode)", assina)

    def liga():
        c.ir("socios")
        g.click("#n-aqui")
        g.wait_for_selector("#n-ligado:not([hidden])", timeout=180000)
        c.livre()
        g.click("#n-copiar")
        c.aviso("Código copiado")
        cod = c.copiado()
        certo(cod.startswith("AJ1."), "o código não foi para a área de transferência")
        with open(os.path.join(troca, "codigo.txt"), "w") as f:
            f.write(cod)
        g.click("#n-ficha")
        c.dialogo(os.path.join(troca, "ficha.pdf"))
        c.aviso("Ficha salva")
        c.livre()
        igual(codigo_da_ficha(os.path.join(troca, "ficha.pdf")), cod)
        t = c.guardado()
        g.locator("#n-estado").scroll_into_view_if_needed()
        c.foto("envio-ligado")
        return t
    p("Ligar o envio automático, copiar o código, salvar a ficha e guardar tudo na rede", liga)

    def relatorio():
        c.ir("relatorios")
        g.fill("#z-mes", "2026-11")
        g.click("#fz .pri")
        c.aviso("Relatório enviado")
        c.livre()
        g.click("#z-lista [data-z=pdf]")
        c.dialogo(D("relatorio.pdf"))
        c.aviso("Relatório salvo")
        c.livre()
        pdf = contem(D("relatorio.pdf"), b"%PDF")
        g.wait_for_selector("#z-lista [data-z=ots]", timeout=90000)
        c.livre()
        g.click("#z-lista [data-z=ots]")
        c.dialogo(D("relatorio.pdf.ots"))
        c.aviso("Prova salva")
        contem(D("relatorio.pdf.ots"), b"\x00OpenTimestamps", 60)
        c.foto("relatorio")
        g.evaluate("document.getElementById('toast').hidden=true")
        return f"PDF de {len(pdf)} bytes. " + c.texto("#z-lista")[:300]
    p("Enviar o relatório de novembro, salvar o PDF e a prova da blockchain", relatorio)

    def assinatura():
        from app import certificado as C
        pfx = certificado(c.casa)
        c.ir("relatorios")
        g.click("#z-lista [data-z=icp]")
        g.fill("#p-senha", "123")
        g.click("#fp .pri")
        c.dialogo(D("certificado.pfx"))
        c.livre()
        r = c.texto("#p-err")
        certo("ICP-Brasil" in r, r)
        g.click("#p-x")
        g.click("#z-lista [data-z=anexo]")
        c.dialogo(D("relatorio.pdf"))
        c.aviso("Não encontrei uma assinatura")
        c.livre()
        with open(D("relatorio.pdf"), "rb") as f:
            assinado = C.assinar(f.read(), pfx, "123", exigir_icp=False)
        with open(D("assinado.pdf"), "wb") as f:
            f.write(assinado)
        g.click("#z-lista [data-z=anexo]")
        c.dialogo(D("assinado.pdf"))
        c.aviso("PDF assinado anexado")
        c.livre()
        certo("CERTIFICADO DE EXEMPLO" in c.texto("#z-lista"))
        c.foto("pdf-assinado")
        return r
    p("Recusar certificado fora da ICP-Brasil e PDF sem assinatura; aceitar PDF assinado", assinatura)

    def pasta():
        os.makedirs(os.path.join(troca, "pasta"), exist_ok=True)
        c.ir("socios")
        g.click("#b-pasta")
        c.dialogo(os.path.join(troca, "pasta"))
        c.livre()
        certo("Em uso" in c.texto("#s-pasta"), c.texto("#s-pasta"))
        nome, = os.listdir(os.path.join(troca, "pasta"))
        b = contem(os.path.join(troca, "pasta", nome), b"")
        certo(b"Exemplo" not in b and not b.startswith(b"PK"), "a cópia da pasta não está cifrada")
        g.click("#b-exp")
        c.dialogo(os.path.join(troca, "caixa.ajcaixa"))
        c.aviso("Arquivo salvo")
        g.click("#b-lic")
        g.wait_for_selector("#dl[open]")
        certo(len(c.texto("#dl-t")) > 5000)
        g.click("#dl-x")
        return f"{len(b)} bytes cifrados"
    p("Gravar a cópia cifrada na pasta compartilhada, salvar o arquivo do caixa e abrir as licenças", pasta)

    def reabre():
        c.guardado()
        antes = c.saldo()
        c.fechar()
        time.sleep(3)
        sobrou = c.processos()
        certo(sobrou["pocketbase.exe"] == 1, f"a troca parou com o programa fechado: {sobrou}")
        t = c.abrir()
        c.entrar(UM, "senha errada 1")
        c.g.wait_for_function("document.getElementById('l-err').textContent=='Senha incorreta.'")
        c.foto("senha-errada")
        c.entrar(UM)
        c.dentro()
        igual(c.saldo(), antes)
        return f"Abriu em {t:.0f} s. {antes}"
    p("Fechar o programa (a troca continua), abrir de novo e recusar senha errada", reabre)
    g = c.g

    def fim():
        t = c.guardado()
        c.ir("socios")
        info = {"saldo": c.saldo(), "codigos": g.evaluate("socios.map(s=>[s.nome,s.codigo])"), "n": g.evaluate("P.lancamentos.length")}
        with open(os.path.join(troca, "um.json"), "w", encoding="utf-8") as f:
            json.dump(info, f)
        return f"{info['saldo']}, {info['n']} lançamentos. {t}"
    p("Conferir que tudo está na rede antes de desligar o computador", fim)


def conectar(c, codigo, esperados):
    """Usa o código em um computador que nunca teve o caixa."""
    g = c.g
    g.click("#p-cod")
    c.colar("#q-codigo", codigo[:-9])
    g.click("#fk .pri")
    c.livre()
    ruim = c.texto("#q-err")
    certo(ruim, "aceitou código cortado")
    g.fill("#q-codigo", "")
    c.colar("#q-codigo", codigo)
    inicio = time.monotonic()
    g.click("#fk .pri")
    g.wait_for_function("document.getElementById('dc').open||document.getElementById('q-err').textContent", timeout=420000)
    certo(g.evaluate("document.getElementById('dc').open"), c.texto("#q-err") if g.evaluate("document.getElementById('dn').open") else "não pediu para confirmar")
    levou = time.monotonic() - inicio
    c.foto("confirmar-socio")
    t = c.texto("#dc-lista")
    for nome, cod in esperados:
        certo(nome in t and cod in t, t)
    g.click("#dc-ok")
    g.wait_for_function("document.querySelectorAll('#l-socio option').length>0", timeout=60000)
    c.livre()
    return f"Achou em {levou:.0f} s. Código cortado: {ruim}"


def socio2(c, troca):
    g, D = c.g, lambda n: os.path.join(c.casa, n)
    p = c.passo
    codigo = open(os.path.join(troca, "codigo.txt")).read()
    um = json.load(open(os.path.join(troca, "um.json"), encoding="utf-8"))

    def arquivo():
        g.click("#p-imp")
        c.dialogo(os.path.join(troca, "caixa.ajcaixa"))
        g.wait_for_selector("#dn[open]")
        c.foto("arquivo-pede-codigo")
        g.click("#q-x")
    p("Arquivo do caixa pede o código para abrir", arquivo)
    p("Usar o código com o computador do outro sócio desligado", lambda: conectar(c, codigo, um["codigos"]))

    def cria():
        g.click("#p-novo")
        c.criar(DOIS, SENHAS[DOIS])
        c.dentro()
        igual(c.saldo(), um["saldo"])
        c.foto("caixa-do-segundo-socio")
        c.ir("socios")
        c.foto("socios")
        return um["saldo"]
    p("Criar o acesso do segundo sócio e ver o mesmo saldo", cria)

    def confere():
        h = c.historico()
        for t in ("Condomínio Exemplo", "Depósito Exemplo", "Correção do lançamento", "Elétrica Exemplo", UM):
            certo(t in h, f"falta {t}")
        igual(g.evaluate("P.lancamentos.length"), um["n"])
        g.click("#lista [data-f]")
        g.wait_for_selector("#df[open]")
        certo(g.evaluate("document.getElementById('df-img').decode().then(()=>document.getElementById('df-img').naturalWidth)") > 300)
        c.foto("nota-do-outro-socio")
        g.click("#df-x")
        c.ir("banco")
        certo("Nada pendente" in c.texto("#bk-res"))
        igual(g.input_value("#r-razao"), "AJ Serviços de Construção LTDA")
    p("Ver todos os lançamentos, a foto da nota e o extrato do outro sócio", confere)

    def relatorio():
        c.ir("relatorios")
        g.wait_for_selector("#z-lista .rel")
        certo(f"Recebido de {UM}" in c.texto("#z-lista"), c.texto("#z-lista"))
        g.locator("#z-lista [data-z=pdf]").last.click()
        c.dialogo(D("recebido.pdf"))
        c.aviso("Relatório salvo")
        c.livre()
        contem(D("recebido.pdf"), b"%PDF")
        certo(f"Aberto por {DOIS}" in c.texto("#z-lista"))
        c.foto("relatorio-recebido")
    p("Abrir o relatório recebido (o outro sócio fica sabendo)", relatorio)

    def lanca():
        recibo(D("nota2.jpg"), ["ANDAIMES EXEMPLO LTDA", "CNPJ 11.444.777/0001-61", "Emissao 10/12/2026", "", "Locacao de andaime  4.300,00", "", "VALOR TOTAL R$ 4.300,00"])
        lido = c.compra(D("nota2.jpg"), quem="Andaimes Exemplo", obra="Reforma da fachada", desc="Andaimes", categoria="Aluguel e equipamentos", doc="77")
        igual(g.input_value("#c-valor"), "4.300,00")
        g.click("#fc .pri")
        c.aviso("Compra declarada")
        c.livre()
        c.entrada(valor="5.000,00", quem="Clínica Modelo", data="2026-12-15", obra="Reforma da recepção", doc="106")
        c.aviso("Entrada registrada")
        c.livre()
        c.compra(valor="60.000,00", quem="Loja Cara", data="2026-12-16", obra="Reforma da recepção", desc="Compra acima do saldo")
        certo("-" in c.texto("#c-depois") or "−" in c.texto("#c-depois"), c.texto("#c-depois"))
        g.click("#fc .pri")
        c.aviso("Compra declarada")
        c.livre()
        c.saldo()
        c.foto("saldo-negativo")
        achou = c.texto("#v-caixa")
        c.ir("historico")
        g.fill("#h-q", "Loja Cara")
        g.click("#lista [data-c]")
        c.preencher("d", valor="0", motivo="Lançado por engano")
        g.click("#fd .pri")
        c.aviso("Correção registrada")
        c.livre()
        g.fill("#h-q", "")
        certo("Saldo negativo" in achou, achou[-700:])
        return lido + " " + c.saldo()
    p("Lançar compra com foto e entrada; avisar de saldo negativo; anular lançamento errado", lanca)

    def assina():
        c.ir("livro")
        g.fill("#r-mes", "2026-11")
        c.livre()
        g.click("#t-nao")
        g.fill("#t-motivo", "Falta a nota da compra de material elétrico")
        g.click("#ft .pri")
        c.livre()
        certo("Com ressalva" in c.texto("#t-res"), c.texto("#t-res"))
        c.foto("prestacao-de-contas")
        return c.texto("#t-res")[-260:]
    p("Assinar a prestação de contas com ressalva", assina)

    def fim():
        t = c.guardado()
        c.foto("tudo-guardado")
        info = {"saldo": c.saldo(), "codigos": g.evaluate("socios.map(s=>[s.nome,s.codigo])"), "n": g.evaluate("P.lancamentos.length")}
        with open(os.path.join(troca, "dois.json"), "w", encoding="utf-8") as f:
            json.dump(info, f)
        return f"{info['saldo']}, {info['n']} lançamentos. {t}"
    p("Guardar tudo na rede antes de desligar", fim)


def novo(c, troca, eu, outro):
    """Os dois computadores antigos sumiram. Este é novo e só tem a ficha e a senha."""
    g = c.g
    p = c.passo
    antes = json.load(open(os.path.join(troca, "dois.json"), encoding="utf-8"))
    p("Recuperar em um computador novo, só com o código da ficha", lambda: conectar(c, codigo_da_ficha(os.path.join(troca, "ficha.pdf")), antes["codigos"]))

    def entra():
        c.entrar(eu)
        c.dentro()
        # o outro computador é recuperado ao mesmo tempo e pode já ter declarado a compra de R$ 100,00 dele
        centavos = lambda t: int("".join(x for x in t if x.isdigit()))
        certo((centavos(antes["saldo"]) - centavos(c.saldo()), g.evaluate("P.lancamentos.length") - antes["n"]) in ((0, 0), (10000, 1)), f"antes {antes['saldo']}, agora {c.saldo()}")
        c.foto("recuperado")
        h = c.historico()
        certo("Andaimes Exemplo" in h and "Depósito Exemplo" in h)
        certo("Histórico íntegro" in c.texto("#integ"))
        fotos = g.locator("#lista [data-f]")
        igual(fotos.count(), 2)
        for i in range(2):
            fotos.nth(i).click()
            g.wait_for_selector("#df[open]")
            certo(g.evaluate("document.getElementById('df-img').decode().then(()=>document.getElementById('df-img').naturalWidth)") > 300)
            g.click("#df-x")
            c.livre()
        return antes["saldo"]
    p("Entrar com a senha de sempre e achar saldo, lançamentos e fotos iguais", entra)

    def relatorio():
        c.ir("relatorios")
        g.locator("#z-lista [data-z=pdf]").last.click()
        c.dialogo(os.path.join(c.casa, "recuperado.pdf"))
        c.aviso("Relatório salvo")
        c.livre()
        contem(os.path.join(c.casa, "recuperado.pdf"), b"%PDF")
        c.ir("livro")
        g.fill("#r-mes", "2026-11")
        c.livre()
        t = c.texto("#t-res")
        certo("De acordo" in t and "Com ressalva" in t, t)
        c.foto("contas-recuperadas")
    p("Entregar o relatório e as assinaturas recuperados", relatorio)

    meu, dele = (("Compra do Marcos", "Compra da Paula") if eu == UM else ("Compra da Paula", "Compra do Marcos"))

    def troca_ao_vivo():
        c.compra(valor="100,00", quem=meu, data="2026-12-20", obra="Pintura da escola", desc="Teste", categoria="Material")
        g.click("#fc .pri")
        c.aviso("Compra declarada")
        c.livre()
        c.ir("caixa")
        inicio = time.monotonic()
        g.wait_for_function("t=>P&&P.lancamentos.some(x=>x.quem===t)", arg=dele, timeout=600000)
        levou = time.monotonic() - inicio
        c.livre()
        c.foto("chegou-sozinho")
        c.ir("socios")
        c.foto("ligado-aos-dois")
        return f"A compra do outro computador apareceu sem clicar em nada. Esperou {levou:.0f} s (inclui o tempo até o outro declarar). {c.texto('#n-estado')}"
    p("Com os dois computadores ligados, receber a compra do outro sozinho", troca_ao_vivo)

    def desinstala():
        c.guardado(240)
        antes = c.saldo()
        c.fechar()
        c.desligar_computador()
        exe = os.path.join(c.casa, "baixado de novo", "CaixaAJ (1).exe")
        os.makedirs(os.path.dirname(exe))
        shutil.move(c.exe, exe)  # apagou o programa e baixou outra vez, em outra pasta
        c.exe = exe
        c.abrir()
        c.entrar(eu)
        c.dentro()
        c.livre()
        igual(c.saldo(), antes)
        return antes
    p("Apagar o .exe, baixar de novo em outra pasta e achar tudo", desinstala)
    g = c.g

    def desliga():
        c.ir("socios")
        g.click("#n-sair")
        c.aviso("Envio automático desligado")
        c.livre()
        time.sleep(3)
        igual(c.processos()["pocketbase.exe"], 0)
        certo(g.is_visible("#n-aqui"))
        g.click("#b-sair")
        g.wait_for_function("document.body.dataset.pronto=='login'")
    p("Desligar o envio automático e sair", desliga)

    def adultera():
        c.fechar()
        db = sqlite3.connect(os.path.join(c.dados, "caixa.db"))
        for (n,) in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall():
            db.execute(f"DROP TRIGGER {n}")
        n = db.execute("UPDATE registros SET corpo=replace(corpo,'\"valor\":430000','\"valor\":30000') WHERE corpo LIKE '%Andaimes%'").rowcount
        db.commit()
        db.close()
        igual(n, 1)
        c.abrir()
        c.entrar(eu)
        c.dentro()
        certo(c.g.is_visible("#faixa-falha"), "não avisou da adulteração")
        c.ir("historico")
        c.foto("adulterado")
        return c.texto("#integ")[:300]
    p("Mexer no arquivo por fora do programa: a tela denuncia", adultera)


PAPEIS = {"socio1": socio1, "socio2": socio2, "novo1": lambda c, t: novo(c, t, UM, DOIS), "novo2": lambda c, t: novo(c, t, DOIS, UM)}


def principal(papel, exe):
    from playwright.sync_api import sync_playwright
    casa, troca = os.path.abspath("casa"), os.path.abspath("troca")
    os.makedirs(casa, exist_ok=True)
    os.makedirs(troca, exist_ok=True)
    c = Computador(os.path.abspath(exe), casa)
    with sync_playwright() as pw:
        c.pw = pw
        c.passo("Abrir o .exe", lambda: f"Apareceu em {c.abrir():.0f} s")
        c.tela_inteira("computador")
        if c.passos[0]["ok"]:
            try:
                PAPEIS[papel](c, troca)
            except Exception:
                traceback.print_exc()
                c.passos.append({"passo": "Terminar o roteiro", "ok": False})
        if getattr(c, "erros_js", None):
            print("ERROS NA TELA", c.erros_js)
        c.desligar_computador()
    for p in ("erros.log", os.path.join("servidor", "erros.log")):
        p = os.path.join(c.dados, p)
        if os.path.exists(p):
            print("==", p, "\n" + open(p, encoding="utf-8", errors="replace").read()[-3000:])
    print("RESULTADO", json.dumps({"papel": papel, "passos": c.passos}, ensure_ascii=False))
    from PIL import Image
    for n in sorted(os.listdir(c.fotos)):  # os prints saem no registro, em texto
        im = Image.open(os.path.join(c.fotos, n))
        im.thumbnail((1200, 1200))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=72)
        print("PRINT", n, base64.b64encode(b.getvalue()).decode())
    return 0 if all(p["ok"] for p in c.passos) else 1


if __name__ == "__main__":
    sys.exit(principal(*sys.argv[1:]))
