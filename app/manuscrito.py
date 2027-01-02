"""Leitura de manuscritos por uma IA aberta que roda neste computador. A foto não sai daqui.

O programa traz o motor (llama.cpp). O modelo pesa alguns gigabytes e é baixado uma vez, com conferência
do SHA-256. A IA só escreve um rascunho: quem grava é o sócio, depois de conferir com a foto.
"""
import base64
import ctypes
import hashlib
import html
import io
import json
import logging
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.request
import zipfile
from collections import Counter
from datetime import date

from PIL import Image

from . import embutida
from .livro import CATEGORIAS, VALOR_MAXIMO, Erro

_LEITOR = "https://huggingface.co/prithivMLmods/LightOnOCR-3-0.8B-GGUF/resolve/f611481b26ba00d786491c9681c33d14a21c4835/"
MODELO = {  # Apache-2.0. A revisão e o SHA-256 são fixos: o arquivo só serve se for exatamente o que foi testado
    "nome": "LightOnOCR-3-0.8B e Qwen3.5-2B",
    "arquivos": [  # o leitor, a parte dele que enxerga e quem organiza o que foi lido
        {"nome": "LightOnOCR-3-0.8B.Q8_0.gguf", "url": _LEITOR + "LightOnOCR-3-0.8B.Q8_0.gguf", "tamanho": 811843680, "sha256": "660a8931ba33c8a604076f69b8785b36eadcdb1cc90004e9f89bf67615a0456d"},
        {"nome": "LightOnOCR-3-0.8B.mmproj-q8_0.gguf", "url": _LEITOR + "LightOnOCR-3-0.8B.mmproj-q8_0.gguf", "tamanho": 115923776, "sha256": "a8b9b3b01b6c780747b48e0807ef5b753c54f27aa4c23962c3c7d5ace2ed0233"},
        {"nome": "Qwen3.5-2B-Q4_K_M.gguf", "url": "https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/resolve/f6d5376be1edb4d416d56da11e5397a961aca8ae/Qwen3.5-2B-Q4_K_M.gguf", "tamanho": 1280835840, "sha256": "aaf42c8b7c3cab2bf3d69c355048d4a0ee9973d48f16c731c0520ee914699223"},
    ],
}
PRAZO = 1800  # segundos por foto: um computador simples lê devagar
MEMORIA = 3.5 * 10**9  # um computador vendido com 4 GB mostra um pouco menos
CERTEZA = 0.9  # abaixo disto, o campo aparece destacado
FORMAS = ("Pix", "Transferência", "Boleto", "Dinheiro", "Cheque", "Cartão de débito", "Cartão de crédito")
SEM_FORMA = "Não informada"
MESES = ("janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")

_T = {"type": "string"}
PEDIDO = """A lista abaixo são anotações copiadas de uma folha com o controle de dinheiro de uma pequena empresa de construção, em português do Brasil. Entre colchetes está o título da parte da folha.
Para cada anotação, na mesma ordem, diga:
- n: o número da anotação.
- tipo: "entrada" para dinheiro que a empresa recebeu (recebi, entrou, veio de, pagamento recebido); "compra" para dinheiro que saiu; "incerto" se não der para saber.
- quem: só o nome da pessoa, loja ou empresa que pagou ou recebeu, copiado da anotação. Não ponha o produto. Se não houver nome, deixe vazio.
- descricao: o que foi comprado ou o motivo, sem o nome, sem a data e sem o valor.
- obra: a obra ou o cliente da obra, se estiver escrito na anotação ou no título da parte. Senão, vazio.
- categoria: o tipo de gasto, só para compra. Senão, vazio.
- forma: como foi pago, se estiver escrito. Senão, vazio.
Exemplos: em "03/02 telha Casa Bela 90,00", quem é "Casa Bela" e descricao é "telha". Em "PEDREIRO JOSE MURO VALOR R$ 80", quem é "JOSE" e descricao é "PEDREIRO MURO". Em "LOJA SOL TINTA BRANCA R$ 50", quem é "LOJA SOL" e descricao é "TINTA BRANCA".

Anotações:
"""


def _esquema(n):
    campos = {"n": {"type": "integer"}, "tipo": {"enum": ["entrada", "compra", "incerto"]}, "quem": _T, "descricao": _T, "obra": _T, "categoria": {"enum": [*CATEGORIAS, ""]}, "forma": {"enum": [*FORMAS, ""]}}
    return {"type": "object", "required": ["anotacoes"], "properties": {"anotacoes": {"type": "array", "minItems": n, "maxItems": n, "items": {"type": "object", "required": list(campos), "properties": campos}}}}


