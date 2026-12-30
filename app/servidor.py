"""Servidor dentro do próprio programa.

Cada sócio tem no próprio computador um banco de dados (PocketBase) completo.
Não há computador principal: os bancos se copiam um do outro pela ligação direta.
O servidor roda em um processo à parte, sem janela, e continua ligado quando o
programa é fechado.
"""
import json
import logging
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request

from .livro import Erro

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EMAIL = "caixa@aj.local"
WINDOWS = sys.platform == "win32"
NOME_REGISTRO = "CaixaAJ-Servidor"
_direto = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _programa():
    return os.environ.get("POCKETBASE") or os.path.join(RAIZ, "servidor", "pocketbase.exe" if WINDOWS else "pocketbase")


def _porta_livre(preferida=0):
    for p in (preferida, 0):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", p))
                return s.getsockname()[1]
            except OSError:
                pass
    raise OSError("sem porta livre")


def _responde(porta):
    try:
        with _direto.open(f"http://127.0.0.1:{porta}/api/health", timeout=3) as r:
            return r.status == 200
    except OSError:
        return False


def _gravar(caminho, dados):
    tmp = f"{caminho}.{os.getpid()}-{threading.get_ident()}.tmp"  # a janela e o servidor podem gravar ao mesmo tempo
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f)
        f.flush()
        os.fsync(f.fileno())
    for falta in range(20, -1, -1):
        try:
            return os.replace(tmp, caminho)
        except PermissionError:  # no Windows, o outro processo pode estar lendo
            if not falta:
                raise
            time.sleep(0.05)


