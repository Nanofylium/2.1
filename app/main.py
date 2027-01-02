"""Janela do Caixa AJ e ponte entre a tela e o livro-caixa."""
import base64
import glob
import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from datetime import date, datetime

from . import VERSAO, analista, blockchain, certificado, conferencia, documentos, extrato, folhas, leitor, manuscrito, relatorio
from .nuvem import CIFRADO, Nuvem, abrir_codigo, cifrar_pacote, decifrar_pacote, novo_codigo
from .servidor import Servidor
from .livro import CATEGORIAS, FOTO_MAXIMA, PACOTE_MAXIMO, Erro, Livro, limpar
from .relatorio import BRASILIA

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


def _ano_mes(mes):
    if not isinstance(mes, str) or not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", mes):
        raise Erro("Escolha o mês.")
    return int(mes[:4]), int(mes[5:])


def ponte(f):
    """Entrega à tela {ok, dados} ou {ok: false, erro}, sem detalhes internos."""
    def chamada(self, *a):
        try:
            return {"ok": True, "dados": f(self, *a)}
        except Erro as e:
            return {"ok": False, "erro": str(e)}
        except Exception:
            logging.exception("falha em %s", f.__name__)
            return {"ok": False, "erro": "Algo deu errado e a ação não foi concluída. Tente de novo."}
    chamada.__name__ = f.__name__
    return chamada