# ---------- o que a IA escreveu vira rascunho ----------
def centavos(t):
    """Valor em centavos, ou 0 se o texto não for um número claro."""
    mil = re.search(r"\d\s*mil\b", t or "", re.I)
    t = re.sub(r"[^\d.,]", "", t or "").strip(".,")
    m = re.fullmatch(r"(\d{1,3}(?:[.,]\d{3})+|\d+)(?:[.,](\d{1,2}))?", t)
    if not m:
        return 0
    v = int(re.sub(r"\D", "", m[1])) * 100 + int((m[2] or "0").ljust(2, "0"))
    v *= 1000 if mil else 1
    return v if v <= VALOR_MAXIMO else 0


def dia(t, hoje, titulo=""):
    """(data, certa). Sem ano na linha, vale o do título; sem ele, a última vez que esse dia passou, e o sócio confere."""
    mes = lambda s: next((n for n, k in enumerate(MESES, 1) if re.search(rf"\b({k}|{k[:3]})\b", _plano(s))), 0)
    if so := re.fullmatch(r"\s*(?:dia\s*)?(\d{1,2})(?:\s*(?:de\s*)?([a-zç]{3,9})\.?)?\s*(?:(?:de\s*)?(20\d\d))?\s*", t or "", re.I):
        n = mes(so[2] or titulo)  # "dia 3" ou "3 de setembro": o mês por extenso, aqui ou no título
        t = f"{so[1]}/{n}" + (f"/{so[3]}" if so[3] else "") if n else ""
    m = re.fullmatch(r"\s*(\d{1,2})\s*[/.\-]\s*(\d{1,2})(?:\s*[/.\-]\s*(\d{4}|\d{2}))?\s*", t or "")
    if not m:
        return "", False
    escrito = m[3] or (re.findall(r"(?<!\d)20\d\d(?!\d)", titulo) or [""])[0]
    lido = int(escrito) + (2000 if len(escrito) == 2 else 0) if escrito else 0
    # um ano no futuro é leitura errada: vale a última vez que esse dia passou, e o sócio confere
    for ano in ([lido] if lido and lido <= hoje.year else [hoje.year, hoje.year - 1]):
        try:
            d = date(ano, int(m[2]), int(m[1]))
        except ValueError:
            continue
        if date(2000, 1, 1) <= d <= hoje:
            return d.isoformat(), ano == lido and (hoje - d).days < 400  # ano distante costuma ser leitura errada
    return "", False


def _plano(t):
    return "".join(c for c in unicodedata.normalize("NFD", t.casefold()) if unicodedata.category(c) != "Mn")


_DO_SALDO = set("valor saldo caixa empresa dinheiro total conta data hoje dia nesta nessa neste na no em do da de o a e r reais inicial final atual anterior abertura fechamento".split())


def separa_saldos(itens, saldos, total):
    """A IA às vezes repete "valor no caixa nesta data" como compra ou como total. Isso é saldo, não lançamento."""
    ficam, saldos = [], list(saldos)
    for x in itens:
        palavras = set(re.findall("[a-z]+", _plano(x["escrito"])))
        if not palavras <= _DO_SALDO or not ("saldo" in palavras or {"valor", "caixa"} <= palavras or {"caixa", "data"} <= palavras):
            ficam.append(x)
        elif x["valor"] and not any((s["data"], s["valor"]) == (x["data"], x["valor"]) for s in saldos):
            saldos.append({"data": x["data"], "valor": x["valor"]})
    return ficam, saldos, 0 if any(s["valor"] == total for s in saldos) else total


# ---------- o que o leitor copiou ----------
LADO = 1600  # pontos no lado maior: o tamanho com que o leitor foi treinado
_DINHEIRO = re.compile(r"(?:(?<![\d.,/-])\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|(?<![\d.,/-])\d+,\d\d|(?<=R\$)\s?\d[\d.,]*)(?![\d/-])")


