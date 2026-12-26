"""Registro de um arquivo na blockchain do Bitcoin, no formato aberto OpenTimestamps.

Só sai do computador um resumo embaralhado com um número secreto: nem o arquivo,
nem o resumo dele, nem o nome da empresa. O registro prova que o arquivo já
existia naquela data e não mudou. Não prova quem assinou nem se os valores são reais.

A prova é um arquivo .ots, que qualquer pessoa confere sem este programa.
"""
import hashlib
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

CALENDARIOS = ("https://a.pool.opentimestamps.org", "https://b.pool.opentimestamps.org", "https://a.pool.eternitywall.com")
CONFIAVEIS = (".opentimestamps.org", ".eternitywall.com", ".catallaxy.com")
BLOCOS = ("https://blockstream.info/api", "https://mempool.space/api")
CABECALHO = b"\x00OpenTimestamps\x00\x00Proof\x00\xbf\x89\xe2\xe8\x84\xe8\x92\x94\x01\x08"  # versão 1, SHA-256
PENDENTE = bytes.fromhex("83dfe30d2ef90c8e")
BITCOIN = bytes.fromhex("0588960d73d71901")
PROVA_MAXIMA = 32 * 1024
ZEROS = 72  # bits de trabalho exigidos do bloco: impede um site de inventar um cabeçalho


class SemRede(Exception):
    pass


class ProvaInvalida(ValueError):
    pass


class _Leitor:
    def __init__(self, b):
        self.b, self.p = b, 0

    def ler(self, n):
        r = self.b[self.p:self.p + n]
        if len(r) != n:
            raise ProvaInvalida("prova incompleta")
        self.p += n
        return r

    def numero(self):
        v = d = 0
        while True:
            c = self.ler(1)[0]
            v |= (c & 127) << d
            if c < 128:
                return v
            d += 7
            if d > 63:
                raise ProvaInvalida("número grande demais")

    def bytes(self, maximo):
        n = self.numero()
        if n > maximo:
            raise ProvaInvalida("campo grande demais")
        return self.ler(n)


def _numero(v):
    s = b""
    while v > 127:
        s += bytes([v & 127 | 128])
        v >>= 7
    return s + bytes([v])


class _No:
    """Um passo da prova: a mensagem, os atestados sobre ela e os próximos passos."""
    def __init__(self, msg):
        self.msg, self.atestados, self.passos = msg, [], []

    def passo(self, op):
        achado = next((n for o, n in self.passos if o == op), None)
        if achado:
            return achado
        cod, arg = op[0], op[1:]
        if cod == 0x08:
            r = hashlib.sha256(self.msg).digest()
        elif cod == 0x02:
            r = hashlib.sha1(self.msg).digest()
        elif cod == 0x03:  # só aparece em provas antigas
            try:
                r = hashlib.new("ripemd160", self.msg).digest()
            except ValueError:
                raise ProvaInvalida("este computador não calcula RIPEMD-160") from None
        elif cod == 0xf0:
            r = self.msg + arg
        elif cod == 0xf1:
            r = arg + self.msg
        else:
            raise ProvaInvalida("operação desconhecida")
        if len(r) > 4096:
            raise ProvaInvalida("mensagem grande demais")
        n = _No(r)
        self.passos.append((op, n))
        return n

    def juntar(self, outro):
        self.atestados += [a for a in outro.atestados if a not in self.atestados]
        for op, n in outro.passos:
            self.passo(op).juntar(n)

    def folhas(self):
        for tag, dado in self.atestados:
            yield self, tag, dado
        for _, n in self.passos:
            yield from n.folhas()

    def gravar(self):
        partes = [b"\x00" + t + _numero(len(d)) + d for t, d in self.atestados]
        partes += [o[:1] + (_numero(len(o) - 1) + o[1:] if o[0] >= 0xf0 else b"") + n.gravar() for o, n in self.passos]
        return b"".join(b"\xff" + p for p in partes[:-1]) + partes[-1]


