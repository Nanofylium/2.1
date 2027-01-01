"""Livro-caixa que só aceita registros novos.

Cada sócio assina seus registros com uma chave própria (Ed25519), protegida pela
senha dele. Cada computador mantém uma corrente: todo registro guarda o resumo
do anterior. Assim, mudar, apagar no meio ou inserir algo quebra a verificação,
e ninguém consegue assinar um registro em nome do outro sócio.
"""
import base64
import gzip
import hashlib
import io
import json
import os
import re
import sqlite3
import threading
import uuid
from datetime import date, datetime, timezone

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from . import blockchain, documentos

MAX_SOCIOS = 2
TERMO = 1  # versão do termo de uso aceito por cada sócio
CATEGORIAS = ("Material", "Serviço de terceiros", "Salários e encargos", "Impostos e taxas", "Tarifa bancária",
              "Aluguel e equipamentos", "Combustível e transporte", "Retirada de sócio", "Outros")
ORIGENS = ("programa", "certificado", "anexado")
SENHA_MINIMA = 10
VALOR_MAXIMO = 10**11  # centavos
PACOTE_MAXIMO = 512 * 1024 * 1024
FOTO_MAXIMA = 5 * 1024 * 1024
INICIO = "inicio"


class Erro(Exception):
    """Erro com mensagem pronta para mostrar ao sócio."""


ESQUEMA = """
CREATE TABLE IF NOT EXISTS registros(
  hash TEXT PRIMARY KEY, corrente TEXT NOT NULL, n INTEGER NOT NULL,
  corpo TEXT NOT NULL, assinatura TEXT NOT NULL, UNIQUE(corrente, n));
CREATE TABLE IF NOT EXISTS fotos(hash TEXT PRIMARY KEY, dados BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS incidentes(id INTEGER PRIMARY KEY, em TEXT NOT NULL, texto TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS fotos_perdidas(hash TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS config(chave TEXT PRIMARY KEY, valor TEXT NOT NULL);
"""
for _t in ("registros", "fotos", "incidentes"):
    for _op in ("UPDATE", "DELETE"):
        ESQUEMA += (
            f"CREATE TRIGGER IF NOT EXISTS {_t}_{_op.lower()} BEFORE {_op} ON {_t} "
            "BEGIN SELECT RAISE(ABORT, 'registro permanente'); END;\n"
        )


def _json(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _b64(b):
    return base64.b64encode(b).decode()


def _agora():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _chave_da_senha(senha, sal):
    return Scrypt(salt=sal, length=32, n=2**16, r=8, p=1).derive(senha.encode())


def codigo(pub):
    """Código curto que os sócios comparam entre si ao se conectar."""
    h = _sha(bytes.fromhex(pub)).upper()
    return "-".join(h[i:i + 4] for i in range(0, 16, 4))


def _texto(d, campo, nome, limite=200, obrigatorio=True):
    v = d.get(campo, "")
    if not isinstance(v, str) or len(v) > limite:
        raise Erro(f"Campo inválido: {nome}.")
    v = v.strip()
    if obrigatorio and not v:
        raise Erro(f"Preencha: {nome}.")
    return v


def _data(d):
    v = d.get("data")
    try:
        if not isinstance(v, str) or date.fromisoformat(v).isoformat() != v:
            raise ValueError
    except ValueError:
        raise Erro("Informe uma data válida.") from None
    return v


def _valor(d, minimo):
    v = d.get("valor")
    if type(v) is not int or not minimo <= v <= VALOR_MAXIMO:
        raise Erro("Informe um valor maior que zero." if minimo else "Informe o valor correto.")
    return v


def _fiscal(d):
    """Número do documento fiscal e CPF ou CNPJ da outra parte, ambos opcionais."""
    cnpj = documentos.limpo(_texto(d, "cnpj", "CPF ou CNPJ", 30, obrigatorio=False))
    if cnpj and not documentos.valido(cnpj):
        raise Erro("O CPF ou CNPJ está incorreto.")
    return {"doc": _texto(d, "doc", "número da nota", 60, obrigatorio=False), "cnpj": cnpj}


def anexo(dados):
    """Foto da nota, foto do manuscrito ou PDF que acompanha o registro."""
    return dados.get("nota") or dados.get("arquivo") or dados.get("manuscrito")


def _hash_valido(v):
    return isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v) is not None


def _manuscrito(d):
    """Foto do papel de onde a IA tirou o lançamento. Só entra no registro quando existe."""
    v = d.get("manuscrito") or ""
    if v and (not _hash_valido(v) or d.get("nota")):
        raise Erro("Foto do manuscrito inválida.")
    return {"manuscrito": v} if v else {}


