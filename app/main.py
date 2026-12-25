"""Janela do Caixa AJ e ponte entre a tela e o livro-caixa."""
import base64
import glob
import logging
import os
import sys
import tempfile

from . import conferencia, documentos, leitor, relatorio
from .livro import CATEGORIAS, FOTO_MAXIMA, PACOTE_MAXIMO, Erro, Livro

VERSAO = "0.2.0"
WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
EXT = ".ajcaixa"


def pasta_dados():
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "CaixaAJ")


def gravar_arquivo(caminho, dados):
    """Grava em arquivo temporário e troca, para nunca deixar um arquivo pela metade."""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(caminho), suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(dados)
        os.replace(tmp, caminho)
    except BaseException:
        os.unlink(tmp)
        raise


def ler_pacote(caminho):
    if os.path.getsize(caminho) > PACOTE_MAXIMO:
        raise Erro("O arquivo é grande demais.")
    with open(caminho, "rb") as f:
        return f.read()


def ponte(f):
    """Entrega à tela {ok, dados} ou {ok: false, erro}, sem detalhes internos."""
    def chamada(self, *a):
        try:
            return {"ok": True, "dados": f(self, *a)}
        except Erro as e:
            return {"ok": False, "erro": str(e)}
        except Exception:
            logging.exception("falha em %s", f.__name__)
            return {"ok": False, "erro": "Algo deu errado. O lançamento não foi registrado."}
    chamada.__name__ = f.__name__
    return chamada