def _ler(caminho):
    try:
        with open(caminho, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


class _Trava:
    """Impede dois servidores no mesmo banco. O sistema solta a trava se o processo morrer."""
    def __init__(self, caminho):
        self.f = open(caminho, "a+b")

    def pegar(self):
        try:
            if WINDOWS:
                import msvcrt
                self.f.seek(0)
                msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False

    def soltar(self):
        self.f.close()


class Servidor:
    """Controle usado pela janela do programa."""
    def __init__(self, pasta, versao=""):
        self.pasta, self.versao = pasta, versao
        self._config, self._estado = os.path.join(pasta, "config.json"), os.path.join(pasta, "estado.json")

    def config(self):
        return _ler(self._config)

    def _mudar(self, **k):
        _gravar(self._config, {**self.config(), **k})

    def url(self):
        return self.config().get("url", "")

    def ativo(self):
        return bool(self.config().get("ativo"))

    def endereco(self):
        return f"http://127.0.0.1:{self.config().get('porta', 0)}"

    def rodando(self):
        if not os.path.isdir(self.pasta):
            return False
        t = _Trava(os.path.join(self.pasta, "trava"))
        try:
            return not t.pegar()
        finally:
            t.soltar()

    def situacao(self):
        e = _ler(self._estado) if self.rodando() else {}
        return {"ligado": bool(e), "internet": bool(e.get("internet")), "par": bool(e.get("par")), "conhece": bool(self.config().get("pares")),
                "usaCorreio": self.usa_correio(), "correio": e.get("correio")}

    def usa_correio(self, ligado=None):
        if ligado is not None:
            self._mudar(correio=ligado)
        return self.config().get("correio", True)

    def criar(self, codigo=None):
        """Prepara este computador, sozinho ou com o código do outro sócio. Devolve o código daqui, que continua valendo depois."""
        from .ligacao import novo_segredo
        from .nuvem import abrir_codigo, novo_codigo
        os.makedirs(self.pasta, exist_ok=True)
        outro, cfg = abrir_codigo(codigo) if codigo else None, self.config()
        if outro and cfg and outro["url"] == cfg["url"]:
            raise Erro("Este é o código deste computador. Cole o código que o outro sócio enviou.")
        if not cfg or (outro and outro["senha"] != cfg["senha"]):
            if self.rodando():
                self.desligar()
            for nome in ("dados", "correio.db"):  # sem a senha dele, o banco não serve mais, mas não se apaga
                velho = os.path.join(self.pasta, nome)
                if os.path.exists(velho):
                    os.rename(velho, f"{velho}-antigo-{int(time.time())}")
            segredo, quem = novo_segredo()
            senha, url = outro["senha"] if outro else secrets.token_urlsafe(32), "p2p://" + quem
            _gravar(self._config, {"url": url, "email": EMAIL, "senha": senha, "segredo": segredo, "codigo": novo_codigo(url, EMAIL, senha, outro and outro["chave"]),
                                   "porta": _porta_livre(), "pares": []})
        if outro:
            self.novo_par(outro["url"][6:])
        self._mudar(ativo=True)
        return self.config()["codigo"]

    def novo_par(self, quem):
        """Anota outro computador que tem o código. O processo do servidor passa a procurá-lo também."""
        pares = self.config().get("pares", [])
        if quem not in pares and "p2p://" + quem != self.url():
            self._mudar(pares=[quem, *pares][:4])

    def esperar_par(self, espera=60):
        """Espera a primeira cópia completa, direto do outro computador ou pelo correio. Enquanto ela anda, o prazo recomeça."""
        fim, antes = time.monotonic() + espera, 0
        while time.monotonic() < fim:
            e = _ler(self._estado)
            if e.get("par") or (e.get("correio") or {}).get("recebeu"):
                return True
            if e.get("copiados", 0) != antes or (e.get("correio") or {}).get("pendentes"):  # ainda procura uma foto
                fim, antes = time.monotonic() + espera, e.get("copiados", 0)
            time.sleep(0.3)
        return False

    def ligar(self, espera=60):
        """Liga se estiver parado e espera responder."""
        if self.rodando() and _ler(self._estado).get("versao", self.versao) != self.versao:
            self._pedir_parada()  # ficou aberto o servidor de uma versão anterior
        fim, tentou = time.monotonic() + espera, -99
        while time.monotonic() < fim:
            if self.rodando():
                if _ler(self._estado) and _responde(self.config()["porta"]):
                    self._com_o_windows(True)
                    return True
            elif time.monotonic() - tentou > 30:
                tentou = time.monotonic()
                self._abrir()
            time.sleep(0.3)
        return False

    def _comando(self):
        return [sys.executable] + ([] if getattr(sys, "frozen", False) else [os.path.join(RAIZ, "executar.py")]) + ["--servidor", self.pasta]

    def _abrir(self):
        k = {"creationflags": 0x00000008 | 0x00000200} if WINDOWS else {"start_new_session": True}  # solto da janela
        subprocess.Popen(self._comando(), env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, cwd=self.pasta, **k)

    def _pedir_parada(self, espera=20):
        with open(os.path.join(self.pasta, "parar"), "w"):
            pass
        fim = time.monotonic() + espera
        while self.rodando() and time.monotonic() < fim:
            time.sleep(0.2)

    def desligar(self):
        """Para de servir. Os dados e o código ficam guardados."""
        if self.config():
            self._mudar(ativo=False)
            self._com_o_windows(False)
            if self.rodando():
                self._pedir_parada()

    def _com_o_windows(self, ligado):
        if not WINDOWS or not getattr(sys, "frozen", False):
            return
        import winreg
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as c:
                if ligado:
                    winreg.SetValueEx(c, NOME_REGISTRO, 0, winreg.REG_SZ, subprocess.list2cmdline(self._comando()))
                else:
                    winreg.DeleteValue(c, NOME_REGISTRO)
        except OSError:
            if ligado:
                logging.exception("não consegui ligar o servidor junto com o Windows")


# ---------- processo do servidor ----------
def _prender(p):
    """No Windows, faz o banco de dados fechar junto se este processo morrer."""
    if not WINDOWS:
        return None
    import ctypes
    from ctypes import wintypes as w
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype, k.CreateJobObjectW.argtypes = w.HANDLE, (ctypes.c_void_p, w.LPCWSTR)
    k.SetInformationJobObject.argtypes = (w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD)
    k.AssignProcessToJobObject.argtypes = (w.HANDLE, w.HANDLE)

    class Limites(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [("tempo", ctypes.c_int64 * 2), ("opcoes", w.DWORD), ("trabalho", ctypes.c_size_t * 2), ("processos", w.DWORD), ("afinidade", ctypes.c_size_t),
                    ("classes", w.DWORD * 2), ("leituras", ctypes.c_uint64 * 6), ("memoria", ctypes.c_size_t * 4)]
    grupo, limites = k.CreateJobObjectW(None, None), Limites(opcoes=0x2000)  # KILL_ON_JOB_CLOSE
    if not grupo or not k.SetInformationJobObject(grupo, 9, ctypes.byref(limites), ctypes.sizeof(limites)) or not k.AssignProcessToJobObject(grupo, int(p._handle)):
        logging.error("não consegui prender o banco de dados ao servidor: %s", ctypes.get_last_error())
    return grupo


def _limpar_sobras():
    """Desligar o Windows com o servidor aberto deixa uma cópia do programa na pasta temporária."""
    atual = getattr(sys, "_MEIPASS", None)
    if not WINDOWS or not atual:
        return
    base = os.path.dirname(atual)
    for nome in os.listdir(base):
        c = os.path.join(base, nome)
        try:
            if nome.startswith("_MEI") and c != atual and os.path.isfile(os.path.join(c, "servidor", "pocketbase.exe")) and time.time() - os.path.getmtime(c) > 600:
                os.rename(c, c + "-apagar")  # falha se ainda estiver em uso
                shutil.rmtree(c + "-apagar", ignore_errors=True)
        except OSError:
            pass


def _abrir_banco(pasta, cfg):
    env = {**os.environ, "CAIXA_EMAIL": cfg["email"], "CAIXA_SENHA": cfg["senha"], "CAIXA_LOCAL": "1"}
    migracoes = os.path.join(RAIZ, "servidor", "pb_migrations")
    p = subprocess.Popen([_programa(), "serve", f"--http=127.0.0.1:{cfg['porta']}", f"--dir={os.path.join(pasta, 'dados')}", f"--migrationsDir={migracoes}",
                          f"--hooksDir={os.path.join(pasta, 'sem-hooks')}", f"--publicDir={os.path.join(pasta, 'sem-site')}", "--dev=false", "--automigrate=false"],
                         env=env, cwd=pasta, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000 if WINDOWS else 0)
    return p, _prender(p)


def servir(pasta, versao=""):
    trava, controle = _Trava(os.path.join(pasta, "trava")), Servidor(pasta)
    for _ in range(20):  # a janela segura a trava por um instante ao perguntar se há servidor
        if trava.pegar():
            break
        time.sleep(0.1)
    else:
        trava.soltar()
        return 1
    parar, estado = os.path.join(pasta, "parar"), os.path.join(pasta, "estado.json")
    for sobra in (parar, estado):
        if os.path.exists(sobra):
            os.unlink(sobra)
    banco = rede = grupo = None
    copias, correio = {}, None
    try:
        from .copia import Copiador
        from .correio import Correio
        from .ligacao import Ligacao
        ultimo, espera, tentar_rede, tentar_correio = None, 1, 0, 0
        while not os.path.exists(parar) and controle.ativo():
            if banco is None or banco.poll() is not None:
                if banco:
                    logging.error("o banco de dados parou com o código %s", banco.returncode)
                    time.sleep(espera)
                    espera = min(espera * 2, 60)
                porta = _porta_livre(controle.config()["porta"])
                if porta != controle.config()["porta"]:
                    controle._mudar(porta=porta)
                cfg = controle.config()
                banco, grupo = _abrir_banco(pasta, cfg)
                fim = time.monotonic() + 30
                while banco.poll() is None and not _responde(porta) and time.monotonic() < fim:
                    time.sleep(0.1)
                if not _responde(porta):
                    banco.kill()
                    banco.wait()
                    continue
                espera = 1
                if rede:
                    rede.porta = porta
            if rede is None and time.monotonic() >= tentar_rede:
                try:
                    rede = Ligacao(cfg["segredo"], cfg["senha"], cfg["porta"], controle.novo_par)
                except Exception:  # sem rede, este computador continua usando o próprio banco
                    logging.exception("a ligação direta não abriu")
                    tentar_rede = time.monotonic() + 60
            for quem in controle.config().get("pares", []) if rede else ():
                if quem not in copias:
                    copias[quem] = Copiador(rede, quem, cfg)
                    copias[quem].start()
            if controle.usa_correio() and (correio is None or not correio.is_alive()) and time.monotonic() >= tentar_correio:
                tentar_correio = time.monotonic() + 60
                correio = Correio(pasta, cfg, lambda: controle.config()["porta"], controle.novo_par)
                correio.start()
            elif correio and not controle.usa_correio():
                correio.parar.set()
                correio = None
            agora = {"versao": versao, "internet": bool(rede and rede.na_internet()), "par": any(c.ligado for c in copias.values()), "copiados": sum(c.copiados for c in [*copias.values(), *([correio] if correio else [])]),
                     "correio": correio and correio.situacao()}
            if agora != ultimo:
                _gravar(estado, agora)
                ultimo = agora
            time.sleep(0.5)
    finally:
        for c in copias.values():
            c.parar.set()
        if correio:
            correio.parar.set()
            correio.join(15)
        if rede:
            rede.fechar()
        if banco and banco.poll() is None:
            banco.terminate()
            try:
                banco.wait(10)
            except subprocess.TimeoutExpired:
                banco.kill()
                banco.wait()
        for sobra in (estado, parar):
            if os.path.exists(sobra):
                os.unlink(sobra)
        trava.soltar()
        del grupo
    return 0


def principal(pasta):
    from . import VERSAO
    logging.basicConfig(filename=os.path.join(pasta, "erros.log"), level=logging.ERROR, encoding="utf-8")
    try:
        _limpar_sobras()
        return servir(pasta, VERSAO)
    except Exception:
        logging.exception("o servidor parou")
        return 1