def _tarifa(d):
    """Código da taxa no extrato. Prende a taxa a um só lançamento, e assim a um só relatório. Só entra no registro quando existe."""
    v = d.get("tarifa") or ""
    if v and (not _hash_valido(v) or d.get("categoria") != "Tarifa bancária"):
        raise Erro("Taxa do extrato inválida.")
    return {"tarifa": v} if v else {}


def _lido(v):
    """O que a leitura da nota encontrou, para o outro sócio também conferir."""
    if v is None:
        return None
    ok = (
        isinstance(v, dict)
        and set(v) in ({"valores", "data", "cnpj"}, {"valores", "data", "cnpj", "chave"})
        and isinstance(v["valores"], list)
        and len(v["valores"]) <= 200
        and all(type(x) is int and 0 <= x <= VALOR_MAXIMO for x in v["valores"])
        and all(isinstance(v[c], str) and len(v[c]) <= 20 for c in ("data", "cnpj"))
        and (not v.get("chave") or (isinstance(v["chave"], str) and documentos.chave_valida(v["chave"])))
    )
    if not ok:
        raise Erro("Leitura da nota inválida.")
    return v


def limpar(tipo, d):
    """Valida e normaliza os dados. Vale para a tela e para arquivos recebidos."""
    if not isinstance(d, dict):
        raise Erro("Registro inválido.")
    if tipo == "entrada":
        return {
            "valor": _valor(d, 1), "data": _data(d),
            "quem": _texto(d, "quem", "empresa que pagou"),
            "obra": _texto(d, "obra", "obra ou serviço"),
            "forma": _texto(d, "forma", "forma de recebimento", 40), **_fiscal(d), **_manuscrito(d),
        }
    if tipo == "compra":
        nota = d.get("nota") or ""
        if nota and not _hash_valido(nota):
            raise Erro("Foto da nota inválida.")
        if d.get("categoria") not in CATEGORIAS:
            raise Erro("Escolha o tipo de gasto.")
        return {
            "valor": _valor(d, 1), "data": _data(d),
            "quem": _texto(d, "quem", "fornecedor"),
            "obra": _texto(d, "obra", "obra"),
            "forma": _texto(d, "forma", "forma de pagamento", 40), **_fiscal(d),
            "categoria": d["categoria"],
            "desc": _texto(d, "desc", "o que foi comprado", 500),
            "nota": nota, "lido": _lido(d.get("lido")) if nota else None, **_manuscrito(d), **_tarifa(d),
        }
    if tipo == "correcao":
        if not _hash_valido(d.get("ref")):
            raise Erro("Lançamento não encontrado.")
        return {"valor": _valor(d, 0), "ref": d["ref"], "motivo": _texto(d, "motivo", "motivo", 500)}
    if tipo == "extrato":
        itens = d.get("itens")
        if not isinstance(itens, list) or not 1 <= len(itens) <= 5000:
            raise Erro("Extrato inválido.")
        limpos = []
        for i in itens:
            if not isinstance(i, dict) or type(i.get("valor")) is not int or not 0 < abs(i["valor"]) <= VALOR_MAXIMO:
                raise Erro("Extrato inválido.")
            limpos.append({"id": _texto(i, "id", "extrato", 80, False), "data": _data(i), "valor": i["valor"],
                           "texto": _texto(i, "texto", "extrato", 120, False)})
        inicio, fim = _data({"data": d.get("inicio")}), _data({"data": d.get("fim")})
        return {"banco": _texto(d, "banco", "banco", 20, False), "conta": _texto(d, "conta", "conta", 4, False),
                "inicio": inicio, "fim": fim, "itens": limpos}
    if tipo == "justificativa":
        if not _hash_valido(d.get("ref")) or type(d.get("item")) is not int or not 0 <= d["item"] < 5000:
            raise Erro("Movimento não encontrado.")
        return {"ref": d["ref"], "item": d["item"], "motivo": _texto(d, "motivo", "motivo", 500)}
    if tipo == "relatorio":
        if not isinstance(d.get("mes"), str) or not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", d["mes"]) or not _hash_valido(d.get("selo")):
            raise Erro("Mês inválido.")
        base = d.get("base") or ""
        if not _hash_valido(d.get("arquivo")) or d.get("origem") not in ORIGENS or (base and not _hash_valido(base)) or bool(base) == (d["origem"] == "programa"):
            raise Erro("Relatório inválido.")
        return {"mes": d["mes"], "selo": d["selo"], "arquivo": d["arquivo"], "origem": d["origem"], "base": base}
    if tipo == "abertura":
        if not _hash_valido(d.get("ref")):
            raise Erro("Relatório não encontrado.")
        return {"ref": d["ref"]}
    if tipo == "carimbo":
        bloco, quando = d.get("bloco"), d.get("quando")
        try:
            prova = base64.b64decode(d["prova"], validate=True)
            alturas = blockchain.alturas(prova)
            if not _hash_valido(d.get("ref")) or type(bloco) is not int or (bloco and bloco not in alturas):
                raise ValueError
            if quando if not bloco else datetime.fromisoformat(quando).utcoffset() is None:
                raise ValueError
        except (KeyError, ValueError, TypeError, RecursionError):
            raise Erro("Registro em blockchain inválido.") from None
        return {"ref": d["ref"], "prova": d["prova"], "bloco": bloco, "quando": quando}
    if tipo == "ciencia":
        if not isinstance(d.get("mes"), str) or not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", d["mes"]) or not _hash_valido(d.get("selo")):
            raise Erro("Mês inválido.")
        if type(d.get("saldo")) is not int or abs(d["saldo"]) > VALOR_MAXIMO * 100 or type(d.get("acordo")) is not bool:
            raise Erro("Assinatura do mês inválida.")
        return {"mes": d["mes"], "selo": d["selo"], "saldo": d["saldo"], "acordo": d["acordo"],
                "motivo": _texto(d, "motivo", "o motivo da ressalva", 500, obrigatorio=not d["acordo"])}
    if tipo == "socio":
        cofre = d.get("cofre")
        if not isinstance(cofre, dict) or set(cofre) != {"sal", "nonce", "chave"}:
            raise Erro("Registro de sócio inválido.")
        if not all(isinstance(x, str) and re.fullmatch(r"[0-9a-f]{24,128}", x) for x in cofre.values()):
            raise Erro("Registro de sócio inválido.")
        if type(d.get("termo")) is not int or d["termo"] < 1:
            raise Erro("É preciso aceitar o termo entre os sócios.")
        return {"empresa": _texto(d, "empresa", "empresa", 64), "nome": _texto(d, "nome", "nome", 60), "cofre": cofre, "termo": d["termo"]}
    if tipo == "dados_empresa":
        return {"razao": _texto(d, "razao", "razão social", 150, False), "cnpj": _fiscal(d)["cnpj"]}
    if tipo == "aparelho":
        return {"empresa": _texto(d, "empresa", "empresa", 64)}
    raise Erro("Tipo de registro desconhecido.")