class Api:
    def __init__(self, livro, servidor=None):
        self._livro = livro
        self._servidor = servidor
        self._nuvem = Nuvem(livro, servidor)
        self._janela = None
        self._leituras = {}
        self._pendente = None
        self._nos_pdfs, self._copias, self._tentou = {}, {}, {}
        self._carimbando = threading.Lock()
        self._ia = manuscrito.IA(pasta_dados())
        self._auto = threading.RLock()
        self._treino, self._abrindo = None, threading.Lock()

    def _logado(self):
        if not self._livro.eu:
            raise Erro("Entre com a sua senha.")

    @ponte
    def inicio(self):
        s = list(self._livro.socios().values())
        return {"versao": VERSAO, "socios": s, "podeCriar": len(s) < 2, "categorias": CATEGORIAS, "eu": self._livro.eu, "treino": False, "guia": ""}

    # ---------- aprender ----------
    # O que já foi praticado fica só neste computador, fora do histórico
    def _feitos(self):
        return json.loads(self._livro._config("guias", "[]"))

    @ponte
    def aprender(self):
        feitos = self._feitos()
        return {"feitos": feitos, "boasvindas": not feitos and not self._livro._config("sem_boasvindas", "")}

    @ponte
    def dispensar_boasvindas(self):
        self._livro._gravar_config("sem_boasvindas", "1")

    def _guia_feito(self, guia):
        feitos = self._feitos()
        if re.fullmatch(r"[a-z]{1,30}", str(guia)) and guia not in feitos:
            self._livro._gravar_config("guias", json.dumps(feitos + [guia]))

    @ponte
    def abrir_treino(self, guia=""):
        """Outra janela, com um caixa inventado. Não precisa de senha: não há nada da empresa nela."""
        import webview
        from .treino import Treino
        guia = str(guia) if re.fullmatch(r"[a-z]{0,30}", str(guia)) else ""
        with self._abrindo:
            if self._treino:
                j = self._treino._janela
                j.restore()
                j.show()
                if guia:
                    j.evaluate_js(f"comecaGuia('{guia}')")
                return
            t = Treino(guia, self._guia_feito, self._feitos)
            t._janela = webview.create_window("Caixa AJ, TREINO", os.path.join(WEB, "index.html"), js_api=t, width=1200, height=820, min_size=(420, 600),
                                              background_color="#111111", maximized=_tela_pequena())
            self._treino = t

            def fechou():
                self._treino = None
                t._encerrar()
            t._janela.events.closed += fechou

    def _fechar_treino(self):
        if self._treino:
            threading.Thread(target=self._treino._janela.destroy, daemon=True).start()

    @ponte
    def licencas(self):
        try:
            with open(os.path.join(WEB, "licencas.txt"), encoding="utf-8") as f:
                return f.read()
        except OSError:
            raise Erro("A lista de licenças só existe no .exe gerado.") from None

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
        extratos = self._livro.do_tipo("extrato")
        banco = extrato.conferir(l, extratos, self._livro.do_tipo("justificativa")) if extratos else None
        soma = lambda t, s=None: sum(x["atual"] for x in l if x["tipo"] == t and (s is None or x["socio_id"] == s))
        return {
            "lancamentos": l, "entrou": soma("entrada"), "saiu": soma("compra"),
            "porSocio": [{**s, "valor": soma("compra", s["id"])} for s in self._livro.socios().values()],
            "alertas": conferencia.alertas(l, banco), "banco": banco, "analise": analista.analisar(l),
            "extratos": [{k: e[k] for k in ("banco", "conta", "inicio", "fim", "socio", "em")} for e in extratos], "falhas": self._livro.verificar(),
            "incidentes": self._livro.incidentes(), "pasta": self._livro._config("pasta", ""), "nuvem": bool(self._nuvem.codigo()),
            "servidor": self._situacao(), "taxas": self._taxas_livres(banco["pendentes"]) if banco else [],
            "ficha": bool(self._livro._config("ficha", "")), "razao": self._livro.dados_empresa()["razao"], "cnpj": documentos.formatar(self._livro.dados_empresa()["cnpj"]),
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
            chave = leitor.ler_chave(bruto)
        except Exception:
            logging.exception("falha ao ler o código da nota")
            chave = ""
        lido = self._ler_nota(jpeg, chave)
        h = hashlib.sha256(jpeg).hexdigest()
        self._leituras = {h: (jpeg, {k: lido[k] for k in ("valores", "data", "cnpj", "chave")})}
        return {"nota": h, **lido}

    def _ler_nota(self, jpeg, chave):
        try:
            lido = leitor.ler_nota(jpeg)
        except Exception:  # a leitura é uma ajuda; sem ela a compra ainda pode ser declarada
            logging.exception("falha ao ler a nota")
            lido = {"total": 0, "valores": [], "data": "", "cnpj": ""}
        lido.update(chave=chave, numero="")
        if lido["chave"]:
            da_nota = documentos.da_chave(lido["chave"])
            lido["numero"] = da_nota["numero"]
            lido["cnpj"] = da_nota["cnpj"] or lido["cnpj"]
        return lido

    @ponte
    def registrar(self, tipo, dados):
        self._logado()
        if not isinstance(dados, dict) or tipo not in ("entrada", "compra", "correcao", "justificativa"):
            raise Erro("Registro inválido.")
        dados = dict(dados)
        dados.pop("lido", None)
        dados.pop("manuscrito", None)
        dados.pop("tarifa", None)
        if tipo == "compra" and dados.get("nota"):
            if dados["nota"] not in self._leituras:
                raise Erro("Escolha a foto da nota de novo.")
            jpeg, dados["lido"] = self._leituras[dados["nota"]]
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

    # ---------- Auto: do manuscrito ao relatório ----------
    # O rascunho fica só neste computador até o sócio confirmar, e sobrevive a fechar o programa.
    # As fotos ficam à parte, para cada correção não regravar todas.
    def _rascunho(self, eu=None):
        return json.loads(self._livro._config("auto_" + (eu or self._livro.eu), "null"))

    def _guardar_rascunho(self, r, eu=None):
        eu = eu or self._livro.eu
        if r and not r["folhas"] and not r["itens"]:
            r = None
        self._livro._gravar_config("auto_" + eu, json.dumps(r))
        usadas = {f"autofoto_{eu}_{f['foto']}" for f in r["folhas"]} if r else set()
        for (c,) in self._livro.db.execute("SELECT chave FROM config WHERE chave GLOB ?", (f"autofoto_{eu}_*",)):
            if c not in usadas:
                self._livro.db.execute("DELETE FROM config WHERE chave=?", (c,))

    def _foto_do_rascunho(self, h, eu=None):
        # fora do histórico: a foto só entra nele, para sempre, se o sócio confirmar
        f = self._livro._config(f"autofoto_{eu or self._livro.eu}_{h}")
        if not f:
            raise Erro("Foto não encontrada.")
        return base64.b64decode(f)

    def _pedido(self, r):
        """O que a tela precisa do rascunho."""
        return {"folhas": [{k: f.get(k, "") for k in ("foto", "nome", "estado", "aviso", "titulo")} for f in r["folhas"]], "obra": r["obra"],
                "itens": folhas.repetidos(r, self._livro.lancamentos()), "totais": folhas.totais(r), **self._saldos(r)}

    def _saldos(self, r):
        return {"saldos": folhas.saldos(r), "inicial": folhas.saldo_inicial(r, self._livro.lancamentos())}

    @ponte
    def auto_estado(self):
        self._logado()
        return self._ia.estado()

    @ponte
    def auto_rascunho(self):
        self._logado()
        r = self._rascunho()
        return r and self._pedido(r)

    @ponte
    def auto_foto(self, h):
        self._logado()
        return "data:image/jpeg;base64," + base64.b64encode(self._foto_do_rascunho(h)).decode()

    @ponte
    def auto_baixar(self):
        self._logado()
        self._ia.baixar()

    @ponte
    def auto_cancelar(self):
        self._ia.cancelar()

    @ponte
    def auto_ler(self, fotos):
        """Acrescenta fotos ao rascunho, que pode já ter outras, e começa a ler. Foto com problema não impede as demais."""
        self._logado()
        if not isinstance(fotos, list) or not fotos or not all(isinstance(f, dict) for f in fotos):
            raise Erro("Escolha uma foto.")
        if self._ia.estado()["etapa"]:
            raise Erro("A IA já está trabalhando. Espere terminar.")
        with self._auto:
            r = self._rascunho() or {"folhas": [], "itens": [], "obra": ""}
            if len(r["folhas"]) + len(fotos) > 30:
                raise Erro("Cabem até 30 fotos em um rascunho. Confirme este e comece outro.")
            gravadas = {x[k]: x["num"] for x in self._livro.lancamentos() for k in ("manuscrito", "nota") if x.get(k)}
            ignoradas = 0
            for f in fotos:
                nova = {"foto": "", "nome": str(f.get("nome") or "")[:80], "estado": "fila", "aviso": ""}
                try:
                    if not isinstance(f.get("dados"), str) or len(f["dados"]) > 40 * 1024 * 1024:
                        raise Erro("A foto é grande demais.")
                    bruto = base64.b64decode(f["dados"], validate=True)
                    jpeg = leitor.preparar_foto(bruto)
                    if len(jpeg) > FOTO_MAXIMA:
                        raise Erro("A foto é grande demais.")
                except (Erro, ValueError) as e:
                    nova.update(foto="ruim-" + hashlib.sha256(nova["nome"].encode()).hexdigest()[:16], estado="ruim", aviso=str(e) if isinstance(e, Erro) else "Não consegui abrir a foto.")
                    if not folhas.folha(r, nova["foto"]):
                        r["folhas"].append(nova)
                    continue
                nova["foto"] = hashlib.sha256(jpeg).hexdigest()
                if folhas.folha(r, nova["foto"]):
                    ignoradas += 1
                    continue
                if nova["foto"] in gravadas:
                    nova.update(estado="usada", aviso=f"Esta foto já está no caixa, no lançamento {gravadas[nova['foto']]}. Não li de novo.")
                try:
                    nova["chave"] = leitor.ler_chave(bruto)  # só nota fiscal tem
                except Exception:
                    logging.exception("falha ao procurar o código da nota")
                self._livro._gravar_config(f"autofoto_{self._livro.eu}_{nova['foto']}", base64.b64encode(jpeg).decode())
                r["folhas"].append(nova)
            self._guardar_rascunho(r)
        self._ler_fila()
        return ignoradas

    def _ler_fila(self):
        eu, r = self._livro.eu, self._rascunho()
        fila = []
        for f in r["folhas"] if r else ():
            if f["estado"] == "fila" and f.get("chave"):
                self._nota_no_rascunho(f["foto"], eu)
            elif f["estado"] == "fila":
                fila.append((f["foto"], self._foto_do_rascunho(f["foto"])))

        def pronto(h, lido, erro):
            if lido and lido["folha"] == "nota" and self._nota_no_rascunho(h, eu, not lido["itens"]):
                return
            with self._auto:
                r = self._rascunho(eu)
                if not r or not folhas.folha(r, h):
                    return  # o sócio descartou enquanto a IA lia
                if erro:
                    folhas.folha(r, h).update(estado="ruim", aviso=erro)
                else:
                    folhas.acrescentar(r, h, {**lido, "escura": leitor.escura(self._foto_do_rascunho(h, eu))})
                    self._por_tarifas(r, self._livro.do_tipo("extrato"), de_novo=False)
                self._guardar_rascunho(r, eu)
        if fila:
            self._ia.ler(fila, pronto)

    def _nota_no_rascunho(self, h, eu, sempre=True):
        """A nota impressa é lida pelo leitor de notas, que também usa o QR code. Devolve se era mesmo uma nota."""
        jpeg = self._foto_do_rascunho(h, eu)
        with self._auto:
            r = self._rascunho(eu)
            if not r or not folhas.folha(r, h):
                return True
            lido = self._ler_nota(jpeg, folhas.folha(r, h).get("chave", ""))
            if not sempre and not (lido["total"] and lido["cnpj"]):
                return False
            folhas.acrescentar_nota(r, h, lido)
            self._guardar_rascunho(r, eu)
            return True

    def _por_tarifas(self, r, extratos, de_novo=True):
        taxas = {t["codigo"]: t for e in extratos for t in extrato.tarifas(e)}
        # conta como usada também a taxa que o sócio lançou à mão, sem o extrato
        usadas = set(taxas) - {m["tarifa"] for m in extrato.conferir(self._livro.lancamentos(), [{"hash": "", **e} for e in extratos], [])["pendentes"]}
        return folhas.por_tarifas(r, taxas.values(), usadas, {c["mes"] for c in self._livro.do_tipo("ciencia")}, de_novo)

    @ponte
    def auto_taxas(self):
        """Lê um extrato e põe no rascunho só as taxas do período da folha. O extrato em si não é gravado."""
        self._logado()
        contas = self._abrir_extrato()
        if contas is None:
            return None
        with self._auto:
            r = self._rascunho()
            if not r or not folhas.periodo(r)[0]:
                raise Erro("Leia a folha antes: as taxas entram pelas datas dela.")
            conta = self._por_tarifas(r, contas)
            self._guardar_rascunho(r)
        return {**conta, "achadas": sum(len(extrato.tarifas(e)) for e in contas)}

    @ponte
    def auto_continuar(self):
        """Lê o que ficou na fila quando o programa foi fechado ou a leitura, cancelada."""
        self._logado()
        self._ler_fila()

    @ponte
    def auto_folha(self, h, acao):
        """O que o sócio decide sobre uma foto: tirar, girar, ler de novo ou contar separada."""
        self._logado()
        if self._ia.estado()["etapa"]:
            raise Erro("Espere a IA terminar.")
        with self._auto:
            r = self._rascunho()
            f = r and folhas.folha(r, h)
            if not f:
                raise Erro("Foto não encontrada.")
            if acao == "tirar":
                r = folhas.tirar(r, h)
            elif acao == "separar":
                folhas.separar(r, h)
            elif acao in ("reler", "girar") and f["estado"] in ("ruim", "usada") and not h.startswith("ruim-"):
                if acao == "girar":
                    jpeg = leitor.girar(self._foto_do_rascunho(h))
                    f["foto"] = hashlib.sha256(jpeg).hexdigest()
                    self._livro._gravar_config(f"autofoto_{self._livro.eu}_{f['foto']}", base64.b64encode(jpeg).decode())
                f.update(estado="fila", aviso="")
            else:
                raise Erro("Ação inválida.")
            self._guardar_rascunho(r)
        if acao in ("reler", "girar"):
            self._ler_fila()

    def _itens(self, itens, conferir=True):
        """Linhas do rascunho no formato dos registros do caixa."""
        r, saida = self._rascunho(), []
        if not r:
            raise Erro("Não há rascunho para conferir.")
        fotos = {f["foto"] for f in r["folhas"]}
        if conferir and any(f["estado"] == "fila" for f in r["folhas"]):
            raise Erro("Ainda há foto para ler. Continue a leitura ou tire a foto.")
        if not isinstance(itens, list) or not 1 <= len(itens) <= 500 or not all(isinstance(x, dict) for x in itens):
            raise Erro("O rascunho está vazio.")
        if conferir:
            try:
                itens = folhas.repetidos({**r, "itens": [dict(x) for x in itens]}, self._livro.lancamentos())
            except (KeyError, TypeError):
                raise Erro("Rascunho inválido.") from None
        for n, x in enumerate(itens, 1):
            tipo = x.get("tipo")
            d = {k: x.get(k) for k in ("valor", "data", "quem", "obra", "forma", "categoria", "desc")}
            d.update({k: x[k] for k in ("doc", "cnpj", "tarifa") if x.get(k)})
            try:
                if tipo not in ("entrada", "compra"):
                    raise Erro("Escolha entrada ou compra.")
                if conferir and x.get("duvidas"):
                    raise Erro("Confira os campos destacados.")
                if conferir and x.get("repetido"):
                    raise Erro("Diga se é o mesmo lançamento ou outro.")
                if x.get("foto") not in ("", None, *fotos) or x.get("nota") not in ("", None, *fotos):
                    raise Erro("Foto do manuscrito inválida.")
                if tipo == "compra" and x.get("nota"):  # com a nota, ela é o documento da compra
                    d.update(nota=x["nota"], lido=x.get("lido"))
                else:
                    d["manuscrito"] = x.get("foto") or ""
                d = limpar(tipo, d)
                if d["data"] > date.today().isoformat():
                    raise Erro("A data não pode ser no futuro.")
            except Erro as e:
                raise Erro(f"Linha {n}: {e}") from None
            saida.append((tipo, d))
        return sorted(saida, key=lambda t: t[1]["data"])

    def _com_rascunho(self, itens):
        """Os lançamentos do caixa mais os do rascunho, como ficariam depois de gravar."""
        l, agora = self._livro.lancamentos(), datetime.now(BRASILIA).isoformat()
        nome = self._livro.socios()[self._livro.eu]["nome"]
        return l + [{**d, "tipo": tipo, "hash": "rascunho".ljust(12), "em": agora, "socio_id": self._livro.eu, "socio": nome, "num": len(l) + n, "atual": d["valor"]}
                    for n, (tipo, d) in enumerate(itens, 1)]

    @ponte
    def auto_salvar(self, itens, obra=""):
        """Guarda as correções do sócio no rascunho e devolve o relatório de cada mês como ficaria."""
        self._logado()
        with self._auto:
            r = self._rascunho()
            if not r or not isinstance(itens, list) or len(itens) > 500 or len(json.dumps(itens)) > 2_000_000:
                raise Erro("Não há rascunho para conferir.")
            r.update(itens=itens, obra=str(obra)[:200])
            try:
                avisos = {"repetidos": [x["repetido"] for x in folhas.repetidos(r, self._livro.lancamentos())], "totais": folhas.totais(r), **self._saldos(r)}
            except (KeyError, TypeError, AttributeError):
                raise Erro("Rascunho inválido.") from None
            self._guardar_rascunho(r)
        bons = []
        for x in itens:
            try:
                bons += self._itens([{**x, "quem": x.get("quem") or "?", "obra": x.get("obra") or "?", "desc": x.get("desc") or "?"}], conferir=False)
            except (Erro, AttributeError):
                continue
        meses = []
        for mes in sorted({d["data"][:7] for _, d in bons}):
            f = relatorio.fechar(self._com_rascunho(bons), *_ano_mes(mes))
            meses.append({"mes": mes, "encerrado": mes < date.today().isoformat()[:7], "novos": sum(d["data"][:7] == mes for _, d in bons),
                          **{k: f[k] for k in ("anterior", "entrou", "saiu", "final")}})
        return {"meses": meses, "fora": len(itens) - len(bons), **avisos}

    @ponte
    def auto_pdf(self, mes, itens):
        """Salva o rascunho do relatório em PDF, para conferir antes de gravar."""
        self._logado()
        import webview
        ano, m = _ano_mes(mes)
        dados = relatorio.montar(self._com_rascunho(self._itens(itens, conferir=False)), ano, m)
        e = self._livro.dados_empresa()
        pdf = relatorio.em_pdf(*dados, ano, m, e["razao"] or "AJ Serviços de Construção", e["cnpj"], [], ["RASCUNHO. As linhas com o selo \"rascunho\" foram lidas de um manuscrito e ainda não estão no caixa.",
                                                     *filter(None, [folhas.saldos({**(self._rascunho() or {"folhas": []}), "itens": itens})])], rascunho=True)
        c = self._dialogo(webview.FileDialog.SAVE, save_filename=f"rascunho-{mes}.pdf")
        if not c:
            return False
        try:
            gravar_arquivo(c if c.lower().endswith(".pdf") else c + ".pdf", pdf)
        except OSError:
            raise Erro("Não consegui salvar. Feche o arquivo se ele estiver aberto.") from None
        return True

    @ponte
    def auto_gravar(self, itens, enviar):
        """O sócio conferiu: grava tudo em ordem de data e, se ele quiser, emite o relatório dos meses encerrados."""
        self._logado()
        prontos = self._itens(itens)
        if self._livro.verificar():
            raise Erro("O histórico está adulterado. Nada foi gravado.")
        for h in {d.get(k) for _, d in prontos for k in ("manuscrito", "nota")} - {None, ""}:
            self._livro.guardar_foto(self._foto_do_rascunho(h))
        self._livro.registrar_varios(prontos)
        self._guardar_rascunho(None)
        emitidos = []
        for mes in sorted({d["data"][:7] for _, d in prontos}) if enviar is True else ():
            if mes < date.today().isoformat()[:7]:
                self._emitir(mes)
                emitidos.append(mes)
        return {"gravados": len(prontos), "emitidos": emitidos}

    @ponte
    def auto_descartar(self):
        self._logado()
        self._guardar_rascunho(None)

    # ---------- banco ----------
    def _abrir_extrato(self):
        import webview
        c = self._dialogo(webview.FileDialog.OPEN, file_types=("Extrato do banco (*.ofx;*.pdf)",))
        if not c:
            return None
        if os.path.getsize(c) > extrato.TAMANHO_MAXIMO:
            raise Erro("O extrato é grande demais. Exporte um período menor.")
        with open(c, "rb") as f:
            return extrato.ler(f.read())

    def _taxas_livres(self, pendentes=None):
        """Taxas dos extratos importados que ainda não estão em nenhum relatório, com o mês em que entrariam."""
        extratos = self._livro.do_tipo("extrato")
        if pendentes is None:
            pendentes = extrato.conferir(self._livro.lancamentos(), extratos, self._livro.do_tipo("justificativa"))["pendentes"]
        livres = {m["tarifa"] for m in pendentes} - {x.get("tarifa") for x in (self._rascunho() or {"itens": []})["itens"]}
        fechados = {c["mes"] for c in self._livro.do_tipo("ciencia")}
        saida = {t["codigo"]: {**t, "dia": t["cobrada"] if t["dia"][:7] in fechados else t["dia"]} for e in extratos for t in extrato.tarifas(e) if t["codigo"] in livres}
        return sorted(saida.values(), key=lambda t: t["dia"])

    @ponte
    def lancar_taxas(self, mes):
        """Põe no relatório do mês as taxas dele. Cada uma só pode entrar uma vez."""
        self._logado()
        novas = [("compra", limpar("compra", {"data": t["dia"], **folhas.da_tarifa(t)})) for t in self._taxas_livres() if t["dia"][:7] == mes]
        if not novas:
            raise Erro("Não há taxas novas nesse mês.")
        self._livro.registrar_varios(novas)
        return len(novas)

    @ponte
    def importar_extrato(self):
        self._logado()
        contas = self._abrir_extrato()
        if contas is None:
            return None
        novos, repetido = 0, None
        for e in contas:
            try:
                self._livro.registrar("extrato", e)
                novos += len(e["itens"])
            except Erro as erro:
                repetido = erro
        if not novos:
            raise repetido
        return novos

    # ---------- envio automático ----------
    @ponte
    def nuvem_criar(self, url, email, senha):
        self._logado()
        self._nuvem.conectar(novo_codigo(url, email, senha))

    @ponte
    def nuvem_entrar(self, codigo):
        """Também funciona antes do login, para o segundo sócio ou um computador novo."""
        codigo = "".join(str(codigo).split())
        if not abrir_codigo(codigo)["url"].startswith("p2p://"):
            if self._nuvem.neste_computador():
                self._servidor.desligar()
            return self._nuvem.conectar(codigo)
        meu = self._servidor.criar(codigo)
        try:
            self._abrir_servidor()
            if not self._servidor.esperar_par():
                raise Erro("Ainda não achei os registros do outro sócio. Confira a internet e peça para ele deixar o computador ligado por alguns minutos. Depois tente de novo.")
            self._nuvem.conectar(meu)
        except Exception:
            self._servidor.desligar()
            raise

    @ponte
    def servidor_ligar(self):
        """O primeiro sócio liga e recebe o código para mandar ao outro."""
        self._logado()
        if self._nuvem.codigo():
            raise Erro("O envio automático já está ligado.")
        codigo = self._servidor.criar()
        try:
            self._abrir_servidor()
            self._nuvem.conectar(codigo)
        except Exception:
            self._servidor.desligar()
            raise

    @ponte
    def usar_correio(self, ligado):
        self._logado()
        self._servidor.usa_correio(ligado is True)

    def _situacao(self):
        """Conta também o que acabou de ser lançado e o correio ainda não viu, para a tela não dizer cedo demais que está tudo guardado."""
        if not self._nuvem.neste_computador():
            return None
        s = self._servidor.situacao()
        if s["correio"]:
            s["correio"] = {**s["correio"], "total": max(s["correio"]["total"], len(self._livro._linhas()))}
        return s

    @ponte
    def servidor_situacao(self):
        self._logado()
        return self._situacao()

    def _abrir_servidor(self):
        if not self._servidor.ligar():
            raise Erro("O banco de dados não abriu. Veja se o antivírus bloqueou o programa e tente de novo.")

    def _religar(self):
        try:
            if self._nuvem.neste_computador() and self._servidor.ativo():
                self._servidor.ligar()
        except Exception:
            logging.exception("falha ao religar o servidor")

    @ponte
    def nuvem_codigo(self):
        self._logado()
        return self._nuvem.codigo()

    @ponte
    def salvar_ficha(self):
        """PDF com o código de conexão, para guardar fora do computador."""
        self._logado()
        import webview
        codigo = self._nuvem.codigo()
        if not codigo:
            raise Erro("Ligue o envio automático primeiro.")
        dados = relatorio.ficha(self._livro.dados_empresa()["razao"] or "AJ Serviços de Construção", codigo, [s["nome"] for s in self._livro.socios().values()])
        c = self._dialogo(webview.FileDialog.SAVE, save_filename="ficha-de-recuperacao.pdf")
        if not c:
            return False
        try:
            gravar_arquivo(c if c.lower().endswith(".pdf") else c + ".pdf", dados)
        except OSError:
            raise Erro("Não consegui salvar. Feche o arquivo se ele estiver aberto.") from None
        self._livro._gravar_config("ficha", date.today().isoformat())
        return True

    @ponte
    def nuvem_sair(self):
        self._logado()
        if self._nuvem.neste_computador():
            self._servidor.desligar()
        self._nuvem.desconectar()

    @ponte
    def nuvem_sincronizar(self, confirmar=False):
        if self._livro.socios():
            self._logado()
        return self._nuvem.sincronizar(confirmar is True)

    # ---------- prestação de contas ----------
    def _contas(self, mes):
        ano, m = _ano_mes(mes)
        r = relatorio.fechar(self._livro.lancamentos(), ano, m)
        assinou = {}
        for c in self._livro.do_tipo("ciencia"):
            if c["mes"] == mes:
                assinou[c["socio_id"]] = c  # vale a mais recente
        r["socios"] = [{"nome": s["nome"], "eu": s["id"] == self._livro.eu, "assinatura": assinou.get(s["id"]) and {
            **{k: assinou[s["id"]][k] for k in ("em", "acordo", "motivo", "saldo", "hash")}, "codigo": s["codigo"], "vale": assinou[s["id"]]["selo"] == r["selo"]}}
            for s in self._livro.socios().values()]
        r["encerrado"] = mes < date.today().isoformat()[:7]
        return r

    @ponte
    def contas(self, mes):
        self._logado()
        return self._contas(mes)

    @ponte
    def assinar_contas(self, mes, selo, acordo, motivo):
        """O selo é o do resumo que o sócio viu na tela. Se algo chegou depois, ele precisa olhar de novo."""
        self._logado()
        if self._livro.verificar():
            raise Erro("O histórico está adulterado. O mês não pode ser assinado.")
        r = self._contas(mes)
        if r["selo"] != selo:
            raise Erro("O mês mudou enquanto você olhava. Confira os novos valores e assine de novo.")
        self._livro.registrar("ciencia", {"mes": mes, "selo": selo, "saldo": r["final"], "acordo": acordo is True, "motivo": str(motivo or "")})
        r = self._contas(mes)
        if len(r["socios"]) == 2 and all(s["assinatura"] and s["assinatura"]["vale"] for s in r["socios"]):
            self._emitir(mes)  # os dois assinaram: o relatório final sai sozinho
            return True
        return False

    def _assinaturas(self, mes):
        saida = []
        for s in self._contas(mes)["socios"]:
            a = s["assinatura"]
            if not a:
                saida.append(f"{s['nome']}: ainda não assinou.")
                continue
            quando = datetime.fromisoformat(a["em"]).astimezone(relatorio.BRASILIA).strftime("%d/%m/%Y às %H:%M:%S")
            texto = "de acordo" if a["acordo"] else f"com ressalva: {a['motivo']}"
            saida.append(f"{s['nome']}: {texto}. Assinado em {quando}. Código do sócio {a['codigo']}, registro {a['hash'][:16]}." + ("" if a["vale"] else " O mês mudou depois desta assinatura."))
        return saida

    # ---------- relatórios ----------
    def _emitir(self, mes):
        r = self._contas(mes)
        if not r["encerrado"]:
            raise Erro("Só dá para enviar o relatório de um mês que já terminou.")
        ultimo = max((x["em"] for x in self._livro.do_tipo("relatorio") if x["mes"] == mes and x["selo"] == r["selo"] and x["origem"] == "programa"), default="")
        if ultimo and all(c["em"] <= ultimo for c in self._livro.do_tipo("ciencia") if c["mes"] == mes):
            raise Erro("Este relatório já foi enviado, e nada mudou desde então.")
        pdf = self._gerar_livro(mes, "pdf", [
            f"Selo do mês: {r['selo']}",
            "Os sócios aceitaram, ao criar o acesso, a assinatura eletrônica deste programa como prova de autoria e integridade entre eles "
            "(MP 2.200-2/2001, art. 10, § 2º). Cada registro é assinado com a chave pessoal do sócio (Ed25519)."])
        self._guardar_pdf(mes, r["selo"], pdf, "programa", "")

    def _guardar_pdf(self, mes, selo, pdf, origem, base):
        if len(pdf) > FOTO_MAXIMA:
            raise Erro("O PDF é grande demais. O limite é 5 MB.")
        if any(r["arquivo"] == hashlib.sha256(pdf).hexdigest() for r in self._livro.do_tipo("relatorio")):
            raise Erro("Este PDF já está nos relatórios.")
        dados = {"mes": mes, "selo": selo, "arquivo": self._livro.guardar_foto(pdf), "origem": origem, "base": base}
        self._livro.registrar("relatorio", dados)

    def _relatorio(self, ref):
        r = next((r for r in self._livro.do_tipo("relatorio") if r["hash"] == ref), None)
        if not r:
            raise Erro("Relatório não encontrado.")
        pdf = self._livro.foto(r["arquivo"])
        if pdf is None:
            raise Erro("O PDF deste relatório não foi recuperado. Gere e envie o mês de novo.")
        return r, pdf

    def _carimbos(self):
        """O melhor registro em blockchain de cada relatório: com bloco, se houver."""
        melhor = {}
        for c in self._livro.do_tipo("carimbo"):
            if c["ref"] not in melhor or (c["bloco"] and not melhor[c["ref"]]["bloco"]):
                melhor[c["ref"]] = c
        return melhor

    @ponte
    def relatorios(self):
        self._logado()
        carimbos, aberturas, selos = self._carimbos(), self._livro.do_tipo("abertura"), {}
        lista = self._livro.do_tipo("relatorio")
        saida, por_hash = [], {r["hash"]: r for r in lista}
        for r in lista:
            if r["mes"] not in selos:
                selos[r["mes"]] = self._contas(r["mes"])["selo"]
            if r["hash"] not in self._nos_pdfs:
                try:
                    self._nos_pdfs[r["hash"]] = [] if r["origem"] == "programa" else certificado.assinaturas(self._relatorio(r["hash"])[1])
                except Erro as e:
                    self._nos_pdfs[r["hash"]] = [{"nome": str(e), "icp": False, "integra": False, "quando": ""}]
            if r["hash"] not in self._copias:
                base = por_hash.get(r["base"])
                self._copias[r["hash"]] = not base or (self._livro.foto(r["arquivo"]) or b"").startswith(self._livro.foto(base["arquivo"]) or b"")
            c = carimbos.get(r["hash"])
            saida.append({**{k: r[k] for k in ("hash", "mes", "origem", "socio", "em", "arquivo")}, "meu": r["socio_id"] == self._livro.eu, "atual": r["selo"] == selos[r["mes"]],
                          "aberto": [{"socio": a["socio"], "em": a["em"]} for a in aberturas if a["ref"] == r["hash"]], "assinado": self._nos_pdfs[r["hash"]], "copia": self._copias[r["hash"]],
                          "carimbo": c and {"bloco": c["bloco"], "quando": c["quando"], "em": c["em"]}})
        return {"lista": sorted(saida, key=lambda r: (r["mes"], r["em"]), reverse=True), "blockchain": self._livro._config("blockchain", "1") == "1"}

    @ponte
    def enviar_relatorio(self, mes):
        self._logado()
        self._emitir(mes)

    @ponte
    def salvar_relatorio(self, ref, prova=False):
        """Salva o PDF ou a prova da blockchain. Quem recebeu deixa registrado que abriu."""
        self._logado()
        import webview
        r, dados = self._relatorio(ref)
        nome = f"relatorio-{r['mes']}-{r['hash'][:6]}.pdf"
        if prova:
            c = self._carimbos().get(ref)
            if not c:
                raise Erro("Este relatório ainda não foi registrado na blockchain.")
            nome, dados = nome + ".ots", base64.b64decode(c["prova"])
        c = self._dialogo(webview.FileDialog.SAVE, save_filename=nome)
        if not c:
            return False
        fim = ".ots" if prova else ".pdf"
        try:
            gravar_arquivo(c if c.lower().endswith(fim) else c + fim, dados)
        except OSError:
            raise Erro("Não consegui salvar. Feche o arquivo se ele estiver aberto.") from None
        if not prova and r["socio_id"] != self._livro.eu and not any(a["ref"] == ref and a["socio_id"] == self._livro.eu for a in self._livro.do_tipo("abertura")):
            self._livro.registrar("abertura", {"ref": ref})
        return True

    def _ler_arquivo(self, tipo, maximo):
        import webview
        c = self._dialogo(webview.FileDialog.OPEN, file_types=(tipo,))
        if not c:
            return None
        if os.path.getsize(c) > maximo:
            raise Erro("O arquivo é grande demais.")
        with open(c, "rb") as f:
            return f.read()

    @ponte
    def assinar_relatorio(self, ref, senha):
        self._logado()
        r, pdf = self._relatorio(ref)
        pfx = self._ler_arquivo("Certificado A1 (*.pfx;*.p12)", 1024 * 1024)
        if pfx is None:
            return False
        self._guardar_pdf(r["mes"], r["selo"], certificado.assinar(pdf, pfx, str(senha)), "certificado", ref)
        return True

    @ponte
    def anexar_assinado(self, ref):
        self._logado()
        r, _ = self._relatorio(ref)
        pdf = self._ler_arquivo("PDF assinado (*.pdf)", FOTO_MAXIMA)
        if pdf is None:
            return False
        quem = certificado.assinaturas(pdf)
        if quem and not all(q["integra"] for q in quem):
            raise Erro("Este PDF foi alterado depois de assinado. Anexe o arquivo exatamente como foi baixado do assinador, sem salvar de novo em outro programa.")
        if not quem:
            raise Erro("Não encontrei uma assinatura digital válida neste PDF. Assine em assinador.iti.br e escolha o arquivo baixado de lá.")
        self._guardar_pdf(r["mes"], r["selo"], pdf, "anexado", ref)
        return True

    @ponte
    def usar_blockchain(self, ligado):
        self._logado()
        self._livro._gravar_config("blockchain", "1" if ligado is True else "0")

    @ponte
    def carimbar(self):
        """Registra o que falta e busca o bloco do que está esperando. A tela chama de tempos em tempos."""
        self._logado()
        if self._livro._config("blockchain", "1") != "1" or not self._carimbando.acquire(blocking=False):
            return 0
        feitos = 0
        try:
            carimbos, agora = self._carimbos(), time.monotonic()
            for r in self._livro.do_tipo("relatorio"):
                c, ref = carimbos.get(r["hash"]), r["hash"]
                espera = 3600 if c else 300
                if (c and c["bloco"]) or agora - self._tentou.get(ref, -espera) < espera:
                    continue
                self._tentou[ref] = agora
                try:
                    if not c:
                        prova, bloco = blockchain.registrar(bytes.fromhex(r["arquivo"])), None
                    else:
                        prova = blockchain.completar(base64.b64decode(c["prova"]))
                        bloco = blockchain.conferir(prova)
                        if not bloco:
                            continue
                    self._livro.registrar("carimbo", {"ref": ref, "prova": base64.b64encode(prova).decode(), "bloco": bloco[0] if bloco else 0, "quando": bloco[1] if bloco else ""})
                    feitos += 1
                except (blockchain.SemRede, blockchain.ProvaInvalida) as e:
                    logging.error("blockchain: %s", e)
        finally:
            self._carimbando.release()
        return feitos

    @ponte
    def conferir_carimbo(self, ref):
        """Refaz a conferência com o bloco do Bitcoin, sem confiar no que o outro computador registrou."""
        self._logado()
        c = self._carimbos().get(ref)
        if not c or not c["bloco"]:
            raise Erro("O bloco ainda não saiu. Costuma levar algumas horas.")
        try:
            bloco = blockchain.conferir(base64.b64decode(c["prova"]))
        except blockchain.SemRede:
            raise Erro("Sem conexão com os sites que mostram os blocos do Bitcoin.") from None
        except blockchain.ProvaInvalida:
            bloco = None
        if not bloco:
            raise Erro("A prova não confere com o bloco do Bitcoin.")
        return {"bloco": bloco[0], "quando": bloco[1]}

    # ---------- livro-caixa ----------
    def _gerar_livro(self, mes, formato, final_do_mes=()):
        ano, m = _ano_mes(mes)
        if formato not in ("csv", "pdf"):
            raise Erro("Formato inválido.")
        if self._livro.verificar():
            raise Erro("O histórico está adulterado. O livro-caixa não pode ser gerado.")
        dados = relatorio.montar(self._livro.lancamentos(), ano, m)
        if formato == "csv":
            return relatorio.em_csv(*dados)
        return relatorio.em_pdf(*dados, ano, m, self._livro.dados_empresa()["razao"] or "AJ Serviços de Construção", self._livro.dados_empresa()["cnpj"], self._assinaturas(mes), final_do_mes)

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
        novo = {"razao": str(razao).strip()[:150], "cnpj": cnpj}
        if novo != self._livro.dados_empresa() or not self._livro.do_tipo("dados_empresa"):
            self._livro.registrar("dados_empresa", novo)

    # ---------- troca com o outro sócio ----------
    def _exportar(self):
        """Com o envio automático ligado, o arquivo sai cifrado com o código de conexão."""
        dados, chave = self._livro.exportar(), self._nuvem.chave()
        return cifrar_pacote(chave, dados) if chave else dados

    def _abrir_arquivo(self, dados, codigo=""):
        if not dados.startswith(CIFRADO):
            return dados
        chave = bytes.fromhex(abrir_codigo(codigo)["chave"]) if codigo else self._nuvem.chave()
        return chave and decifrar_pacote(chave, dados)

    def _dialogo(self, tipo, **k):
        r = self._janela.create_file_dialog(tipo, **k)
        return (r if isinstance(r, str) else r[0]) if r else None

    @ponte
    def exportar(self):
        self._logado()
        import webview
        dados = self._exportar()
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
        bruto = ler_pacote(c)
        self._pendente = self._abrir_arquivo(bruto)
        if self._pendente is None:
            self._pendente = bruto
            return {"precisaCodigo": True}
        return self._livro.importar(self._pendente)

    @ponte
    def importar_com_codigo(self, codigo):
        if self._pendente is None:
            raise Erro("Escolha o arquivo de novo.")
        aberto = self._abrir_arquivo(self._pendente, codigo)
        r = self._livro.importar(aberto)
        self._pendente = aberto
        return r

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
                bruto = self._abrir_arquivo(ler_pacote(c))
                if bruto is None:
                    raise Erro("está cifrado. Ligue o envio automático com o código de conexão.")
                r = self._livro.importar(bruto)
                if "confirmar" in r:
                    self._pendente = bruto
                    return {"novos": novos, "confirmar": r["confirmar"]}
                novos += r["novos"]
            except (Erro, OSError) as e:
                erros.append(f"{os.path.basename(c)}: {e if isinstance(e, Erro) else 'não consegui ler o arquivo.'}")
        try:
            gravar_arquivo(meu, self._exportar())
        except OSError:
            raise Erro("Não consegui gravar na pasta compartilhada.") from None
        return {"novos": novos, "erros": erros}


OFX_TESTE = b"""OFXHEADER:100
DATA:OFXSGML
VERSION:102
SECURITY:NONE
ENCODING:USASCII
CHARSET:1252
COMPRESSION:NONE
OLDFILEUID:NONE
NEWFILEUID:NONE

<OFX><BANKMSGSRSV1><STMTTRNRS><TRNUID>1<STATUS><CODE>0<SEVERITY>INFO</STATUS><STMTRS><CURDEF>BRL
<BANKACCTFROM><BANKID>001<ACCTID>12345-6<ACCTTYPE>CHECKING</BANKACCTFROM>
<BANKTRANLIST><DTSTART>20260101<DTEND>20260131
<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20260105<TRNAMT>-1234.56<FITID>1<MEMO>PIX LOJA</STMTTRN>
</BANKTRANLIST><LEDGERBAL><BALAMT>0<DTASOF>20260131</LEDGERBAL></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>"""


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
            chave = "29261211222333000181650010000012341123456780"
            img = Image.new("RGB", (900, 900), "white")
            d = ImageDraw.Draw(img)
            fonte = ImageFont.load_default(40)
            for i, s in enumerate(("CNPJ 11.222.333/0001-81", "Data 05/01/2026", "Cimento 1.200,00", "VALOR TOTAL R$ 1.234,56")):
                d.text((40, 40 + i * 100), s, fill="black", font=fonte)
            import zxingcpp
            qr = zxingcpp.create_barcode("http://exemplo.invalid/qrcode?p=" + chave + "|2|1|1|AA", zxingcpp.BarcodeFormat.QRCode).to_image(scale=6)
            img.paste(Image.fromarray(__import__("numpy").array(qr)), (40, 470))
            c = os.path.join(t, "n.png")
            img.save(c)
            with open(c, "rb") as f:
                lido = api.ler_foto(base64.b64encode(f.read()).decode())
            res["lido"] = lido
            assert lido["dados"]["total"] == 123456 and lido["dados"]["data"] == "2026-01-05" and lido["dados"]["chave"] == chave, lido
            assert extrato.ler_ofx(OFX_TESTE)[0]["itens"][0]["valor"] == -123456
            res["taxas"] = [t["valor"] for t in extrato.tarifas(extrato.ler(pdf_teste())[0])]
            assert res["taxas"] == [340, 210, 210, 720], res
            r = api.registrar("compra", {"valor": 123456, "data": "2026-01-05", "quem": "Loja", "obra": "Obra",
                                         "forma": "Pix", "desc": "Cimento", "categoria": "Material", "nota": lido["dados"]["nota"]})
            assert r["ok"], r
            assert not api.painel()["dados"]["falhas"]
            import ssl
            assert ssl.create_default_context().get_ca_certs() is not None
            assert "zxing-cpp" in api.licencas()["dados"] and "graphic-walker" in api.licencas()["dados"]
            assert api._gerar_livro("2026-01", "pdf").startswith(b"%PDF")
            assert relatorio.ficha("Teste", novo_codigo("https://exemplo.invalid", "a", "b"), ["Teste"]).startswith(b"%PDF")
            # O motor da IA tem de abrir neste Windows; o modelo é baixado depois, então aqui só a versão
            m = subprocess.run([manuscrito._motor(t), "--version"], capture_output=True, text=True, errors="replace", timeout=60,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            res["motor"] = (m.stdout + m.stderr)[-300:]
            assert m.returncode == 0 and "version" in res["motor"], res["motor"]
            # Certificado de teste, criado na hora
            from cryptography import x509
            from cryptography.hazmat.primitives import hashes, serialization
            from cryptography.hazmat.primitives.asymmetric import rsa
            from cryptography.hazmat.primitives.serialization import pkcs12
            k, n = rsa.generate_private_key(65537, 2048), x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "TESTE")])
            cert = x509.CertificateBuilder().subject_name(n).issuer_name(n).public_key(k.public_key()).serial_number(5).not_valid_before(
                datetime(2026, 1, 1)).not_valid_after(datetime(2099, 1, 1)).sign(k, hashes.SHA256())
            pfx = pkcs12.serialize_key_and_certificates(b"a", k, cert, None, serialization.BestAvailableEncryption(b"123"))
            pdf = certificado.assinar(api._gerar_livro("2026-01", "pdf"), pfx, "123", exigir_icp=False)
            res["pdf_assinado"] = certificado.assinaturas(pdf)
            assert res["pdf_assinado"][0]["integra"]
            r = api.enviar_relatorio("2026-01")
            assert r["ok"] and len(api.relatorios()["dados"]["lista"]) == 1, r
            analise = api.painel()["dados"]["analise"]
            # O banco de dados de dentro do programa, em processos à parte: um para cada sócio
            um, dois = (Servidor(os.path.join(t, p), VERSAO) for p in ("um", "dois"))
            try:
                codigo = um.criar()
                assert um.ligar(120), "o banco de dados de dentro do programa não abriu"
                n = Nuvem(api._livro, um)
                n.conectar(codigo)
                n.sincronizar()
                meu = dois.criar(codigo)
                assert dois.ligar(120)
                res["ligacao"], res["correio"] = dois.esperar_par(60), dois.situacao()["correio"]  # depende de sites de fora, então só fica anotado
                if res["ligacao"]:
                    outro = Nuvem(Livro(os.path.join(t, "b.db")), dois)
                    outro.conectar(meu)
                    assert outro.sincronizar()["confirmar"][0]["nome"] == "Teste"
                    outro.livro.db.close()
            finally:
                for s in (um, dois):
                    s.desligar()
                    res["erros_" + os.path.basename(s.pasta)] = open(os.path.join(s.pasta, "erros.log"), encoding="utf-8").read()[-2000:] if os.path.exists(os.path.join(s.pasta, "erros.log")) else ""
            assert not um.rodando() and not dois.rodando()
            api.sair()
            res["ia_dentro"] = api._ia.dentro()
            if res["ia_dentro"]:
                ia = manuscrito.IA(t)
                ia.guardar()
                while ia.estado()["etapa"]:
                    time.sleep(0.5)
                assert ia.pronta(), ia.erro
            from .treino import Treino
            treino = Treino("conhecer")
            assert treino.painel()["dados"]["entrou"] == 16_500_00
            j2 = treino._janela = webview.create_window("autoteste do treino", os.path.join(WEB, "index.html"), js_api=treino, hidden=True)
            j = webview.create_window("autoteste", os.path.join(WEB, "index.html"), js_api=api, hidden=True)
            api._janela = j

            def olhar():
                try:
                    for _ in range(60):
                        res["tela"] = j.evaluate_js("document.body.dataset.pronto||''")
                        if res["tela"] == "login":
                            break
                        time.sleep(0.5)
                    j.evaluate_js("(()=>{const e=document.createElement('div');e.id='teste';e.style.width='600px';document.body.append(e);const s=document.createElement('script');s.src='painel-bi.js';"
                                  "s.onload=()=>PainelBI.grafico(e,...%s);document.head.append(s)})()" % json.dumps([analise["graficos"][0], analise["campos"], analise["dados"]]))
                    for _ in range(60):
                        res["painel"] = j.evaluate_js("document.querySelector('#teste>*')?.shadowRoot?.querySelectorAll('canvas').length||0")
                        if res["painel"]:
                            break
                        time.sleep(0.5)
                    for _ in range(60):
                        res["guia"] = j2.evaluate_js("typeof guiaAtual==='undefined'?'':guiaAtual?.getActiveStep()?.popover.title||''")
                        if res["guia"]:
                            break
                        time.sleep(0.5)
                finally:
                    j2.destroy()
                    j.destroy()
            webview.start(olhar)
            assert res.get("tela") == "login" and res.get("painel") and res.get("guia") == "O saldo", res
            treino._encerrar()
            api._livro.db.close()
        res["ok"] = True
    except BaseException as e:
        res.update(ok=False, erro=repr(e))
    with open(saida, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)
    return 0 if res["ok"] else 1


