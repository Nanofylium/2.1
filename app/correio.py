"""Cópia cifrada na rede: os dados sobrevivem aos computadores.

Usa o Nostr, uma rede social aberta. Cada registro, foto e relatório vira uma
publicação em vários servidores públicos, cifrada antes de sair daqui. Quem tem o
código de conexão acha as publicações e lê; os outros veem só que existem. Serve
para trocar registros sem os dois computadores ligados juntos e para recuperar
tudo em um computador novo. O que um servidor apagar é publicado de novo.
"""
import asyncio
import base64
import hashlib
import hmac
import http.client
import json
import logging
import os
import re
import sqlite3
import threading
import time
from datetime import timedelta

import nostr_sdk as ns
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .copia import Banco, Recusado
from .livro import INICIO, Erro, anexo
from .nuvem import Nuvem, abrir_codigo

SERVIDORES = ["wss://nos.lol", "wss://relay.primal.net", "wss://relay.nostr.net", "wss://nostr.mom"]
TIPO = ns.Kind(30078)  # dados de aplicativos: publicar de novo com o mesmo nome substitui, sem duplicar
DIA = 86400
CONFERIR = 7 * DIA  # de quanto em quanto tempo confere se cada item continua em cada servidor
PRIMEIRA = DIA  # a primeira conferência vem cedo: há servidor que aceita e descarta logo depois
MINIMO = 2  # em quantos servidores um item precisa estar para contar como guardado
DESISTIR = 20  # rodadas procurando uma foto antes de seguir sem ela
PEDACO = 24 * 1024
COPIAS_FOTO = 4
INTERVALO = 30
PRAZO = timedelta(seconds=20)
FALHAS = (OSError, http.client.HTTPException, Recusado, TimeoutError)


class Caixa:
    """Nomes, cifra e assinatura das publicações, tudo tirado do código de conexão."""
    def __init__(self, chave):
        parte = lambda nome: hmac.new(chave, b"caixa-aj correio " + nome, hashlib.sha256).digest()
        self._nome, self._cifra = parte(b"nome"), AESGCM(parte(b"cifra"))
        self.chaves = {t: ns.Keys(ns.SecretKey.from_bytes(parte(t.encode()))) for t in ("registros", "fotos")}

    def nome(self, *partes):
        return hmac.new(self._nome, ":".join(map(str, partes)).encode(), hashlib.sha256).hexdigest()[:40]

    def fechar(self, tabela, nome, cabeca, dados=b""):
        claro = json.dumps(cabeca).encode() + b"\0" + dados
        claro = len(claro).to_bytes(4, "big") + claro
        claro += bytes(-len(claro) % 1024)  # esconde o tamanho exato
        nonce = os.urandom(12)
        return ns.EventBuilder(TIPO, base64.b64encode(nonce + self._cifra.encrypt(nonce, claro, nome.encode())).decode()).tags(
            [ns.Tag.identifier(nome)]).finalize(self.chaves[tabela])

    @staticmethod
    def nome_do(evento):
        return next((v[1] for t in evento.tags() if (v := t.to_vec())[0] == "d" and len(v) > 1), None)

    def abrir(self, evento):
        """Devolve (cabeça, dados), ou None se não for nosso."""
        try:
            nome = self.nome_do(evento)
            b = base64.b64decode(evento.content(), validate=True)
            claro = self._cifra.decrypt(b[:12], b[12:], nome.encode())
            claro = claro[4:4 + int.from_bytes(claro[:4], "big")]
            cabeca, dados = claro.split(b"\0", 1)
            return json.loads(cabeca), dados
        except (InvalidTag, ValueError, AttributeError):
            return None