CAMPOS = {"corrente", "n", "anterior", "em", "socio", "tipo", "dados"}


def abrir_registro(corpo, assinatura):
    """Confere forma, conteúdo e assinatura de um registro isolado."""
    try:
        r = json.loads(corpo)
        assert isinstance(r, dict) and set(r) == CAMPOS and _json(r) == corpo
        assert isinstance(r["corrente"], str) and re.fullmatch(r"[0-9a-f]{32}", r["corrente"])
        assert type(r["n"]) is int and r["n"] >= 1
        assert datetime.fromisoformat(r["em"]).utcoffset() is not None
        assert _hash_valido(r["socio"])
        assert limpar(r["tipo"], r["dados"]) == r["dados"]
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(r["socio"])).verify(
            bytes.fromhex(assinatura), corpo.encode())
    except (AssertionError, ValueError, TypeError, KeyError, RecursionError, InvalidSignature):
        raise Erro("Registro inválido ou com assinatura falsa.") from None
    r["hash"] = _sha(corpo.encode())
    return r


class _Linhas(list):
    """Resultado de uma consulta, já lido por inteiro."""
    def fetchall(self):
        return list(self)

    def fetchone(self):
        return self[0] if self else None


class _Banco:
    """Uma conexão para as várias partes do programa. Cada consulta começa e termina com a trava, senão uma estraga a leitura da outra."""
    def __init__(self, caminho, trava):
        self._c, self._trava = sqlite3.connect(caminho, check_same_thread=False, isolation_level=None), trava

    def execute(self, sql, valores=()):
        with self._trava:
            return _Linhas(self._c.execute(sql, valores).fetchall())

    def executemany(self, sql, linhas):
        with self._trava:
            self._c.executemany(sql, linhas)

    def executescript(self, sql):
        with self._trava:
            self._c.executescript(sql)

    def close(self):
        with self._trava:
            self._c.close()


