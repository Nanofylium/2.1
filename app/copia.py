"""Cópia entre os bancos de dados dos sócios.

Cada computador tem o banco completo. Este módulo leva de um para o outro o que
falta em cada lado. Aqui passa só texto cifrado: a conferência das assinaturas
acontece no programa de cada sócio, em nuvem.py.
"""
import http.client
import json
import logging
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

PAGINA = 500
PRAZO = 300  # pelos retransmissores, uma foto grande leva minutos. Se o outro sair, a ligação fecha antes disso
INTERVALO = 5
_direto = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Recusado(Exception):
    pass


class Banco:
    def __init__(self, porta, email, senha):
        self.base, self.email, self.senha = f"http://127.0.0.1:{porta}/api/collections", email, senha
        self.token, self.tem, self.desde = None, {"registros": {}, "fotos": {}}, {}

    def _http(self, metodo, caminho, corpo=None):
        r = urllib.request.Request(self.base + caminho, method=metodo, data=None if corpo is None else json.dumps(corpo).encode(),
                                   headers={"Content-Type": "application/json", **({"Authorization": self.token} if self.token else {})})
        try:
            with _direto.open(r, timeout=PRAZO) as x:
                return json.loads(x.read())
        except urllib.error.HTTPError as e:
            raise Recusado(e.code) from None

    def entrar(self):
        if not self.token:
            self.token = self._http("POST", "/users/auth-with-password", {"identity": self.email, "password": self.senha})["token"]

    def _lista(self, tabela, filtro, campos):
        pagina = 1
        while True:
            q = urllib.parse.urlencode({"page": pagina, "perPage": PAGINA, "sort": "created,id", "skipTotal": 1, "filter": filtro, "fields": campos})
            itens = self._http("GET", f"/{tabela}/records?{q}")["items"]
            yield from itens
            if len(itens) < PAGINA:
                return
            pagina += 1

    def atualizar(self, tabela):
        """Anota os códigos novos, na ordem em que entraram."""
        desde = self.desde.get(tabela)
        for i in self._lista(tabela, f"created >= '{desde}'" if desde else "", "hash,created"):
            self.tem[tabela][i["hash"]] = True
            # volta um minuto para não perder o que entrou ao mesmo tempo
            quando = datetime.fromisoformat(i["created"].replace("Z", "+00:00")) - timedelta(minutes=1)
            self.desde[tabela] = max(self.desde.get(tabela, ""), quando.strftime("%Y-%m-%d %H:%M:%S.000Z"))

    def ler(self, tabela, h):
        return next(self._lista(tabela, f"hash = '{h}'", "hash,dados"))["dados"]

    def gravar(self, tabela, h, dados):
        try:
            self._http("POST", f"/{tabela}/records", {"hash": h, "dados": dados})
        except Recusado as e:
            # recusa por já existir: o outro lado pode ter copiado na mesma hora
            if e.args[0] != 400 or next(self._lista(tabela, f"hash = '{h}'", "hash"), None) is None:
                raise
        self.tem[tabela][h] = True


def igualar(a, b, copiou=lambda: None):
    """Deixa os dois bancos com os mesmos itens."""
    for x in (a, b):
        x.entrar()
    # Os registros são listados antes das fotos: assim, todo registro copiado já tem a foto dele do outro lado.
    for tabela in ("registros", "fotos"):
        for x in (a, b):
            x.atualizar(tabela)
    for de, para in ((a, b), (b, a)):
        for tabela in ("fotos", "registros"):
            for h in [h for h in de.tem[tabela] if h not in para.tem[tabela]]:
                para.gravar(tabela, h, de.ler(tabela, h))
                copiou()


class Copiador(threading.Thread):
    """Tenta sempre, em segundo plano, com um dos outros computadores."""
    def __init__(self, rede, destino, cfg):
        super().__init__(daemon=True)
        self.rede, self.destino, self.cfg = rede, destino, cfg
        self.a = self.b = None
        self.ligado, self.copiados, self.parar = False, 0, threading.Event()

    def iguais(self):
        """Códigos que os dois lados já têm."""
        a, b = self.a, self.b
        return [h for t in a.tem for h in list(a.tem[t]) if h in b.tem[t]]

    def _copiou(self):
        self.copiados += 1

    def run(self):
        porta = a = b = None
        while not self.parar.is_set():
            try:
                porta = porta or self.rede.ponte(self.destino)
                if not a:
                    a, b = (Banco(p, self.cfg["email"], self.cfg["senha"]) for p in (self.rede.porta, porta))
                igualar(a, b, self._copiou)
                self.a, self.b, self.ligado = a, b, True
            except (OSError, http.client.HTTPException, Recusado, TimeoutError):
                a, self.ligado = None, False  # o outro pode ter voltado com outro banco: relê tudo
            except Exception:
                logging.exception("falha na cópia entre os computadores")
                a, self.ligado = None, False
            self.parar.wait(INTERVALO)