def _tabela(t):
    """Linhas de uma tabela. Duas colunas com dinheiro são duas partes da folha, lado a lado: uma de cada vez."""
    linhas = [[re.sub(r"<[^>]+>|\s+", " ", c).strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", x, re.S)] for x in re.findall(r"<tr[^>]*>(.*?)</tr>", t, re.S)]
    n = max(map(len, linhas), default=0)
    colunas = [[x[i] if i < len(x) else "" for x in linhas] for i in range(n)]
    if sum(any(_DINHEIRO.search(c) and re.search("[a-zA-Z]", c) for c in k) for k in colunas) > 1:
        return "\n\n" + "\n\n".join("\n".join(filter(None, k)) for k in colunas) + "\n\n"
    return "\n\n" + "\n".join("  ".join(filter(None, x)) for x in linhas) + "\n\n"


def _limpo(t):
    """Tira do texto as marcas de tabela e de título, com uma linha do papel por linha."""
    t = re.sub(r"<table.*?</table>", lambda m: _tabela(m[0]), t, flags=re.S)
    t = re.sub(r"<[^>]+>", "", re.sub(r"</(p|h\d|li|div)>|<br\s*/?>", "\n", t))
    linhas = [re.sub(r"^\s*(#+|[-*](?=\s)|---+)\s*", "", x).replace("**", "").strip() for x in html.unescape(t).split("\n")]
    t = re.sub(r"(?im)^(o)[lt](ra\b)", r"\1b\2", "\n".join(linhas))  # "Obra" em letra cursiva costuma sair "Olra"
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def _certeza_de(trecho, pedacos):
    """Menor certeza do leitor ao copiar este trecho, na vez em que ele ficou mais em dúvida. 1 se o trecho não está no texto."""
    texto, pos = "", []
    for p in pedacos:
        pos.append((len(texto), len(texto) + len(p["token"]), p["logprob"]))
        texto += p["token"]
    r = 1.0
    for m in re.finditer(r"(?<![\d])" + re.escape(trecho) + r"(?![\d])", texto) if trecho else ():
        r = min([r, *(2.718281828 ** p for a, b, p in pos if a < m.end() and b > m.start())])
    return r


_TOTAL = re.compile(r"^\W*(valor )?total\b(?!.*\b(loja|compra)\b)")
_DIA = re.compile(r"(?<![\d/.,-])(\d{1,2}\s?[/.-]\s?\d{1,2}(?:\s?[/.-]\s?(?:20)?\d\d)?)(?![\d/,-]|\.\d)")
_SO_DIA = re.compile(r"(?i)(?:data|dia)?\s*:?\s*(\d{1,2}\s?[/.-]\s?\d{1,2}(?:\s?[/.-]\s?(?:20)?\d\d)?)\s*:?")
_DIA_N = re.compile(r"(?i)\s*dia\s+(\d{1,2})\b(?!\s*[/.,-]\s*\d)")
_COMECA = re.compile(r"(?i)\s*(?:data\s*:?\s*|dia\s*:?\s*)?\d{1,2}\s?[/.-]\s?\d{1,2}\b|\s*dia\s+\d")
_MES = re.compile(r"\b(%s)\b|(?<!\d)\d{1,2}\s*/\s*20\d\d(?!\d)" % "|".join(MESES))
_CABECALHO = set("data dia descricao historico valor valores entrada entradas saida saidas saldo quem forma obra item r".split())
_RECEBIDO = re.compile(r"\b(receb\w*|entrou|entradas?|veio d\w+)\b")


def _mes_do_titulo(t):
    """Mês e ano de um título, também quando está escrito 04/2026."""
    m = re.search(r"(?<!\d)(\d{1,2})\s*/\s*(20\d\d)(?!\d)", t)
    return f"{MESES[int(m[1]) - 1]} de {m[2]}" if m and 1 <= int(m[1]) <= 12 and not _DIA.search(t) else t


def anotacoes(texto):
    """Divide o texto em anotações. A data e o valor saem daqui, por regra, e nunca de quem organiza.

    Cada valor em dinheiro fecha uma anotação. Devolve (título, [{secao, escrito, data, valor, mes, repetida}])."""
    linhas = []
    for x in filter(None, (y.strip() for y in texto.split("\n"))):
        # título e várias anotações copiados em uma linha só: "Recebido   dia 10 Ana 50,00  dia 20 Beto 80,00"
        m = re.match(r"([^\d]{3,60}?)\s+(?=dia \d|\d{1,2}/\d)", x)
        if m and len(re.findall(r"(?<![\d/])(?:dia \d|\d{1,2}/\d)", x)) > 1 and len(_DINHEIRO.findall(x)) > 1:
            linhas.append(m[1])
            x = x[m.end():]
        linhas.append(x)
    saida, titulo, mes, secao, do_dia, resto = [], "", "", "", "", []

    def fecha(valor):
        escrito = " ".join(resto).strip()
        resto.clear()
        if escrito:
            d = _DIA.search(_DINHEIRO.sub(" ", escrito)) or _DIA_N.search(escrito)
            d, torta = d[1] if d else do_dia, False
            if t := re.fullmatch(r"(\d)\s?[-.]\s?(\d)\s?/\s?(\d\d)", d):
                d, torta = f"{t[1]}{t[2]}/{t[3]}", True  # "1-3/04" é um 13/04 com um risco no meio
            saida.append({"secao": secao, "escrito": escrito, "data": d, "valor": valor, "mes": mes, "repetida": torta})

    for i, x in enumerate(linhas):
        proxima = linhas[i + 1] if i + 1 < len(linhas) else ""
        valores = list(_DINHEIRO.finditer(x))
        if not valores and _COMECA.match(x) and (m := re.search(r"(?<=\s)\d{2,6}$", x)) and not _SO_DIA.fullmatch(x) and not _DINHEIRO.match(proxima):
            valores = [m]  # "gasolina 150", sem centavos
        palavras = set(re.findall("[a-z]+", _plano(x)))
        if not re.search(r"\d", x) and len(palavras) > 1 and palavras <= _CABECALHO:
            continue  # o alto da tabela
        if not valores:
            if d := _SO_DIA.fullmatch(x):
                if resto:
                    resto.append(x)
                else:
                    do_dia, secao = d[1], x
            elif not resto and palavras <= _DO_SALDO and palavras & {"data", "hoje", "saldo", "valor"} and not _COMECA.match(x):
                resto.append(x)  # "caixa nesta data", com a data e o valor nas linhas de baixo
            elif not _COMECA.match(x) and (_MES.search(_plano(x)) or re.match(r"(obra|servico)\b", _plano(x)) or _COMECA.match(proxima)):
                if resto and not saida and not titulo and not re.search(r"\d", " ".join(resto)):
                    titulo = " ".join(resto)
                    resto.clear()
                elif resto:
                    fecha("")
                if _MES.search(_plano(x)):
                    mes, do_dia = _mes_do_titulo(x), ""
                titulo, secao = titulo or x, "" if not titulo else x
            else:
                if resto and _COMECA.match(x):
                    fecha("")  # a anterior ficou sem um valor legível
                resto.append(x)
            continue
        if resto and _COMECA.match(x) and _COMECA.match(resto[0]):
            fecha("")
        pos = 0
        for v in valores:
            resto.append(x[pos:v.end()].strip())
            fecha(v[0].strip())
            pos = v.end()
        if fim := x[pos:].strip(" .;"):
            saida[-1]["escrito"] += " " + fim  # a data, a forma de pagamento ou o resto do nome depois do valor
            if (d := _DIA.search(fim)) and not _DIA.search(_DINHEIRO.sub(" ", saida[-1]["escrito"][:-len(fim)])):
                saida[-1]["data"] = d[1]
    if resto and (re.search(r"\d", " ".join(resto)) or not saida):
        fecha("")
    for a, b in zip(saida, saida[1:]):
        if not b["data"] and a["data"]:  # aspas ou nada no lugar da data: a de cima, e o sócio confere
            b["data"], b["repetida"], b["mes"] = a["data"], True, b["mes"] or a["mes"]
    return titulo, saida


def _nome_inteiro(quem, escrito):
    """Completa o nome que saiu pela metade: em "cano Hidro Casa", "Casa" é "Hidro Casa". Só quando a linha não está toda em maiúsculas."""
    quem = re.sub(r"(\s+[\d.,/$]+)+$", "", quem)
    m = re.search(rf"(?<!\w){re.escape(quem)}(?!\w)", escrito) if quem and quem[0].isupper() and escrito != escrito.upper() else None
    if not m:
        return quem
    antes = re.search(r"(?<=[a-zà-ÿ] )(?:[A-ZÀ-Þ][a-zà-ÿ]+ )+$", escrito[:m.start()])
    depois = re.match(r"(?: [A-ZÀ-Þ][a-zà-ÿ]+)+(?! ?\w*[A-ZÀ-Þ])", escrito[m.end():])
    return (antes[0] if antes else "") + quem + (depois[0] if depois else "")


def rascunho(anotadas, organizadas, pedacos, foto, hoje, titulo="", herdado=""):
    """Lançamentos prontos para conferir. `duvidas` lista os campos que o sócio precisa olhar."""
    saida = []
    for i, a in enumerate(anotadas):
        t = {c: str((organizadas[i] if i < len(organizadas) else {}).get(c) or "").strip()[:200] for c in ("tipo", "quem", "descricao", "obra", "categoria", "forma")}
        duvidas, valor = set(), centavos(a["valor"])
        t["quem"] = _nome_inteiro(t["quem"], a["escrito"])
        data, certa = dia(a["data"], hoje, a["mes"] or titulo or herdado)
        if not valor or _certeza_de(a["valor"], pedacos) < CERTEZA or re.search(r"\.\d{1,2}$|[.,]$", a["valor"]) or not re.search(r",\d\d$|\.\d{3}$|R\$", a["valor"] if "," in a["valor"] or "." in a["valor"] else a["escrito"]):
            duvidas.add("valor")
        if not certa or a["repetida"] or _certeza_de(a["data"], pedacos) < CERTEZA or (herdado and a["data"].count("/") + a["data"].count("-") < 2):
            duvidas.add("data")
        recebido = _RECEBIDO.search(_plano(a["escrito"] + " " + a["secao"]))
        tipo = "entrada" if recebido else t["tipo"]
        if tipo == "entrada" and not recebido:
            duvidas.add("tipo")  # a folha não diz que foi recebido: trocar uma compra por entrada mudaria o saldo em dobro
        if tipo not in ("entrada", "compra"):
            duvidas.add("tipo")
            tipo = "compra"
        if not t["quem"] or _plano(t["quem"]) not in _plano(a["escrito"]) or min(_certeza_de(p, pedacos) for p in t["quem"].split()) < 0.5:
            duvidas.add("quem")
        if tipo == "compra" and not t["descricao"]:
            duvidas.add("desc")
        parte = a["secao"] + ": " if a["secao"] and _plano(a["secao"]) not in _plano(a["escrito"]) else ""
        saida.append({"foto": foto, "escrito": (parte + a["escrito"])[:300], "tipo": tipo, "data": data, "valor": valor, "quem": t["quem"], "desc": t["descricao"],
                      "obra": obra[1].strip() if (obra := re.match(r"(?i)obra\s*:?\s+(.+)", a["secao"])) else t["obra"] or (t["descricao"] if tipo == "entrada" else ""), "categoria": t["categoria"] if t["categoria"] in CATEGORIAS else "Outros",
                      "forma": t["forma"] if t["forma"] in FORMAS else SEM_FORMA, "duvidas": sorted(duvidas), "parte": a["secao"], "pos": i})
    return saida


# ---------- a IA ----------
def _motor(pasta):
    """Caminho do llama-server. Ele vem compactado dentro do programa e é aberto no primeiro uso."""
    origem = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "app", "ia", "motor.zip")
    with open(origem, "rb") as f:
        destino = os.path.join(pasta, "motor-" + hashlib.sha256(f.read()).hexdigest()[:12])
    for velho in os.listdir(pasta):
        if velho.startswith("motor-") and os.path.join(pasta, velho) != destino:
            shutil.rmtree(os.path.join(pasta, velho), ignore_errors=True)
    with zipfile.ZipFile(origem) as z:
        # refaz o que faltar ou tiver mudado: o antivírus ou o usuário podem ter mexido
        for i in z.infolist():
            c = os.path.join(destino, os.path.basename(i.filename))
            if i.is_dir():
                continue
            dados = z.read(i)
            try:
                with open(c, "rb") as f:
                    igual = f.read() == dados
            except OSError:
                igual = False
            if not igual:
                os.makedirs(destino, exist_ok=True)
                with open(c, "wb") as f:
                    f.write(dados)
    return os.path.join(destino, "llama-server.exe")


def memoria():
    """Memória instalada, em bytes. 0 se não der para saber."""
    try:
        if os.name == "nt":
            class M(ctypes.Structure):
                _fields_ = [("n", ctypes.c_ulong), ("uso", ctypes.c_ulong)] + [(f"v{i}", ctypes.c_ulonglong) for i in range(7)]
            m = M()
            m.n = ctypes.sizeof(m)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.v0
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (OSError, ValueError, AttributeError):
        return 0


class FotoRuim(Erro):
    """O problema é desta foto. As outras continuam."""


class IA:
    def __init__(self, pasta):
        self.pasta = self._casa = os.path.join(pasta, "ia")
        # no pendrive, ao lado do .exe: serve quando o disco do computador está cheio
        self._ao_lado = os.path.join(os.path.dirname(sys.executable), "CaixaAJ-IA") if getattr(sys, "frozen", False) else ""
        if self._ao_lado and not self.pronta() and self.pronta(self._ao_lado):
            self.pasta = self._ao_lado
        self._trava = threading.Lock()
        self._parar = threading.Event()
        self._fio = self._proc = None
        self.etapa, self.erro, self.feito, self.total, self.foto, self.inicio = "", "", 0, 0, (0, 0), 0

    def _caminho(self, a, pasta=""):
        return os.path.join(pasta or self.pasta, a["nome"])

    def pronta(self, pasta=""):
        # o SHA-256 foi conferido ao baixar; aqui basta o tamanho, para a tela não esperar
        return all(os.path.exists(self._caminho(a, pasta)) and os.path.getsize(self._caminho(a, pasta)) == a["tamanho"] for a in MODELO["arquivos"])

    def estado(self):
        return {"pronta": self.pronta(), "etapa": self.etapa, "erro": self.erro, "feito": self.feito, "foto": self.foto, "segundos": round(time.time() - self.inicio) if self.inicio else 0,
                "total": self.total or sum(a["tamanho"] for a in MODELO["arquivos"]), "modelo": MODELO["nome"], "dentro": self.dentro()}

    def dentro(self):
        """A IA inteira veio neste .exe?"""
        tem = embutida.arquivos()
        return all(tem.get(a["nome"], (0, 0))[1] == a["tamanho"] for a in MODELO["arquivos"])

    def guardar(self):
        """Ao abrir: se a IA veio no .exe e ainda não está no computador, guarda. As próximas versões já a encontram."""
        if not self.pronta() and self.dentro():
            self.baixar()

    def _comecar(self, etapa, f, *a):
        with self._trava:
            if self.etapa:
                raise Erro("A IA já está trabalhando. Espere terminar.")
            self.etapa, self.erro = etapa, ""
            self._parar.clear()

        def roda():
            try:
                f(*a)
            except Erro as e:
                self.erro = str(e)
            except Exception:
                logging.exception("falha na IA")
                self.erro = "A IA parou com um erro. Tente de novo."
            finally:
                self.etapa = ""
        self._fio = threading.Thread(target=roda, daemon=True)
        self._fio.start()

    def cancelar(self):
        self._parar.set()
        p = self._proc
        if p:
            p.kill()

    # ---------- baixar ----------
    def baixar(self):
        self._comecar("guardando" if self.dentro() else "baixando", self._baixar)

    def _baixar(self):
        self.total, self.feito = sum(a["tamanho"] for a in MODELO["arquivos"]), 0
        self.pasta = self._casa
        os.makedirs(self.pasta, exist_ok=True)
        for n in os.listdir(self.pasta):  # a IA de uma versão anterior, que ocupa gigabytes e não serve mais
            if re.search(r"\.gguf(\.parte)?$", n) and n.removesuffix(".parte") not in [a["nome"] for a in MODELO["arquivos"]]:
                os.remove(os.path.join(self.pasta, n))
        falta = lambda: 10**9 + sum(a["tamanho"] for a in MODELO["arquivos"] if not os.path.exists(self._caminho(a)))
        if shutil.disk_usage(self.pasta).free < falta():
            try:
                if not self._ao_lado or shutil.disk_usage(os.path.dirname(self._ao_lado)).free < falta():
                    raise OSError
                os.makedirs(self._ao_lado, exist_ok=True)
                self.pasta = self._ao_lado
            except OSError:
                raise Erro(f"Falta espaço no disco. A IA precisa de {falta() / 10**9:.0f} GB livres.") from None
        for a in MODELO["arquivos"]:
            self._um(a)

    def _um(self, a):
        fim, parte = self._caminho(a), self._caminho(a) + ".parte"
        base = self.feito
        if os.path.exists(fim) and os.path.getsize(fim) == a["tamanho"]:
            self.feito = base + a["tamanho"]
            return
        posicao, tamanho = embutida.arquivos().get(a["nome"], (0, 0))
        if tamanho == a["tamanho"]:
            self._copiar(a, parte, posicao)
        else:
            self._da_internet(a, parte, base)
        h = hashlib.sha256()
        with open(parte, "rb") as f:
            while b := f.read(1 << 22):
                h.update(b)
        if h.hexdigest() != a["sha256"]:
            os.remove(parte)
            raise Erro("O arquivo da IA chegou com defeito e foi descartado. Tente de novo.")
        os.replace(parte, fim)

    def _copiar(self, a, parte, posicao):
        falta = a["tamanho"]
        with open(sys.executable, "rb") as de, open(parte, "wb") as f:
            de.seek(posicao)
            while falta and (b := de.read(min(falta, 1 << 22))):
                if self._parar.is_set():
                    raise Erro("A preparação da IA foi pausada.")
                f.write(b)
                falta -= len(b)
                self.feito += len(b)

    def _da_internet(self, a, parte, base):
        for tentativa in range(6):
            tem = os.path.getsize(parte) if os.path.exists(parte) else 0
            if tem > a["tamanho"]:
                os.remove(parte)
                tem = 0
            self.feito = base + tem
            if tem == a["tamanho"]:
                break
            try:
                r = urllib.request.Request(a["url"], headers={"User-Agent": "CaixaAJ", "Range": f"bytes={tem}-"})
                with urllib.request.urlopen(r, timeout=60) as de, open(parte, "ab" if tem else "wb") as f:
                    if tem and de.status != 206:  # o servidor mandou o arquivo inteiro
                        f.truncate(0)
                        self.feito = base
                    while b := de.read(1 << 20):
                        if self._parar.is_set():
                            raise Erro("Download pausado. O que já veio está guardado.")
                        f.write(b)
                        self.feito += len(b)
            except (OSError, urllib.error.URLError) as e:
                logging.warning("download da IA: %s", e)
                if self._parar.wait(min(2 ** tentativa, 20)):
                    raise Erro("Download pausado. O que já veio está guardado.") from None
        if not os.path.exists(parte) or os.path.getsize(parte) != a["tamanho"]:
            raise Erro("A internet caiu durante o download. Tente de novo: ele continua de onde parou.")

    # ---------- ler ----------
    def ler(self, fotos, pronto):
        """fotos: [(código, jpeg)]. Chama pronto(código, lido, erro) depois de cada uma, para nada se perder se o programa fechar."""
        if not self.pronta():
            raise Erro("Baixe a IA antes de ler o manuscrito.")
        if 0 < memoria() < MEMORIA:
            raise Erro("Este computador tem pouca memória para a IA. Ela precisa de 4 GB. Use o computador do outro sócio ou preencha à mão.")
        self._comecar("lendo", self._ler, fotos, pronto)

    def _ler(self, fotos, pronto):
        self.foto, self.inicio, titulo = (0, len(fotos)), time.time(), ""
        try:
            for n, (h, jpeg) in enumerate(fotos, 1):
                self.foto = (n, len(fotos))
                lido, erro = None, ""
                try:
                    lido = self._uma(h, jpeg, titulo)
                    titulo = lido["titulo"] or titulo
                except FotoRuim as e:
                    erro = str(e)
                if self._parar.is_set():
                    raise Erro("Leitura cancelada. As fotos que já foram lidas continuam no rascunho.")
                pronto(h, lido, erro)
        finally:
            self._desligar()

    def _ligar(self, modelo, olhos=None):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            porta = s.getsockname()[1]
        chave = secrets.token_hex(16)
        registro = open(os.path.join(self.pasta, "motor.log"), "wb")
        try:
            self._proc = subprocess.Popen(
                [_motor(self.pasta), "-m", modelo, *(["--mmproj", olhos] if olhos else []), "-c", "8192", "-np", "1", "-t", str(max(2, min(8, (os.cpu_count() or 4) // 2 if (os.cpu_count() or 4) > 4 else os.cpu_count() or 4))),
                 "--host", "127.0.0.1", "--port", str(porta), "--jinja", "--no-webui", "--cache-ram", "0"],
                stdin=subprocess.DEVNULL, stdout=registro, stderr=subprocess.STDOUT, env={**os.environ, "LLAMA_API_KEY": chave},
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
        except OSError:
            logging.exception("motor da IA")
            raise Erro("Não consegui abrir a IA. O antivírus pode ter bloqueado.") from None
        finally:
            registro.close()
        limite = time.monotonic() + 300
        while time.monotonic() < limite and self._proc.poll() is None:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{porta}/health", timeout=3):
                    return porta, chave
            except OSError:
                time.sleep(0.5)
        self._desligar()
        if self._parar.is_set():
            raise Erro("Leitura cancelada.")
        raise Erro("A IA não abriu neste computador. Pode faltar memória: feche outros programas e tente de novo.")

    def _desligar(self):
        p, self._proc = self._proc, None
        if p:
            p.kill()
            p.wait(10)

    def _pergunta(self, modelo, olhos, conteudo, **k):
        """Liga uma das IAs, faz uma pergunta e desliga. Uma de cada vez, para caber em 4 GB de memória."""
        porta, chave = self._ligar(modelo, olhos)
        corpo = {"messages": [{"role": "user", "content": conteudo}], "temperature": 0, "logprobs": True, "top_logprobs": 1, "chat_template_kwargs": {"enable_thinking": False}, **k}
        r = urllib.request.Request(f"http://127.0.0.1:{porta}/v1/chat/completions", json.dumps(corpo).encode(),
                                   {"Content-Type": "application/json", "Authorization": "Bearer " + chave})
        try:
            with urllib.request.urlopen(r, timeout=PRAZO) as x:
                e = json.load(x)["choices"][0]
        except OSError:
            if self._parar.is_set():
                raise Erro("Leitura cancelada.") from None
            logging.exception("leitura do manuscrito")
            raise Erro("A IA parou no meio da leitura. Feche outros programas e tente de novo.") from None
        finally:
            self._desligar()
        if e.get("finish_reason") == "length":
            raise FotoRuim("A folha tem linhas demais para uma foto só. Fotografe em partes.")
        return e["message"]["content"], (e.get("logprobs") or {}).get("content") or []

    def _uma(self, h, jpeg, anterior=""):
        leitor, olhos, organiza = (self._caminho(a) for a in MODELO["arquivos"])
        im = Image.open(io.BytesIO(jpeg))
        if max(im.size) > LADO:
            im.thumbnail((LADO, LADO))
            b = io.BytesIO()
            im.convert("RGB").save(b, "JPEG", quality=92)
            jpeg = b.getvalue()
        texto, pedacos = self._pergunta(leitor, olhos, [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()}}], max_tokens=3000)
        texto = _limpo(texto)
        if len(re.findall(r"\d", texto)) < 3:
            return {"folha": "outro", "titulo": "", "total": 0, "saldos": [], "itens": []}
        if re.search(r"(?i)cupom fiscal|nota fiscal|nfc-?e|danfe|\bcnpj\b|consumidor", texto):
            return {"folha": "nota", "titulo": "", "total": 0, "saldos": [], "itens": []}
        titulo, anotadas = anotacoes(texto)
        total = next((centavos(a["valor"]) for a in anotadas if _TOTAL.search(_plano(a["escrito"]))), 0)
        anotadas = [a for a in anotadas if not _TOTAL.search(_plano(a["escrito"]))]
        # o saldo não precisa de quem nem de descrição, e sai antes para não confundir quem organiza
        crus, saldos, total = separa_saldos([{"escrito": a["escrito"], "valor": centavos(a["valor"]), "data": dia(a["data"], date.today(), a["mes"] or titulo)[0], "a": a} for a in anotadas], [], total)
        anotadas, lido = [x["a"] for x in crus], []
        if anotadas:
            lista = "\n".join(f"{n}. " + (f"[{a['secao'] or titulo}] " if a["secao"] or titulo else "") + a["escrito"] for n, a in enumerate(anotadas, 1))
            r, _ = self._pergunta(organiza, None, PEDIDO + lista, max_tokens=4500, response_format={"type": "json_schema", "json_schema": {"name": "anotacoes", "schema": _esquema(len(anotadas)), "strict": True}})
            lido = json.loads(r)["anotacoes"]
        # folha sem título costuma continuar a anterior: o mês e o ano vêm de lá, e o sócio confere
        herdado = anterior if not any(a["mes"] for a in anotadas) else ""
        itens = rascunho(anotadas, lido, pedacos, h, date.today(), titulo, herdado)
        return {"folha": "manuscrito", "titulo": next((a["mes"] for a in anotadas[::-1] if a["mes"]), titulo)[:100], "total": total, "saldos": saldos, "itens": itens}