class Livro:
    def __init__(self, caminho):
        os.makedirs(os.path.dirname(os.path.abspath(caminho)), exist_ok=True)
        self.trava = threading.RLock()
        self.db = _Banco(caminho, self.trava)
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript(ESQUEMA)
        self.chave = None
        self.eu = None

    # ---------- base ----------
    def _config(self, chave, padrao=None):
        l = self.db.execute("SELECT valor FROM config WHERE chave=?", (chave,)).fetchone()
        return l[0] if l else padrao

    def _gravar_config(self, chave, valor):
        self.db.execute("INSERT INTO config VALUES(?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor", (chave, valor))

    def _transacao(self):
        return _Transacao(self)

    def incidente(self, texto):
        self.db.execute("INSERT OR IGNORE INTO incidentes(em,texto) VALUES(?,?)", (_agora(), texto))

    def incidentes(self):
        return [{"em": a, "texto": b} for a, b in self.db.execute("SELECT em,texto FROM incidentes ORDER BY id DESC")]

    def _linhas(self):
        return self.db.execute("SELECT hash,corrente,n,corpo,assinatura FROM registros ORDER BY corrente,n").fetchall()

    def _lidos(self):
        """Registros sem refazer a verificação, em ordem de gravação."""
        regs = []
        for h, _, _, corpo, _ in self._linhas():
            r = json.loads(corpo)
            r["hash"] = h
            regs.append(r)
        return sorted(regs, key=lambda r: (r["em"], r["corrente"], r["n"]))

    # ---------- sócios ----------
    def socios(self):
        with self.trava:
            return {r["socio"]: {"id": r["socio"], "nome": r["dados"]["nome"], "codigo": codigo(r["socio"])}
                    for r in self._lidos() if r["tipo"] == "socio"}

    def empresa(self):
        return self._config("empresa")

    def criar_socio(self, nome, senha, aceite):
        with self.trava:
            if aceite is not True:
                raise Erro("É preciso aceitar o termo entre os sócios.")
            atuais = self.socios()
            nome = _texto({"n": nome}, "n", "nome", 60)
            if len(atuais) >= MAX_SOCIOS:
                raise Erro("Os dois sócios já estão cadastrados.")
            if any(s["nome"].casefold() == nome.casefold() for s in atuais.values()):
                raise Erro("Já existe um sócio com esse nome.")
            if not isinstance(senha, str) or len(senha) < SENHA_MINIMA:
                raise Erro(f"Use uma senha com pelo menos {SENHA_MINIMA} caracteres.")
            chave = Ed25519PrivateKey.generate()
            pub = chave.public_key().public_bytes_raw().hex()
            sal, nonce = os.urandom(16), os.urandom(12)
            cofre = AESGCM(_chave_da_senha(senha, sal)).encrypt(nonce, chave.private_bytes_raw(), pub.encode())
            with self._transacao():
                empresa = self.empresa() or uuid.uuid4().hex
                self._gravar_config("empresa", empresa)
                self.chave, self.eu = chave, pub
                self._gravar_config("corrente:" + pub, uuid.uuid4().hex)
                self._acrescentar("socio", {"empresa": empresa, "nome": nome, "termo": TERMO, "cofre": {
                    "sal": sal.hex(), "nonce": nonce.hex(), "chave": cofre.hex()}})

    def entrar(self, pub, senha):
        with self.trava:
            reg = next((r for r in self._lidos() if r["tipo"] == "socio" and r["socio"] == pub), None)
            if not reg:
                raise Erro("Sócio não encontrado.")
            c = {k: bytes.fromhex(v) for k, v in reg["dados"]["cofre"].items()}
            try:
                bruta = AESGCM(_chave_da_senha(str(senha), c["sal"])).decrypt(c["nonce"], c["chave"], pub.encode())
            except InvalidTag:
                raise Erro("Senha incorreta.") from None
            self.chave, self.eu = Ed25519PrivateKey.from_private_bytes(bruta), pub
            if not self._config("corrente:" + pub):
                with self._transacao():
                    self._gravar_config("corrente:" + pub, uuid.uuid4().hex)
                    self._acrescentar("aparelho", {"empresa": self.empresa()})

    def sair(self):
        self.chave = self.eu = None

    # ---------- gravação ----------
    def _acrescentar(self, tipo, dados):
        if not self.chave:
            raise Erro("Entre com a sua senha.")
        dados = limpar(tipo, dados)
        corrente = self._config("corrente:" + self.eu)
        ult = self.db.execute("SELECT n,hash,corpo FROM registros WHERE corrente=? ORDER BY n DESC LIMIT 1", (corrente,)).fetchone()
        n, anterior, em = 1, INICIO, _agora()
        if ult:
            n, anterior = ult[0] + 1, ult[1]
            em = max(em, json.loads(ult[2])["em"])  # atrasar o relógio não muda a ordem
        corpo = _json({"corrente": corrente, "n": n, "anterior": anterior, "em": em,
                       "socio": self.eu, "tipo": tipo, "dados": dados})
        h = _sha(corpo.encode())
        self.db.execute("INSERT INTO registros VALUES(?,?,?,?,?)", (h, corrente, n, corpo, self.chave.sign(corpo.encode()).hex()))
        self._gravar_config("topo:" + corrente, f"{n}:{h}")
        return h

    def registrar(self, tipo, dados):
        if tipo not in ("entrada", "compra", "correcao", "extrato", "justificativa", "ciencia",
                        "relatorio", "abertura", "carimbo", "dados_empresa"):
            raise Erro("Tipo de registro desconhecido.")
        with self.trava, self._transacao():
            limpo = limpar(tipo, dados)
            if tipo in ("entrada", "compra") and limpo["data"] > date.today().isoformat():
                raise Erro("A data não pode ser no futuro.")
            if tipo == "compra" and limpo["nota"] and self.foto(limpo["nota"]) is None:
                raise Erro("Foto da nota não encontrada.")
            if limpo.get("manuscrito") and self.foto(limpo["manuscrito"]) is None:
                raise Erro("Foto do manuscrito não encontrada.")
            if tipo == "correcao":
                alvo = next((x for x in self.lancamentos() if x["hash"] == limpo["ref"] and x["tipo"] != "correcao"), None)
                if not alvo:
                    raise Erro("Lançamento não encontrado.")
                if alvo["atual"] == limpo["valor"]:
                    raise Erro("Esse já é o valor atual.")
            if tipo == "extrato" and any(all(e[k] == limpo[k] for k in limpo) for e in self.do_tipo("extrato")):
                raise Erro("Este extrato já foi importado.")
            if tipo == "ciencia":
                if limpo["mes"] >= date.today().isoformat()[:7]:
                    raise Erro("Só dá para assinar um mês que já terminou.")
                if any(c["selo"] == limpo["selo"] and c["socio_id"] == self.eu for c in self.do_tipo("ciencia")):
                    raise Erro("Você já assinou este mês, e nada mudou desde então.")
            if tipo in ("relatorio", "abertura", "carimbo"):
                self._referencias([{"tipo": tipo, "dados": limpo}], {r["hash"]: r for r in self.do_tipo("relatorio")})
                if tipo == "relatorio" and self.foto(limpo["arquivo"]) is None:
                    raise Erro("O PDF não foi encontrado.")
                if tipo == "abertura" and any(a["ref"] == limpo["ref"] and a["socio_id"] == self.eu for a in self.do_tipo("abertura")):
                    raise Erro("A abertura já foi registrada.")
            if tipo == "justificativa":
                e = next((e for e in self.do_tipo("extrato") if e["hash"] == limpo["ref"]), None)
                if not e or limpo["item"] >= len(e["itens"]):
                    raise Erro("Movimento não encontrado.")
            return self._acrescentar(tipo, limpo)

    def registrar_varios(self, itens):
        """Entradas e compras já conferidas, todas ou nenhuma."""
        with self.trava, self._transacao():
            usadas = self.tarifas()
            for tipo, d in itens:
                if d.get("tarifa"):
                    if d["tarifa"] in usadas:
                        x = usadas[d["tarifa"]]
                        raise Erro(f"Uma das taxas do extrato já está no relatório de {x['data'][5:7]}/{x['data'][:4]}, no lançamento {x['num']}. Tire a linha dela. Nada foi gravado." if x
                                   else "A mesma taxa do extrato aparece em duas linhas. Nada foi gravado.")
                    usadas[d["tarifa"]] = None
                if tipo not in ("entrada", "compra") or d["data"] > date.today().isoformat() or any(d.get(k) and self.foto(d[k]) is None for k in ("manuscrito", "nota")):
                    raise Erro("Registro inválido.")
                self._acrescentar(tipo, d)

    def tarifas(self):
        """Taxas do extrato que já estão em um relatório. Se o lançamento for anulado, a taxa fica livre de novo."""
        return {x["tarifa"]: x for x in self.lancamentos() if x.get("tarifa") and x["atual"]}

    @staticmethod
    def _referencias(registros, relatorios):
        """Cada abertura, carimbo e versão assinada precisa apontar para um relatório existente."""
        for r in registros:
            d = r["dados"]
            ref = d.get("base") if r["tipo"] == "relatorio" else d["ref"] if r["tipo"] in ("abertura", "carimbo") else None
            if not ref:
                continue
            if ref not in relatorios:
                raise Erro("Falta o relatório ligado a um registro.")
            if r["tipo"] == "carimbo" and blockchain.abrir(base64.b64decode(d["prova"]))[0].hex() != relatorios[ref]["arquivo"]:
                raise Erro("O registro em blockchain é de outro arquivo.")

    def guardar_foto(self, dados):
        h = _sha(dados)
        with self.trava:
            self.db.execute("INSERT OR IGNORE INTO fotos VALUES(?,?)", (h, dados))
        return h

    def foto(self, h):
        l = self.db.execute("SELECT dados FROM fotos WHERE hash=?", (h,)).fetchone()
        return l[0] if l else None

    def fotos_perdidas(self):
        """Fotos que a rede não devolveu. O registro continua, e a falta aparece em Ocorrências."""
        return {h for (h,) in self.db.execute("SELECT hash FROM fotos_perdidas") if self.foto(h) is None}

    # ---------- leitura ----------
    def do_tipo(self, tipo):
        with self.trava:
            nomes = self.socios()
            return [{**r["dados"], "hash": r["hash"], "em": r["em"], "socio_id": r["socio"], "socio": nomes.get(r["socio"], {}).get("nome", "?")}
                    for r in self._lidos() if r["tipo"] == tipo]

    def dados_empresa(self):
        """Os últimos dados da empresa que um dos sócios informou. Valem para os dois."""
        d = max(self.do_tipo("dados_empresa"), key=lambda x: x["em"], default=None)
        return {k: d[k] if d else self._config(k, "") for k in ("razao", "cnpj")}  # até a 0.8.0, ficavam só neste computador

    def lancamentos(self):
        """Lançamentos em ordem, com o valor atual depois das correções."""
        with self.trava:
            nomes = self.socios()
            lista, por_hash = [], {}
            for r in self._lidos():
                if r["tipo"] not in ("entrada", "compra", "correcao"):
                    continue
                x = {**r["dados"], "hash": r["hash"], "tipo": r["tipo"], "em": r["em"], "socio_id": r["socio"],
                     "socio": nomes.get(r["socio"], {}).get("nome", "?"), "num": len(lista) + 1}
                x["atual"] = x["valor"]
                lista.append(x)
                por_hash[x["hash"]] = x
            for x in lista:
                if x["tipo"] == "correcao":
                    alvo = por_hash.get(x["ref"])
                    if alvo and alvo["tipo"] != "correcao":
                        x["delta"] = x["valor"] - alvo["atual"]
                        alvo["atual"] = x["valor"]
                        x["ref_num"], x["ref_quem"], x["ref_tipo"] = alvo["num"], alvo["quem"], alvo["tipo"]
                        x["ref_data"] = date.fromisoformat(alvo["data"]).strftime("%d/%m/%Y")
            return lista

    # ---------- verificação ----------
    def verificar(self):
        """Refaz toda a conferência. Lista vazia significa livro íntegro."""
        with self.trava:
            falhas, pos, conhecidos, perdidas = [], {}, set(self.socios()), self.fotos_perdidas()
            for h, corrente, n, corpo, ass in self._linhas():
                try:
                    r = abrir_registro(corpo, ass)
                except Erro:
                    falhas.append(f"O registro {n} de uma das correntes foi alterado.")
                    pos[corrente] = (n, h, None)
                    continue
                pn, ph, ps = pos.get(corrente, (0, INICIO, r["socio"]))
                if r["hash"] != h or r["n"] != n or r["corrente"] != corrente:
                    falhas.append(f"O registro {n} não corresponde ao seu selo.")
                elif n != pn + 1 or r["anterior"] != ph:
                    falhas.append(f"Falta um registro antes do registro {n} de uma das correntes.")
                elif r["socio"] not in conhecidos or (ps and r["socio"] != ps):
                    falhas.append(f"O registro {n} não pertence a um sócio cadastrado.")
                if anexo(r["dados"]) and anexo(r["dados"]) not in perdidas and self.foto(anexo(r["dados"])) is None:
                    falhas.append(f"A foto ou o PDF do registro {n} sumiu.")
                pos[corrente] = (n, h, r["socio"])
            for ch, topo in self.db.execute("SELECT chave,valor FROM config WHERE chave LIKE 'topo:%'"):
                n, h = topo.split(":")
                if pos.get(ch[5:], (0, "", None))[0] < int(n):
                    falhas.append("Os registros mais recentes de uma das correntes foram apagados.")
            for (h,) in self.db.execute("SELECT hash FROM fotos"):
                dados = self.foto(h)
                if _sha(dados) != h:
                    falhas.append("Uma foto de nota ou um relatório foi alterado.")
            return falhas

    # ---------- troca entre os sócios ----------
    def exportar(self):
        with self.trava:
            if self.verificar():
                raise Erro("O histórico está adulterado e não pode ser enviado.")
            regs = [{"corpo": c, "assinatura": a} for _, _, _, c, a in self._linhas()]
            if not regs:
                raise Erro("Ainda não há nada para enviar.")
            fotos = {}
            for r in regs:
                nota = anexo(json.loads(r["corpo"])["dados"])
                if nota:
                    dados = self.foto(nota)
                    fotos[nota] = dados and _b64(dados)
            return gzip.compress(_json({"formato": 1, "empresa": self.empresa(), "registros": regs, "fotos": fotos}).encode(), mtime=0)

    @staticmethod
    def _abrir_pacote(bruto):
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(bruto)) as g:
                texto = g.read(PACOTE_MAXIMO + 1)
            if len(texto) > PACOTE_MAXIMO:
                raise Erro("O arquivo é grande demais.")
            p = json.loads(texto)
            if p["formato"] != 1 or not isinstance(p["empresa"], str) or not isinstance(p["fotos"], dict):
                raise ValueError
            regs = [(r["corpo"], r["assinatura"]) for r in p["registros"]]
            if not regs or not all(isinstance(a, str) and isinstance(b, str) for a, b in regs):
                raise ValueError
            return p["empresa"], regs, p["fotos"]
        except (OSError, EOFError, ValueError, KeyError, TypeError, RecursionError, __import__("zlib").error):
            raise Erro("Este não é um arquivo válido do Caixa AJ.") from None

    def importar(self, bruto, confirmar=False):
        """Junta os registros do outro sócio. Nada que já existe é trocado."""
        empresa, regs, fotos = self._abrir_pacote(bruto)
        return self._juntar(empresa, regs, fotos, confirmar)

    def importar_registros(self, novos, fotos, confirmar=False):
        """Recebe só os registros que faltam e confere junto com os que já existem."""
        empresa = self.empresa()
        for corpo, ass in novos:
            r = abrir_registro(corpo, ass)
            if not empresa and r["tipo"] == "socio":
                empresa = r["dados"]["empresa"]
        if not empresa:
            raise Erro("O servidor ainda não tem os dados do outro sócio.")
        with self.trava:
            return self._juntar(empresa, [(c, a) for _, _, _, c, a in self._linhas()] + novos, fotos, confirmar)

    def _juntar(self, empresa, regs, fotos, confirmar):
        abertos = [(abrir_registro(c, a), c, a) for c, a in regs]
        with self.trava:
            if self.verificar():
                raise Erro("O histórico deste computador está adulterado. Importação bloqueada.")
            if self.empresa() and self.empresa() != empresa:
                raise Erro("Este arquivo pertence a outro caixa.")
            atuais = self.socios()
            novos = {}
            for r, _, _ in abertos:
                if r["tipo"] in ("socio", "aparelho") and r["dados"]["empresa"] != empresa:
                    raise Erro("Este arquivo mistura caixas diferentes.")
                if r["tipo"] == "socio" and r["socio"] not in atuais:
                    novos[r["socio"]] = {"id": r["socio"], "nome": r["dados"]["nome"], "codigo": codigo(r["socio"])}
            if len(atuais) + len(novos) > MAX_SOCIOS:
                raise Erro("O arquivo traz um sócio desconhecido, e os dois sócios já estão cadastrados.")
            conhecidos = set(atuais) | set(novos)

            correntes = {}
            for item in abertos:
                correntes.setdefault(item[0]["corrente"], []).append(item)
            minhas = {v for k, v in self.db.execute("SELECT chave,valor FROM config WHERE chave LIKE 'corrente:%'")}
            incluir, avisos = [], []
            for corrente, itens in correntes.items():
                itens.sort(key=lambda i: i[0]["n"])
                anterior, dono = INICIO, itens[0][0]["socio"]
                if dono not in conhecidos:
                    raise Erro("O arquivo foi adulterado: há registros de um desconhecido.")
                locais = dict(self.db.execute("SELECT n,hash FROM registros WHERE corrente=?", (corrente,)))
                if any(r["n"] in locais and locais[r["n"]] != r["hash"] for r, _, _ in itens):
                    nome = (atuais.get(dono) or novos[dono])["nome"]
                    texto = f"{nome} tem duas versões diferentes do mesmo histórico. Alguém refez lançamentos já enviados."
                    self.incidente(texto)
                    raise Erro(texto)
                for i, (r, _, _) in enumerate(itens, 1):
                    primeiro_ok = (r["tipo"] in ("socio", "aparelho")) == (i == 1)
                    if r["n"] != i or r["anterior"] != anterior or r["socio"] != dono or dono not in conhecidos or not primeiro_ok:
                        raise Erro("O arquivo foi adulterado: a sequência de registros está quebrada.")
                    anterior = r["hash"]
                extras = [i for i in itens if i[0]["n"] not in locais]
                if extras and corrente in minhas:
                    avisos.append(f"Faltavam {len(extras)} registros deste computador, que foram recuperados do arquivo.")
                incluir += extras

            alvos = {r["hash"] for r, _, _ in abertos if r["tipo"] in ("entrada", "compra")}
            alvos |= {x["hash"] for x in self.lancamentos() if x["tipo"] != "correcao"}
            if any(r["tipo"] == "correcao" and r["dados"]["ref"] not in alvos for r, _, _ in abertos):
                raise Erro("O arquivo está incompleto: falta o original de uma correção.")

            extratos = {r["hash"] for r, _, _ in abertos if r["tipo"] == "extrato"} | {e["hash"] for e in self.do_tipo("extrato")}
            if any(r["tipo"] == "justificativa" and r["dados"]["ref"] not in extratos for r, _, _ in abertos):
                raise Erro("O arquivo está incompleto: falta um extrato.")

            relatorios = {r["hash"]: r["dados"] for r, _, _ in abertos if r["tipo"] == "relatorio"} | {r["hash"]: r for r in self.do_tipo("relatorio")}
            self._referencias([r for r, _, _ in abertos], relatorios)

            if novos and not confirmar:
                return {"confirmar": list(novos.values())}
            guardar, perdidas = {}, set()
            for r, _, _ in incluir:
                nota = anexo(r["dados"])
                if nota and nota in fotos and fotos[nota] is None and self.foto(nota) is None:
                    perdidas.add(nota)
                elif nota and self.foto(nota) is None:
                    try:
                        dados = base64.b64decode(fotos[nota], validate=True)
                    except (KeyError, ValueError, TypeError):
                        raise Erro("Falta no arquivo a foto de uma nota ou um relatório.") from None
                    if _sha(dados) != nota or len(dados) > FOTO_MAXIMA:
                        raise Erro("Uma foto ou um relatório do arquivo foi adulterado.")
                    guardar[nota] = dados
            with self._transacao():
                self._gravar_config("empresa", empresa)
                for h, dados in guardar.items():
                    self.db.execute("INSERT INTO fotos VALUES(?,?)", (h, dados))
                for h in perdidas:
                    self.db.execute("INSERT OR IGNORE INTO fotos_perdidas VALUES(?)", (h,))
                    self.incidente(f"A foto ou o PDF de código {h[:12]} não foi encontrado na recuperação. O registro foi mantido.")
                for r, corpo, ass in incluir:
                    self.db.execute("INSERT INTO registros VALUES(?,?,?,?,?)", (r["hash"], r["corrente"], r["n"], corpo, ass))
                    self._gravar_config("topo:" + r["corrente"], f"{r['n']}:{r['hash']}")
                for a in avisos:
                    self.incidente(a)
            recebidos = [{"tipo": r["tipo"], "socio": (atuais.get(r["socio"]) or novos.get(r["socio"]))["nome"], "valor": r["dados"].get("valor", 0),
                          "quem": r["dados"].get("quem", ""), "mes": r["dados"].get("mes", "")}
                         for r, _, _ in incluir if r["tipo"] in ("entrada", "compra", "correcao", "ciencia", "relatorio")]
            return {"recebidos": recebidos[-20:], "novos": sum(r["tipo"] not in ("socio", "aparelho") for r, _, _ in incluir), "avisos": avisos}


class _Transacao:
    def __init__(self, livro):
        self.l = livro

    def __enter__(self):
        self.antes = (self.l.chave, self.l.eu)
        self.l.db.execute("BEGIN IMMEDIATE")

    def __exit__(self, tipo, *_):
        self.l.db.execute("ROLLBACK" if tipo else "COMMIT")
        if tipo:
            self.l.chave, self.l.eu = self.antes