def _ler_no(l, msg, fundo=200):
    if not fundo:
        raise ProvaInvalida("prova longa demais")
    no = _No(msg)
    while True:
        t = l.ler(1)[0]
        mais = t == 0xff
        if mais:
            t = l.ler(1)[0]
        if t == 0:
            no.atestados.append((l.ler(8), l.bytes(8192)))
        else:
            op = bytes([t]) + (l.bytes(4096) if t in (0xf0, 0xf1) else b"")
            no.passo(op).juntar(_ler_no(l, no.passo(op).msg, fundo - 1))
        if not mais:
            return no


def abrir(prova):
    """Refaz as contas da prova. Devolve (resumo do arquivo, árvore)."""
    if len(prova) > PROVA_MAXIMA or not prova.startswith(CABECALHO):
        raise ProvaInvalida("não é uma prova OpenTimestamps")
    l = _Leitor(prova)
    l.ler(len(CABECALHO))
    resumo = l.ler(32)
    no = _ler_no(l, resumo)
    if l.p != len(prova):
        raise ProvaInvalida("sobram dados na prova")
    return resumo, no


def alturas(prova):
    """Blocos do Bitcoin citados na prova: {altura: raiz de Merkle esperada}."""
    return {_Leitor(d).numero(): n.msg for n, t, d in abrir(prova)[1].folhas() if t == BITCOIN and len(n.msg) == 32}


def _pedir(url, corpo=None, limite=20000):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=corpo, headers={"Accept": "application/vnd.opentimestamps.v1, */*"}), timeout=15) as r:
            b = r.read(limite + 1)
    except (OSError, ValueError) as e:
        raise SemRede(str(e)) from None
    if len(b) > limite:
        raise SemRede("resposta grande demais")
    return b


def registrar(resumo, pedir=_pedir):
    """Envia o resumo embaralhado aos calendários públicos. Basta um responder."""
    raiz = _No(resumo)
    no = raiz.passo(b"\xf0" + os.urandom(16)).passo(b"\x08")
    for c in CALENDARIOS:
        try:
            l = _Leitor(pedir(c + "/digest", no.msg))
            novo = _ler_no(l, no.msg)
            if l.p == len(l.b):
                no.juntar(novo)
        except (SemRede, ProvaInvalida):
            continue
    if not list(raiz.folhas()):
        raise SemRede("nenhum calendário respondeu")
    return CABECALHO + resumo + raiz.gravar()


def completar(prova, pedir=_pedir):
    """Busca nos calendários o caminho até o bloco. Pode levar horas para existir."""
    resumo, raiz = abrir(prova)
    for no, tag, dado in list(raiz.folhas()):
        if tag != PENDENTE:
            continue
        url = _Leitor(dado).bytes(1000).decode("ascii", "replace")
        u = urllib.parse.urlsplit(url)
        if u.scheme != "https" or not (u.hostname or "").endswith(CONFIAVEIS) or u.port or u.username:
            continue
        try:
            l = _Leitor(pedir(f"https://{u.hostname}{u.path.rstrip('/')}/timestamp/{no.msg.hex()}"))
            novo = _ler_no(l, no.msg)
        except (SemRede, ProvaInvalida):
            continue
        if any(t == BITCOIN for _, t, _ in novo.folhas()):
            no.juntar(novo)
    nova = CABECALHO + resumo + raiz.gravar()
    return nova if len(nova) <= PROVA_MAXIMA else prova


def conferir(prova, pedir=_pedir, zeros=ZEROS):
    """Confere a prova com o cabeçalho do bloco. Devolve (altura, data) ou None se ainda não há bloco."""
    erro = None
    for altura, raiz in sorted(alturas(prova).items()):
        for site in BLOCOS:
            try:
                bloco = pedir(f"{site}/block-height/{altura}").decode("ascii", "replace").strip()
                cab = bytes.fromhex(pedir(f"{site}/block/{bloco}/header").decode("ascii", "replace").strip())
            except (SemRede, ValueError) as e:
                erro = SemRede(str(e))
                continue
            h = hashlib.sha256(hashlib.sha256(cab).digest()).digest()[::-1]
            if len(cab) == 80 and h.hex() == bloco and int.from_bytes(h) >> (256 - zeros) == 0 and cab[36:68] == raiz:
                return altura, datetime.fromtimestamp(int.from_bytes(cab[68:72], "little"), timezone.utc).isoformat()
            erro = ProvaInvalida("a prova não confere com o bloco")
    if erro:
        raise erro
    return None
