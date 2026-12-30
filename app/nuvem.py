"""Envio automático pelo servidor dos sócios (PocketBase).

O servidor só recebe dados cifrados com uma chave que ele não conhece. Tudo que
chega dele passa pela mesma conferência de assinaturas de um arquivo recebido.
"""
import base64
import gzip
import http.client
import json
import logging
import os
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .livro import Erro, anexo

PAGINA = 200
RESPOSTA_MAXIMA = 700 * 1024 * 1024
PREFIXO = "AJ1."


class SemConexao(Erro):
    pass


class _Recusado(Exception):
    def __init__(self, codigo):
        self.codigo = codigo


class _SemDesvio(urllib.request.HTTPRedirectHandler):
    """Não segue desvios, para a senha nunca ir a outro endereço."""
    def redirect_request(self, *a):
        return None


def endereco(url):
    if re.fullmatch(r"p2p://[0-9a-f]{64}", str(url)):
        return url  # computador de um dos sócios, pela ligação direta
    u = urllib.parse.urlsplit(str(url).strip())
    local = u.hostname in ("127.0.0.1", "localhost")
    if not u.hostname or u.username or u.query or u.fragment or u.path not in ("", "/") or not (u.scheme == "https" or (local and u.scheme == "http")):
        raise Erro("Use o endereço do servidor começando com https://, sem nada depois do domínio.")
    return f"{u.scheme}://{u.netloc}"


def novo_codigo(url, email, senha):
    dados = {"url": endereco(url), "email": str(email).strip(), "senha": str(senha), "chave": os.urandom(32).hex()}
    return PREFIXO + base64.urlsafe_b64encode(json.dumps(dados).encode()).decode()


def abrir_codigo(codigo):
    try:
        c = re.sub(r"\s", "", str(codigo))
        if not c.startswith(PREFIXO):
            raise ValueError
        d = json.loads(base64.urlsafe_b64decode(c[len(PREFIXO):]))
        if set(d) != {"url", "email", "senha", "chave"} or not all(isinstance(v, str) for v in d.values()) or len(bytes.fromhex(d["chave"])) != 32:
            raise ValueError
    except (ValueError, TypeError):
        raise Erro("O código de conexão está incompleto ou errado.") from None
    return {**d, "url": endereco(d["url"])}