class Api:
    def __init__(self, livro):
        self._livro = livro
        self._janela = None
        self._leituras = {}
        self._pendente = None

    def _logado(self):
        if not self._livro.eu:
            raise Erro("Entre com a sua senha.")

    @ponte
    def inicio(self):
        s = list(self._livro.socios().values())
        return {"versao": VERSAO, "socios": s, "podeCriar": len(s) < 2, "categorias": CATEGORIAS, "eu": self._livro.eu}

    @ponte
    def criar_socio(self, nome, senha, aceite):
        self._livro.criar_socio(nome, senha, aceite)

    @ponte
    def entrar(self, socio, senha):
        self._livro.entrar(socio, senha)

    @ponte
    def sair(self):
        self._livro.sair()

    @ponte
    def painel(self):
        self._logado()
        l = self._livro.lancamentos()
        soma = lambda t, s=None: sum(x["atual"] for x in l if x["tipo"] == t and (s is None or x["socio_id"] == s))
        return {
            "lancamentos": l, "entrou": soma("entrada"), "saiu": soma("compra"),
            "porSocio": [{**s, "valor": soma("compra", s["id"])} for s in self._livro.socios().values()],
            "alertas": conferencia.alertas(l), "falhas": self._livro.verificar(),
            "incidentes": self._livro.incidentes(), "pasta": self._livro._config("pasta", ""),
            "razao": self._livro._config("razao", ""), "cnpj": documentos.formatar(self._livro._config("cnpj", "")),
        }

    @ponte
    def ler_foto(self, base64_foto):
        self._logado()
        if not isinstance(base64_foto, str) or len(base64_foto) > 40 * 1024 * 1024:
            raise Erro("A foto é grande demais.")
        try:
            bruto = base64.b64decode(base64_foto, validate=True)
        except ValueError:
            raise Erro("Não consegui abrir a foto.") from None
        jpeg = leitor.preparar_foto(bruto)
        if len(jpeg) > FOTO_MAXIMA:
            raise Erro("A foto é grande demais.")
        try:
            lido = leitor.ler_nota(jpeg)
        except Exception:  # a leitura é uma ajuda; sem ela a compra ainda pode ser declarada
            logging.exception("falha ao ler a nota")
            lido = {"total": 0, "valores": [], "data": "", "cnpj": ""}
        import hashlib
        h = hashlib.sha256(jpeg).hexdigest()
        self._leituras = {h: (jpeg, {k: lido[k] for k in ("valores", "data", "cnpj")})}
        return {"nota": h, **lido}

    @ponte
    def registrar(self, tipo, dados):
        self._logado()
        if not isinstance(dados, dict):
            raise Erro("Registro inválido.")
        dados = dict(dados)
        dados.pop("lido", None)
        if tipo == "compra" and dados.get("nota"):
            if dados["nota"] not in self._leituras:
                raise Erro("Escolha a foto da nota de novo.")
            jpeg, dados["lido"] = self._leituras[dados["nota"]]
            from .livro import limpar
            limpar("compra", dados)
            self._livro.guardar_foto(jpeg)
        self._livro.registrar(tipo, dados)
        self._leituras = {}

    @ponte
    def foto(self, h):
        self._logado()
        d = self._livro.foto(h)
        if d is None:
            raise Erro("Foto não encontrada.")
        return "data:image/jpeg;base64," + base64.b64encode(d).decode()

    # ---------- livro-caixa ----------
    def _gerar_livro(self, mes, formato):
        import re
        if not isinstance(mes, str) or not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", mes) or formato not in ("csv", "pdf"):
            raise Erro("Escolha o mês.")
        if self._livro.verificar():
            raise Erro("O histórico está adulterado. O livro-caixa não pode ser gerado.")
        ano, m = int(mes[:4]), int(mes[5:])
        dados = relatorio.montar(self._livro.lancamentos(), ano, m)
        if formato == "csv":
            return relatorio.em_csv(*dados)
        return relatorio.em_pdf(*dados, ano, m, self._livro._config("razao", "") or "AJ Serviços de Construção", self._livro._config("cnpj", ""))

    @ponte
    def livro_caixa(self, mes, formato):
        self._logado()
        import webview
        dados = self._gerar_livro(mes, formato)
        c = self._dialogo(webview.FileDialog.SAVE, save_filename=f"livro-caixa-{mes}.{formato}")
        if not c:
            return False
        try:
            gravar_arquivo(c if c.lower().endswith("." + formato) else f"{c}.{formato}", dados)
        except OSError:
            raise Erro("Não consegui salvar. Feche o arquivo se ele estiver aberto.") from None
        return True

    @ponte
    def dados_empresa(self, razao, cnpj):
        self._logado()
        cnpj = documentos.limpo(str(cnpj))
        if cnpj and not documentos.cnpj_valido(cnpj):
            raise Erro("O CNPJ está incorreto.")
        self._livro._gravar_config("razao", str(razao).strip()[:150])
        self._livro._gravar_config("cnpj", cnpj)

    # ---------- troca com o outro sócio ----------
    def _dialogo(self, tipo, **k):
        r = self._janela.create_file_dialog(tipo, **k)
        return (r if isinstance(r, str) else r[0]) if r else None

    @ponte
    def exportar(self):
        self._logado()
        import webview
        dados = self._livro.exportar()
        c = self._dialogo(webview.FileDialog.SAVE, save_filename="caixa-aj" + EXT)
        if not c:
            return False
        gravar_arquivo(c if c.lower().endswith(EXT) else c + EXT, dados)
        return True

    @ponte
    def importar(self):
        import webview
        c = self._dialogo(webview.FileDialog.OPEN, file_types=(f"Caixa AJ (*{EXT})",))
        if not c:
            return None
        self._pendente = ler_pacote(c)
        return self._livro.importar(self._pendente)

    @ponte
    def confirmar_importacao(self):
        if self._pendente is None:
            raise Erro("Escolha o arquivo de novo.")
        dados, self._pendente = self._pendente, None
        return self._livro.importar(dados, confirmar=True)

    @ponte
    def escolher_pasta(self):
        self._logado()
        import webview
        c = self._dialogo(webview.FileDialog.FOLDER)
        if c:
            self._livro._gravar_config("pasta", c)
        return bool(c)

    @ponte
    def sincronizar(self):
        """Lê e grava na pasta que os sócios compartilham (Drive, OneDrive ou rede)."""
        self._logado()
        pasta = self._livro._config("pasta", "")
        if not pasta:
            return {"novos": 0}
        if not os.path.isdir(pasta):
            raise Erro("A pasta compartilhada não está acessível.")
        meu = os.path.join(pasta, "caixa-" + self._livro._config("corrente:" + self._livro.eu)[:12] + EXT)
        novos, erros = 0, []
        for c in sorted(glob.glob(os.path.join(glob.escape(pasta), "*" + EXT))):
            try:
                bruto = ler_pacote(c)
                r = self._livro.importar(bruto)
                if "confirmar" in r:
                    self._pendente = bruto
                    return {"novos": novos, "confirmar": r["confirmar"]}
                novos += r["novos"]
            except (Erro, OSError) as e:
                erros.append(f"{os.path.basename(c)}: {e if isinstance(e, Erro) else 'não consegui ler o arquivo.'}")
        try:
            gravar_arquivo(meu, self._livro.exportar())
        except OSError:
            raise Erro("Não consegui gravar na pasta compartilhada.") from None
        return {"novos": novos, "erros": erros}


