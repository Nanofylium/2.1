"""Leitura de manuscritos por uma IA aberta que roda neste computador. A foto não sai daqui.

O programa traz o motor (llama.cpp). O modelo pesa alguns gigabytes e é baixado uma vez, com conferência
do SHA-256. A IA só escreve um rascunho: quem grava é o sócio, depois de conferir com a foto.
"""
import base64
import ctypes
import hashlib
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
from datetime import date

from . import embutida
from .livro import CATEGORIAS, VALOR_MAXIMO, Erro

_HF = "https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/e87f176479d0855a907a41277aca2f8ee7a09523/"
MODELO = {  # Apache-2.0. A revisão e o SHA-256 são fixos: o arquivo só serve se for exatamente o que foi testado
    "nome": "Qwen3.5-4B",
    "arquivos": [  # o modelo e, depois, a parte que enxerga
        {"nome": "Qwen3.5-4B-Q4_K_M.gguf", "url": _HF + "Qwen3.5-4B-Q4_K_M.gguf", "tamanho": 2740937888, "sha256": "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4"},
        {"nome": "Qwen3.5-4B-mmproj-F16.gguf", "url": _HF + "mmproj-F16.gguf", "tamanho": 672423616, "sha256": "cd88edcf8d031894960bb0c9c5b9b7e1fea6ebee02b9f7ce925a00d12891f864"},
    ],
}
PRAZO = 1800  # segundos por foto: um computador simples lê devagar
MEMORIA = 7 * 10**9
CERTEZA = 0.9  # abaixo disto, o campo aparece destacado
FORMAS = ("Pix", "Transferência", "Boleto", "Dinheiro", "Cheque", "Cartão de débito", "Cartão de crédito")
SEM_FORMA = "Não informada"
MESES = ("janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")

_T = {"type": "string"}
CAMPOS = ("secao", "escrito", "data", "tipo", "quem", "descricao", "obra", "categoria", "forma", "valor")
ESQUEMA = {"type": "object", "required": ["folha", "titulo", "lancamentos", "total", "saldos"], "properties": {
    "folha": {"enum": ["manuscrito", "nota", "outro"]}, "titulo": _T, "total": _T,
    "saldos": {"type": "array", "items": {"type": "object", "required": ["data", "valor"], "properties": {"data": _T, "valor": _T}}}, "lancamentos": {"type": "array", "items": {
    "type": "object", "required": list(CAMPOS), "properties": {
        **{c: _T for c in CAMPOS}, "tipo": {"enum": ["entrada", "compra", "incerto"]},
        "categoria": {"enum": [*CATEGORIAS, ""]}, "forma": {"enum": [*FORMAS, ""]}}}}}}
PEDIDO = """A foto mostra um manuscrito com o controle de dinheiro de uma pequena empresa de construção, em português do Brasil.
A folha pode estar desarrumada: partes em lugares diferentes, duas colunas, setas, anotações na margem ou tortas. Procure na folha inteira e leia uma parte de cada vez.
Em folha, diga o que a foto mostra: "manuscrito"; "nota" para nota fiscal ou cupom impresso; "outro" para o que não tem relação com dinheiro. Em "nota" e "outro", deixe lancamentos vazio.
Em total, copie o total geral, se estiver escrito no fim. Senão, deixe vazio.
Em saldos, ponha cada valor que o papel diz haver no caixa em uma data, como "valor no caixa" ou "saldo". Saldo não é lançamento.
Em titulo, copie o título geral da folha, como o mês e o ano. Se não houver, deixe vazio.
Em lancamentos, ponha cada compra, pagamento ou recebimento, uma vez só. Uma anotação pode ocupar várias linhas do papel: junte tudo até o valor dela. Não invente, não some e não pule nenhuma. Títulos e totais não são lançamentos.
Se a primeira ou a última anotação estiver pela metade, porque continua em outra folha, copie a parte que aparece.
- secao: o título da parte da folha em que a anotação está, como a data, o mês ou a obra. Se não houver, deixe vazio.
- escrito: a anotação inteira, exatamente como está no papel.
- data: dia/mês/ano. Se a data, o mês ou o ano só aparece no título da parte ou da folha, use o de lá. Se houver aspas ou "idem" no lugar da data, repita a de cima. Se não der para saber, deixe vazio.
- tipo: "entrada" para dinheiro que a empresa recebeu; "compra" para dinheiro que saiu; "incerto" se não der para saber.
- quem: a pessoa, loja ou empresa que pagou ou recebeu.
- descricao: o que foi comprado ou o motivo.
- obra: a obra ou o serviço, se estiver escrito na linha ou no título da parte. Senão, vazio.
- categoria: o tipo de gasto, só para compra. Senão, vazio.
- forma: como foi pago, se estiver escrito. Senão, vazio.
- valor: o número exatamente como está escrito. O cifrão pode encostar no número: não o confunda com um algarismo. Se a borda da foto cortar o valor, copie só o que aparece."""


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