class Nuvem:
    def __init__(self, livro, servidor=None):
        self.livro = livro
        self.servidor = servidor
        self._ponte = None
        self._abrindo = threading.Lock()
        self.direto = urllib.request.build_opener(_SemDesvio, urllib.request.ProxyHandler({}))
        self.trava = threading.Lock()
        self.token = None
        self.abridor = urllib.request.build_opener(_SemDesvio)
        livro.db.execute("CREATE TABLE IF NOT EXISTS na_nuvem(hash TEXT PRIMARY KEY)")

    # ---------- conexão ----------
    def codigo(self):
        return self.livro._config("nuvem", "")

    def conectar(self, codigo):
        """Testa o acesso e só então guarda o código."""
        self._entrar(abrir_codigo(codigo))
        with self.livro.trava, self.livro._transacao():
            if codigo != self.codigo():
                self.livro.db.execute("DELETE FROM na_nuvem")
                self.livro._gravar_config("nuvem_desde", "")
            self.livro._gravar_config("nuvem", codigo)

    def desconectar(self):
        with self.trava:
            self.livro._gravar_config("nuvem", "")
            self.token = None
        with self._abrindo:
            if self._ponte:
                self._ponte.fechar()
                self._ponte = None

    def neste_computador(self):
        c = self.codigo()
        return bool(c and self.servidor and abrir_codigo(c)["url"] == self.servidor.url())

    def direta(self):
        c = self.codigo()
        return bool(c) and abrir_codigo(c)["url"].startswith("p2p://")

    def _base(self, conta):
        """Endereço para os pedidos: o servidor daqui, a ligação com o outro sócio ou o servidor alugado."""
        if not conta["url"].startswith("p2p://"):
            return conta["url"], self.abridor
        if self.servidor and conta["url"] == self.servidor.url():
            return self.servidor.endereco(), self.direto
        from .ligacao import Ponte
        destino = conta["url"][6:]
        with self._abrindo:
            if self._ponte and self._ponte.destino != destino:
                self._ponte.fechar()
                self._ponte = None
            if not self._ponte:
                self._ponte = Ponte(destino, conta["senha"])
            return f"http://127.0.0.1:{self._ponte.porta}", self.direto

    def _http(self, conta, metodo, caminho, corpo=None):
        cab = {"Content-Type": "application/json"}
        if self.token:
            cab["Authorization"] = self.token
        try:
            base, abridor = self._base(conta)
        except Exception:
            logging.exception("a ligação direta não abriu")
            raise SemConexao("Sem conexão com o computador do outro sócio. O envio será feito depois.") from None
        r = urllib.request.Request(base + caminho, method=metodo, headers=cab,
                                   data=None if corpo is None else json.dumps(corpo).encode())
        try:
            with abridor.open(r, timeout=40) as resp:
                bruto = resp.read(RESPOSTA_MAXIMA + 1)
            if len(bruto) > RESPOSTA_MAXIMA:
                raise Erro("O servidor enviou uma resposta grande demais.")
            return json.loads(bruto)
        except urllib.error.HTTPError as e:
            raise _Recusado(e.code) from None
        except (OSError, ValueError, http.client.HTTPException):
            if conta["url"].startswith("p2p://"):
                raise SemConexao("Sem conexão com o computador que serve de servidor. Ele pode estar desligado. O envio será feito depois.") from None
            raise SemConexao("Sem conexão com o servidor. O envio será feito depois.") from None

    def _entrar(self, conta):
        self.token = None
        try:
            r = self._http(conta, "POST", "/api/collections/users/auth-with-password", {"identity": conta["email"], "password": conta["senha"]})
            self.token = r["token"]
        except _Recusado as e:
            if e.codigo in (400, 401, 403, 404):
                raise Erro("O servidor recusou o acesso. Confira o endereço, o e-mail e a senha do servidor.") from None
            raise SemConexao("O servidor não está respondendo direito. O envio será feito depois.") from None
        except (KeyError, TypeError):
            raise Erro("Este endereço não é um servidor do Caixa AJ.") from None

    def _pedir(self, conta, *a):
        if not self.token:
            self._entrar(conta)
        try:
            return self._http(conta, *a)
        except _Recusado as e:
            if e.codigo not in (401, 403):
                raise
        self._entrar(conta)  # o acesso vence de tempos em tempos
        return self._http(conta, *a)

    # ---------- cifra ----------
    @staticmethod
    def _cifrar(chave, h, dados):
        nonce = os.urandom(12)
        return base64.b64encode(nonce + AESGCM(chave).encrypt(nonce, gzip.compress(dados), h.encode())).decode()

    @staticmethod
    def _decifrar(chave, h, texto):
        try:
            b = base64.b64decode(texto, validate=True)
            return gzip.decompress(AESGCM(chave).decrypt(b[:12], b[12:], h.encode()))
        except (InvalidTag, ValueError, TypeError, OSError, EOFError):
            raise Erro("O servidor tem dados que não conferem com a chave dos sócios.") from None

    # ---------- sincronização ----------
    def sincronizar(self, confirmar=False):
        """Recebe e depois envia. Devolve o mesmo resultado de Livro.importar."""
        if not self.codigo():
            return {"novos": 0}
        with self.trava:
            conta = abrir_codigo(self.codigo())
            chave = bytes.fromhex(conta["chave"])
            try:
                r = self._receber(conta, chave, confirmar)
                if "confirmar" not in r:
                    self._enviar(conta, chave)
                return r
            except _Recusado as e:
                if e.codigo >= 500 or e.codigo == 429:
                    raise SemConexao("O servidor não está respondendo direito. O envio será feito depois.") from None
                raise Erro("O servidor recusou a troca de dados.") from None

    def _lista(self, conta, tabela, filtro):
        pagina = 1
        while True:
            q = urllib.parse.urlencode({"page": pagina, "perPage": PAGINA, "sort": "created,id", "skipTotal": 1, "filter": filtro, "fields": "hash,dados,created"})
            itens = self._pedir(conta, "GET", f"/api/collections/{tabela}/records?{q}")["items"]
            yield from itens
            if len(itens) < PAGINA:
                return
            pagina += 1

    def _receber(self, conta, chave, confirmar):
        livro = self.livro
        with livro.trava:
            tenho = {h for (h,) in livro.db.execute("SELECT hash FROM registros")}
            marcados = {h for (h,) in livro.db.execute("SELECT hash FROM na_nuvem")}
        desde = livro._config("nuvem_desde", "")
        novos, vistos, ultimo = [], [], desde
        for i in self._lista(conta, "registros", f"created >= '{desde}'" if desde else ""):
            h = i["hash"]
            ultimo = max(ultimo, i["created"])
            if h not in marcados:
                vistos.append(h)
            if h not in tenho:
                novos.append(json.loads(self._decifrar(chave, h, i["dados"])))
        resultado = {"novos": 0, "avisos": [], "recebidos": []}
        if novos:
            fotos = {}
            for r in novos:
                nota = anexo(json.loads(r["corpo"])["dados"])
                if nota and livro.foto(nota) is None and nota not in fotos:
                    achada = next(self._lista(conta, "fotos", f"hash = '{self._hash(nota)}'"), None)
                    if achada:
                        fotos[nota] = base64.b64encode(self._decifrar(chave, nota, achada["dados"])).decode()
            resultado = livro.importar_registros([(r["corpo"], r["assinatura"]) for r in novos], fotos, confirmar)
            if "confirmar" in resultado:
                return resultado
        with livro.trava, livro._transacao():
            livro.db.executemany("INSERT OR IGNORE INTO na_nuvem VALUES(?)", [(h,) for h in vistos])
            if ultimo:
                # volta um minuto para não perder o que entrou ao mesmo tempo
                margem = datetime.fromisoformat(ultimo.replace("Z", "+00:00")) - timedelta(minutes=1)
                livro._gravar_config("nuvem_desde", margem.strftime("%Y-%m-%d %H:%M:%S.000Z"))
        return resultado

    @staticmethod
    def _hash(h):
        if not re.fullmatch(r"[0-9a-f]{64}", str(h)):
            raise Erro("O servidor enviou dados inválidos.")
        return h

    def _enviar(self, conta, chave):
        livro = self.livro
        with livro.trava:
            if livro.verificar():
                raise Erro("O histórico está adulterado e não pode ser enviado.")
            faltam = livro.db.execute("SELECT hash,corpo,assinatura FROM registros WHERE hash NOT IN (SELECT hash FROM na_nuvem)").fetchall()
        faltam = [(json.loads(c), h, c, a) for h, c, a in faltam]
        faltam.sort(key=lambda x: (x[0]["em"], x[0]["corrente"], x[0]["n"]))
        for r, h, corpo, ass in faltam:
            nota = anexo(r["dados"])
            if nota:
                self._gravar(conta, "fotos", nota, self._cifrar(chave, nota, livro.foto(nota)))
            self._gravar(conta, "registros", h, self._cifrar(chave, h, json.dumps({"corpo": corpo, "assinatura": ass}).encode()))
            with livro.trava:
                livro.db.execute("INSERT OR IGNORE INTO na_nuvem VALUES(?)", (h,))

    def _gravar(self, conta, tabela, h, dados):
        try:
            self._pedir(conta, "POST", f"/api/collections/{tabela}/records", {"hash": h, "dados": dados})
        except _Recusado as e:
            # recusa por já existir: acontece se a resposta anterior se perdeu
            if e.codigo != 400 or next(self._lista(conta, tabela, f"hash = '{h}'"), None) is None:
                raise