EXTRATO_TESTE = [  # inventado, no formato do Santander Empresas: o mais novo em cima
    ("02/03/2026", ["Tarifa Avulsa Envio Pix"], "- R$ 7,20", "R$ 2.640,23"), ("27/02/2026", ["Pix Enviado Jardim Exemplo", "Ltda 90000001"], "- R$ 300,00", "R$ 2.647,43"),
    ("27/02/2026", ["Tarifa Avulsa Envio Pix", "26/02/2026"], "- R$ 2,10", "R$ 2.947,43"), ("27/02/2026", ["Tarifa Avulsa Envio Pix", "25/02/2026"], "- R$ 2,10", "R$ 2.949,53"),
    ("26/02/2026", ["Pix Recebido Escola Modelo"], "R$ 2.000,00", "R$ 2.951,63"), ("25/02/2026", ["Rendimento Liquido De", "Contamax 7000"], "R$ 0,05", "R$ 951,63"),
    ("25/02/2026", ["Cesta de servicos mensal"], "- R$ 40,00", "R$ 951,58"), ("25/02/2026", ["Tarifa Avulsa Envio Pix", "24/02/2026"], "- R$ 3,40", "R$ 991,58"), ("24/02/2026", ["Pix Enviado Loja Exemplo"], "- R$ 65,00", "R$ 994,98")]