class Correio(threading.Thread):
    def __init__(self, pasta, cfg, porta, novo_par):
        super().__init__(daemon=True)
        conta = abrir_codigo(cfg["codigo"])
        self.pasta, self.cfg, self.porta, self._novo_par = pasta, cfg, porta, novo_par
        self.chave, self.eu = bytes.fromhex(conta["chave"]), cfg["url"][6:]
        self.caixa = Caixa(self.chave)
        self.servidores = SERVIDORES
        self.parar = threading.Event()
        self.alcancou = self.recebeu = False
        self.guardados = self.total = self.copiados = self.pendentes = 0
        self._descanso = {}
        self._anunciado, self._procuras = False, {}

    def situacao(self):
        return {"ligado": self.alcancou, "recebeu": self.recebeu, "guardados": self.guardados, "total": self.total, "pendentes": self.pendentes}

    def run(self):
        self.db = sqlite3.connect(os.path.join(self.pasta, "correio.db"), isolation_level=None)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS publicado(hash TEXT, servidor TEXT, tabela TEXT, partes INTEGER, quando INTEGER, PRIMARY KEY(hash, servidor)) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS pedaco(tabela TEXT, hash TEXT, parte INTEGER, de INTEGER, dados BLOB, PRIMARY KEY(hash, parte));
            CREATE TABLE IF NOT EXISTS pronto(tabela TEXT, hash TEXT PRIMARY KEY, dados TEXT);
            CREATE TABLE IF NOT EXISTS lido(servidor TEXT PRIMARY KEY, quando INTEGER);""")
        try:
            asyncio.run(self._rodar())
        except Exception:
            logging.exception("o correio cifrado parou")
        finally:
            self.db.close()

    async def _rodar(self):
        cliente = ns.Client()
        for s in self.servidores:
            await cliente.add_relay(ns.RelayUrl.parse(s))
        await cliente.connect()
        try:
            local = None
            while not self.parar.is_set():
                try:
                    if not local:
                        local = Banco(self.porta(), self.cfg["email"], self.cfg["senha"])
                    await self._rodada(cliente, local)
                except FALHAS:
                    local = None
                except Exception:
                    logging.exception("falha no correio cifrado")
                    local = None
                for _ in range(int(INTERVALO * 5)):
                    if self.parar.is_set():
                        break
                    await asyncio.sleep(0.2)
        finally:
            await cliente.shutdown()

    async def _rodada(self, cliente, local):
        local.entrar()
        for t in ("registros", "fotos"):
            local.atualizar(t)
        self.alcancou = await self._ler(cliente, local)
        if self.alcancou:
            self._pendentes_no_banco(local)
            await self._buscar_fotos(cliente, local)
            self._pendentes_no_banco(local)
            self.pendentes = self.db.execute("SELECT count(*) FROM pronto").fetchone()[0]
            self.recebeu = self.recebeu or bool(local.tem["registros"] and self.copiados and not self.pendentes)
        await self._publicar(cliente, local)
        await self._vigiar(cliente)
        if not self._anunciado:
            e = self.caixa.fechar("registros", self.caixa.nome("aparelho", self.eu), {"t": "aparelho", "de": self.eu})
            self._anunciado = any(await asyncio.gather(*(self._mandar(cliente, s, "registros", [e]) for s in self.servidores if self._acordado(s))))

    # ---------- publicar ----------
    def _marcar(self, tabela, h, s, partes):
        self.db.execute("INSERT OR REPLACE INTO publicado VALUES(?,?,?,?,?)", (h, s, tabela, partes, int(time.time()) - CONFERIR + PRIMEIRA))

    def _contar(self, onde, local):
        minimo = min(MINIMO, len(self.servidores))
        self.total = len(local.tem["registros"])
        self.guardados = sum(len(onde.get(h, ())) >= minimo for h in local.tem["registros"])

    async def _publicar(self, cliente, local):
        """Publica tudo que falta, na ordem. A foto vai antes do registro que precisa dela."""
        onde = {}
        for h, s in self.db.execute("SELECT hash,servidor FROM publicado"):
            if s in self.servidores:
                onde.setdefault(h, set()).add(s)
        self._contar(onde, local)
        for h in list(local.tem["registros"]):
            if self.parar.is_set():
                return
            if not [s for s in self.servidores if s not in onde.get(h, ()) and self._acordado(s)]:
                continue
            texto = local.ler("registros", h)
            corpo = self._conferir("registros", h, texto)
            if corpo is None:
                continue
            foto = anexo(corpo["dados"])
            if foto and foto in local.tem["fotos"] and not await self._item(cliente, "fotos", foto, lambda: local.ler("fotos", foto), onde, COPIAS_FOTO):
                continue
            await self._item(cliente, "registros", h, lambda: texto, onde, len(self.servidores))
            self._contar(onde, local)
        # foto que sumiu de um servidor depois que o registro dela já estava em todos
        for h in list(local.tem["fotos"]):
            if self.parar.is_set():
                return
            await self._item(cliente, "fotos", h, lambda: local.ler("fotos", h), onde, COPIAS_FOTO)

    async def _item(self, cliente, tabela, h, ler, onde, copias):
        tem = onde.setdefault(h, set())
        falta = [s for s in self.servidores if s not in tem and self._acordado(s)][:max(0, copias - len(tem))]
        if not falta:
            return bool(tem)
        bruto = base64.b64decode(ler())
        partes = [bruto[i:i + PEDACO] for i in range(0, len(bruto), PEDACO)]
        nomes = [self.caixa.nome(tabela, h, p) for p in range(len(partes))]
        eventos = None
        if tabela == "fotos":  # o outro computador pode já ter publicado, e foto pesa
            for s in list(falta):
                if nomes[-1] in (await self._existem(cliente, s, tabela, nomes[-1:]) or ()):
                    self._marcar(tabela, h, s, len(partes))
                    tem.add(s)
                    falta.remove(s)
        if falta:
            eventos = [self.caixa.fechar(tabela, nome, {"t": tabela, "h": h, "p": p, "n": len(partes)}, d) for p, (nome, d) in enumerate(zip(nomes, partes))]
        for s, foi in zip(falta, await asyncio.gather(*(self._mandar(cliente, s, tabela, eventos) for s in falta))):
            if foi:
                self._marcar(tabela, h, s, len(partes))
                tem.add(s)
        return bool(tem)

    async def _existem(self, cliente, s, tabela, nomes):
        """Quais publicações o servidor ainda tem. None se ele não respondeu."""
        try:
            f = ns.Filter().author(self.caixa.chaves[tabela].public_key()).kind(TIPO).identifiers(nomes)
            return {n for e in await self._buscar(cliente, s, f) if (n := self.caixa.nome_do(e))}
        except ns.NostrSdkError:
            return None

    async def _vigiar(self, cliente):
        """Confere aos poucos o que foi publicado há tempo. O que sumiu volta para a fila."""
        for s in self.servidores:
            for tabela in ("registros", "fotos"):
                linhas = self.db.execute("SELECT hash,partes FROM publicado WHERE servidor=? AND tabela=? AND quando<? LIMIT 15", (s, tabela, int(time.time()) - CONFERIR)).fetchall()
                if not linhas:
                    continue
                nomes = {self.caixa.nome(tabela, h, n - 1): h for h, n in linhas}
                achados = await self._existem(cliente, s, tabela, list(nomes))
                for nome, h in nomes.items() if achados is not None else ():
                    if nome in achados:
                        self.db.execute("UPDATE publicado SET quando=? WHERE hash=? AND servidor=?", (int(time.time()), h, s))
                    else:
                        self.db.execute("DELETE FROM publicado WHERE hash=? AND servidor=?", (h, s))

    def _acordado(self, s):
        return self._descanso.get(s, (0, 0))[0] <= time.monotonic()

    def _cansou(self, s, porque):
        espera = min(self._descanso.get(s, (0, 30))[1] * 2, 1800)
        self._descanso[s] = (time.monotonic() + espera, espera)
        logging.warning("%s recusou: %s", s, porque)

    async def _mandar(self, cliente, s, tabela, eventos):
        url = ns.RelayUrl.parse(s)
        try:
            for e in eventos:
                if self.parar.is_set():
                    return False
                r = await cliente.send_event(e, target=ns.SendEventTarget.to([url]))
                # o servidor recusa se o outro computador publicou o mesmo item um instante depois: já está lá
                if not r.success and not await self._existem(cliente, s, tabela, [self.caixa.nome_do(e)]):
                    self._cansou(s, list(r.failed.values()))
                    return False
            self._descanso.pop(s, None)
            return True
        except ns.NostrSdkError as e:
            self._cansou(s, e)
            return False

    # ---------- receber ----------
    async def _buscar(self, cliente, s, filtro):
        """Todas as publicações do filtro, em quantas páginas o servidor quiser."""
        rele, vistos, saida, ate = await cliente.relay(ns.RelayUrl.parse(s)), set(), [], None
        while True:
            lote = [e for e in await rele.fetch_events(filtro.until(ate) if ate else filtro, timeout=PRAZO)]
            novos = [e for e in lote if e.id().to_hex() not in vistos]
            vistos |= {e.id().to_hex() for e in novos}
            saida += novos
            if not novos or len(lote) < 20:
                return saida
            ate = min((e.created_at() for e in novos), key=lambda t: t.as_secs())

    async def _ler(self, cliente, local):
        async def um(s):
            comeco = int(time.time())
            lido = self.db.execute("SELECT quando FROM lido WHERE servidor=?", (s,)).fetchone()
            f = ns.Filter().author(self.caixa.chaves["registros"].public_key()).kind(TIPO)
            if lido:  # um dia de folga, porque o relógio do outro computador pode estar errado
                f = f.since(ns.Timestamp.from_secs(lido[0] - DIA))
            try:
                eventos = await self._buscar(cliente, s, f)
            except ns.NostrSdkError as e:
                logging.warning("%s não respondeu: %s", s, e)
                return False
            for e in eventos:
                self._guardar(e, local, s)
            self.db.execute("INSERT OR REPLACE INTO lido VALUES(?,?)", (s, comeco))
            return True
        return any(await asyncio.gather(*map(um, self.servidores)))

    def _guardar(self, evento, local, s=None):
        aberto = self.caixa.abrir(evento)
        if not aberto:
            return
        c, dados = aberto
        if c["t"] == "aparelho":
            if c["de"] != self.eu and re.fullmatch(r"[0-9a-f]{64}", c["de"]):
                self._novo_par(c["de"])
            return
        tabela, h, parte, n = c["t"], c["h"], c["p"], c["n"]
        if s and parte == n - 1:
            self._marcar(tabela, h, s, n)
        if h in local.tem[tabela]:
            return
        if self.db.execute("SELECT 1 FROM pronto WHERE hash=?", (h,)).fetchone():
            return
        self.db.execute("INSERT OR IGNORE INTO pedaco VALUES(?,?,?,?,?)", (tabela, h, parte, n, dados))
        partes = [d for (d,) in self.db.execute("SELECT dados FROM pedaco WHERE hash=? AND de=? ORDER BY parte", (h, n))]
        if len(partes) == n:
            texto = base64.b64encode(b"".join(partes)).decode()
            if self._conferir(tabela, h, texto) is not None:
                self.db.execute("INSERT OR IGNORE INTO pronto VALUES(?,?,?)", (tabela, h, texto))
            self.db.execute("DELETE FROM pedaco WHERE hash=?", (h,))

    def _conferir(self, tabela, h, texto):
        """Decifra e compara com o código. Devolve o corpo do registro, ou {} para foto."""
        try:
            claro = Nuvem._decifrar(self.chave, h, texto)
            corpo = json.loads(claro)["corpo"].encode() if tabela == "registros" else claro
            if hashlib.sha256(corpo).hexdigest() == h:
                return json.loads(corpo) if tabela == "registros" else {}
        except (Erro, ValueError, KeyError, TypeError):
            pass
        logging.warning("o correio trouxe um item que não confere")
        return None

    def _pendentes(self):
        """Registros completos, com o que cada um precisa ter antes: o anterior, o citado e a foto."""
        for h, texto in self.db.execute("SELECT hash,dados FROM pronto WHERE tabela='registros'").fetchall():
            r = self._conferir("registros", h, texto)
            d = r["dados"]
            yield h, texto, [x for x in (r["anterior"], d.get("ref"), d.get("base")) if x and x != INICIO], anexo(d)

    def _pendentes_no_banco(self, local):
        """Só entra no banco o que está completo, para o programa nunca ver um histórico com buraco."""
        def entrou(tabela, h, texto):
            local.gravar(tabela, h, texto)
            self.db.execute("DELETE FROM pronto WHERE hash=?", (h,))
            self.copiados += 1
        for h, texto in self.db.execute("SELECT hash,dados FROM pronto WHERE tabela='fotos'").fetchall():
            entrou("fotos", h, texto)
        espera, andou = list(self._pendentes()), True
        while andou:
            andou = False
            for item in list(espera):
                h, texto, antes, foto = item
                if h in local.tem["registros"] or (all(x in local.tem["registros"] for x in antes) and (not foto or foto in local.tem["fotos"] or self._procuras.get(foto, 0) >= DESISTIR)):
                    entrou("registros", h, texto)
                    espera.remove(item)
                    andou = True

    async def _buscar_fotos(self, cliente, local):
        """A foto só é pedida quando chega o registro que precisa dela."""
        autor = ns.Filter().author(self.caixa.chaves["fotos"].public_key()).kind(TIPO)
        for foto in {f for *_, f in self._pendentes() if f and f not in local.tem["fotos"]}:
            self._procuras[foto] = self._procuras.get(foto, 0) + 1
            for s in self.servidores:
                try:
                    for e in await self._buscar(cliente, s, autor.identifier(self.caixa.nome("fotos", foto, 0))):
                        self._guardar(e, local)
                    n = self.db.execute("SELECT max(de) FROM pedaco WHERE hash=?", (foto,)).fetchone()[0] or 0
                    tenho = {p for (p,) in self.db.execute("SELECT parte FROM pedaco WHERE hash=?", (foto,))}
                    faltam = [self.caixa.nome("fotos", foto, p) for p in range(n) if p not in tenho]
                    for i in range(0, len(faltam), 10):
                        for e in await self._buscar(cliente, s, autor.identifiers(faltam[i:i + 10])):
                            self._guardar(e, local)
                except ns.NostrSdkError as e:
                    logging.warning("%s não respondeu: %s", s, e)
                if self.db.execute("SELECT 1 FROM pronto WHERE hash=?", (foto,)).fetchone():
                    break