def _certezas(pedacos):
    """Menor certeza da IA em cada campo de cada lançamento, pelos pedaços de texto que ela escreveu."""
    texto, pos = "", []
    for p in pedacos:
        pos.append((len(texto), p["logprob"]))
        texto += p["token"]
    saida = []
    for m in re.finditer(r'"(%s)"\s*:\s*"((?:[^"\\]|\\.)*)"' % "|".join(CAMPOS), texto):
        if m[1] == CAMPOS[0] or not saida:
            saida.append({})
        saida[-1][m[1]] = min((2.718281828 ** p for a, p in pos if m.start(2) <= a < m.end(2)), default=1.0)
    return saida


def _plano(t):
    return "".join(c for c in unicodedata.normalize("NFD", t.casefold()) if unicodedata.category(c) != "Mn")


def rascunho(lidos, certezas, foto, hoje, titulo="", herdado=""):
    """Lançamentos prontos para conferir. `duvidas` lista os campos que o sócio precisa olhar."""
    saida = []
    for i, x in enumerate(lidos):
        certeza = certezas[i] if len(certezas) == len(lidos) else {}
        t = {c: str(x.get(c) or "").strip()[:200] for c in CAMPOS}
        if not any(t[c] for c in ("escrito", "data", "quem", "valor")):
            continue
        if not re.search(r"\d", t["valor"]) and (not t["escrito"] or _plano(t["escrito"]) in (_plano(titulo), _plano(t["secao"]))):
            continue  # a IA às vezes repete o título como se fosse uma linha
        if not re.search(r"\d", t["data"]):  # a data pode estar só no alto da parte
            t["data"] = (re.findall(r"(?<!\d)\d{1,2}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*(?:20)?\d\d(?!\d)", t["secao"]) or [t["data"]])[0]
        valor, (data, certa) = centavos(t["valor"]), dia(t["data"], hoje, f"{t['secao']} {titulo} {herdado}")
        duvidas = {c for c, p in certeza.items() if p < CERTEZA}
        # o valor e o dia têm de aparecer na cópia da linha; se não aparecem, uma das duas leituras está errada
        so = lambda v: re.sub(r"\D", "", v)
        if not valor or not re.fullmatch(r"(?i)\s*(r?\$)?\s*[\d.,]+(\s*reais)?\s*", t["valor"]) or so(t["valor"]) not in so(t["escrito"]):
            duvidas.add("valor")
        if re.search(r"\.\d{1,2}$|[.,]$", t["valor"]):
            duvidas.add("valor")  # "1.00" tanto é um real quanto 1.000 cortado pela borda
        if not certa or not re.search(r"(?<!\d)0?%d(?!\d)" % int(data[8:]), t["escrito"] + " " + t["secao"] + " " + titulo):
            duvidas.add("data")
        tipo = t["tipo"] if t["tipo"] in ("entrada", "compra") else "compra"
        if t["tipo"] not in ("entrada", "compra"):
            duvidas.add("tipo")
        if not t["quem"]:
            duvidas.add("quem")
        if tipo == "compra" and not t["descricao"]:
            duvidas.add("desc")
        nomes = {"descricao": "desc"}
        parte = t["secao"] + ": " if t["secao"] and _plano(t["secao"]) != _plano(titulo) else ""
        saida.append({"foto": foto, "escrito": (parte + t["escrito"])[:300], "tipo": tipo, "data": data, "valor": valor, "quem": t["quem"], "desc": t["descricao"],
                      "obra": t["obra"] or (t["descricao"] if tipo == "entrada" else ""), "categoria": t["categoria"] if t["categoria"] in CATEGORIAS else "Outros",
                      "forma": t["forma"] if t["forma"] in FORMAS else SEM_FORMA,
                      "duvidas": sorted({nomes.get(d, d) for d in duvidas} & {"valor", "data", "tipo", "quem", "desc"}), "parte": t["secao"], "pos": i})
    return saida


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
        self.pasta = os.path.join(pasta, "ia")
        self._trava = threading.Lock()
        self._parar = threading.Event()
        self._fio = self._proc = None
        self.etapa, self.erro, self.feito, self.total, self.foto, self.inicio = "", "", 0, 0, (0, 0), 0

    def _caminho(self, a):
        return os.path.join(self.pasta, a["nome"])

    def pronta(self):
        # o SHA-256 foi conferido ao baixar; aqui basta o tamanho, para a tela não esperar
        return all(os.path.exists(self._caminho(a)) and os.path.getsize(self._caminho(a)) == a["tamanho"] for a in MODELO["arquivos"])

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
        os.makedirs(self.pasta, exist_ok=True)
        self.total, self.feito = sum(a["tamanho"] for a in MODELO["arquivos"]), 0
        falta = sum(a["tamanho"] for a in MODELO["arquivos"] if not os.path.exists(self._caminho(a)))
        if shutil.disk_usage(self.pasta).free < falta + 10**9:
            raise Erro(f"Falta espaço no disco. A IA precisa de {falta / 10**9 + 1:.0f} GB livres.")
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
            raise Erro("Este computador tem pouca memória para a IA. Ela precisa de 8 GB. Use o computador do outro sócio ou preencha à mão.")
        self._comecar("lendo", self._ler, fotos, pronto)

    def _ler(self, fotos, pronto):
        self.foto, self.inicio, titulo = (0, len(fotos)), time.time(), ""
        porta, chave = self._ligar()
        try:
            for n, (h, jpeg) in enumerate(fotos, 1):
                self.foto = (n, len(fotos))
                lido, erro = None, ""
                try:
                    lido = self._uma(porta, chave, h, jpeg, titulo)
                    titulo = lido["titulo"] or titulo
                except FotoRuim as e:
                    erro = str(e)
                if self._parar.is_set():
                    raise Erro("Leitura cancelada. As fotos que já foram lidas continuam no rascunho.")
                pronto(h, lido, erro)
        finally:
            self._desligar()

    def _ligar(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            porta = s.getsockname()[1]
        chave = secrets.token_hex(16)
        modelo, olhos = (self._caminho(a) for a in MODELO["arquivos"])
        registro = open(os.path.join(self.pasta, "motor.log"), "wb")
        try:
            self._proc = subprocess.Popen(
                [_motor(self.pasta), "-m", modelo, "--mmproj", olhos, "-c", "12288", "-np", "1", "-t", str(max(2, min(8, (os.cpu_count() or 4) // 2 if (os.cpu_count() or 4) > 4 else os.cpu_count() or 4))),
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

    def _uma(self, porta, chave, h, jpeg, anterior=""):
        corpo = {"messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()}}, {"type": "text", "text": PEDIDO}]}],
            "temperature": 0, "max_tokens": 5000, "logprobs": True, "top_logprobs": 1, "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {"type": "json_schema", "json_schema": {"name": "lancamentos", "schema": ESQUEMA, "strict": True}}}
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
        if e.get("finish_reason") == "length":
            raise FotoRuim("A folha tem linhas demais para uma foto só. Fotografe em partes.")
        lido = json.loads(e["message"]["content"])
        titulo = lido.get("titulo") or ""
        # folha sem título costuma continuar a anterior: o mês e o ano vêm de lá, e o sócio confere
        herdado = anterior if not re.search("|".join(k[:3] for k in MESES) + r"|20\d\d", _plano(titulo)) else ""
        itens = rascunho(lido["lancamentos"], _certezas((e.get("logprobs") or {}).get("content") or []), h, date.today(), titulo, herdado)
        if herdado:
            for x in itens:
                if x["data"][:4] not in x["escrito"] and "data" not in x["duvidas"]:
                    x["duvidas"] = sorted([*x["duvidas"], "data"])
        saldos = [{"data": dia(x["data"], date.today(), titulo)[0], "valor": centavos(x["valor"])} for x in lido.get("saldos") or [] if centavos(x["valor"])]
        itens, saldos, total = separa_saldos(itens, saldos, centavos(lido.get("total")))
        return {"folha": lido.get("folha") or "manuscrito", "titulo": titulo[:100], "total": total, "saldos": saldos, "itens": itens}