def autoteste(saida):
    """Usado na geração do .exe: confere livro, leitura da nota e janela."""
    import json
    import webview
    from PIL import Image, ImageDraw, ImageFont
    res = {}
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            api = Api(Livro(os.path.join(t, "a.db")))
            assert api.criar_socio("Teste", "senha de teste", True)["ok"]
            img = Image.new("RGB", (900, 500), "white")
            d = ImageDraw.Draw(img)
            fonte = ImageFont.load_default(40)
            for i, s in enumerate(("CNPJ 11.222.333/0001-81", "Data 05/01/2026", "Cimento 1.200,00", "VALOR TOTAL R$ 1.234,56")):
                d.text((40, 40 + i * 100), s, fill="black", font=fonte)
            c = os.path.join(t, "n.png")
            img.save(c)
            with open(c, "rb") as f:
                lido = api.ler_foto(base64.b64encode(f.read()).decode())
            res["lido"] = lido
            assert lido["dados"]["total"] == 123456 and lido["dados"]["data"] == "2026-01-05", lido
            r = api.registrar("compra", {"valor": 123456, "data": "2026-01-05", "quem": "Loja", "obra": "Obra",
                                         "forma": "Pix", "desc": "Cimento", "categoria": "Material", "nota": lido["dados"]["nota"]})
            assert r["ok"], r
            assert not api.painel()["dados"]["falhas"]
            assert api._gerar_livro("2026-01", "pdf").startswith(b"%PDF")
            api.sair()
            j = webview.create_window("autoteste", os.path.join(WEB, "index.html"), js_api=api, hidden=True)
            api._janela = j

            def olhar():
                import time
                try:
                    for _ in range(60):
                        res["tela"] = j.evaluate_js("document.body.dataset.pronto||''")
                        if res["tela"] == "login":
                            break
                        time.sleep(0.5)
                finally:
                    j.destroy()
            webview.start(olhar)
            assert res.get("tela") == "login", res
            api._livro.db.close()
        res["ok"] = True
    except BaseException as e:
        res.update(ok=False, erro=repr(e))
    with open(saida, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)
    return 0 if res["ok"] else 1


def principal():
    if len(sys.argv) == 3 and sys.argv[1] == "--autoteste":
        sys.exit(autoteste(sys.argv[2]))
    import webview
    dados = pasta_dados()
    os.makedirs(dados, exist_ok=True)
    logging.basicConfig(filename=os.path.join(dados, "erros.log"), level=logging.ERROR, encoding="utf-8")
    api = Api(Livro(os.path.join(dados, "caixa.db")))
    api._janela = webview.create_window("Caixa AJ", os.path.join(WEB, "index.html"), js_api=api,
                                        width=1200, height=820, min_size=(420, 600), background_color="#111111")
    webview.start()