def pdf_teste(linhas=EXTRATO_TESTE):
    import io
    from reportlab.pdfgen import canvas
    s = io.BytesIO()
    c, y = canvas.Canvas(s), 800
    for t in ("Aplicativo Santander Empresas", "EMPRESA DE EXEMPLO LTDA Agência: 0001 Conta: 000001234", "Períodos: 24/02/2026 a 02/03/2026 Data/Hora: 02/03/2026 as 17h20",
              "Saldo disponível para uso: R$ 2.640,23", "ID_Conciliação Data Histórico Documento Valor (R$) Saldo (R$)"):
        c.drawString(40, y, t)
        y -= 16
    for dia, textos, valor, saldo in linhas:
        for i, t in enumerate(textos):
            c.drawString(40, y, (dia + " " if not i else "") + t + (f" {valor} {saldo}" if i == len(textos) - 1 else ""))
            y -= 16
        if y < 600:
            c.drawString(300, 20, "1/2")
            c.showPage()
            y = 800
    c.drawString(40, y, "Saldo de ContaMax R$ 2.640,23")
    c.drawString(40, y - 16, "A - Saldo de Conta Corrente R$ 0,00")
    c.save()
    return s.getvalue()


def _tela_pequena():
    """A janela não cabe inteira? Então abre maximizada, como em notebooks de 1366 x 768."""
    import webview
    try:
        import ctypes
        escala = ctypes.windll.user32.GetDpiForSystem() / 96
        t = webview.screens[0]
        return t.width < 1240 * escala or t.height < 900 * escala
    except Exception:
        return False


def principal():
    if len(sys.argv) == 3 and sys.argv[1] == "--autoteste":
        sys.exit(autoteste(sys.argv[2]))
    import webview
    dados = pasta_dados()
    os.makedirs(dados, exist_ok=True)
    logging.basicConfig(filename=os.path.join(dados, "erros.log"), level=logging.ERROR, encoding="utf-8")
    api = Api(Livro(os.path.join(dados, "caixa.db")), Servidor(os.path.join(dados, "servidor"), VERSAO))
    threading.Thread(target=api._religar, daemon=True).start()
    api._janela = webview.create_window("Caixa AJ", os.path.join(WEB, "index.html"), js_api=api,
                                        width=1200, height=820, min_size=(420, 600), background_color="#111111", maximized=_tela_pequena())
    api._janela.events.closed += api._fechar_treino  # senão a janela do treino manteria o programa aberto
    api._ia.guardar()
    webview.start()
    api._ia.cancelar()
