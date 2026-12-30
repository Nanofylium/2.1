"""Ligação direta entre os computadores dos sócios, com o iroh.

O endereço é uma chave pública, então continua valendo quando a internet de um
deles muda de número. O iroh tenta o caminho direto e, se o roteador não deixar,
passa por retransmissores públicos, que só veem dados cifrados.
"""
import asyncio
import hashlib
import hmac
import logging
import threading

import iroh

ALPN = b"caixa-aj/1"
BLOCO = 64 * 1024
ESPERA = 15
PRESET = iroh.preset_n0
DICAS = {}  # só para os testes: endereços diretos por identificação


def novo_segredo():
    s = iroh.SecretKey.generate()
    return s.to_bytes().hex(), str(s.public())


def prova(senha):
    """Mostra que quem liga tem o código de conexão, antes de alcançar o banco de dados."""
    return hmac.new(senha.encode(), b"caixa-aj ligacao", hashlib.sha256).digest()


async def _copiar(ler, escrever, fim):
    while dados := await ler(BLOCO):
        await escrever(dados)
    await fim()


async def _juntar(leitor, escritor, canal):
    """Leva os bytes nos dois sentidos até a resposta acabar."""
    envia, recebe = canal.send(), canal.recv()

    async def gravar(dados):
        escritor.write(dados)
        await escritor.drain()

    async def nada():
        pass
    return _copiar(leitor.read, envia.write_all, envia.finish), _copiar(recebe.read, gravar, nada)


class _Rede:
    def __init__(self, segredo=None):
        self.ponto = None
        self._segredo = bytes.fromhex(segredo) if segredo else None
        self._tarefas = set()
        self._laco = asyncio.new_event_loop()
        threading.Thread(target=self._laco.run_forever, daemon=True).start()
        try:
            self._chamar(self._abrir(), 30)
        except BaseException:
            self._laco.call_soon_threadsafe(self._laco.stop)
            raise

    def _chamar(self, c, tempo):
        return asyncio.run_coroutine_threadsafe(c, self._laco).result(tempo)

    def _criar(self, c):
        t = asyncio.get_running_loop().create_task(c)
        self._tarefas.add(t)  # sem isto o Python pode descartar a tarefa no meio
        t.add_done_callback(self._tarefas.discard)

    async def _abrir(self):
        self.ponto = await iroh.Endpoint.bind(iroh.EndpointOptions(preset=PRESET(), secret_key=self._segredo, alpns=[ALPN]))
        await self._comecar()

    def fechar(self):
        async def tudo():
            for t in list(self._tarefas):
                t.cancel()
            await self.ponto.close()
        try:
            self._chamar(tudo(), 10)
        except Exception:
            logging.exception("falha ao fechar a ligação")
        self._laco.call_soon_threadsafe(self._laco.stop)


class Atendente(_Rede):
    """No computador que serve: entrega ao banco de dados quem provar que tem o código."""
    def __init__(self, segredo, senha, porta):
        self._prova, self.porta = prova(senha), porta
        super().__init__(segredo)

    def na_internet(self):
        return self.ponto.addr().relay_url() is not None

    async def _comecar(self):
        self._criar(self._atender())

    async def _atender(self):
        while chegou := await self.ponto.accept_next():
            self._criar(self._conexao(chegou))

    async def _conexao(self, chegou):
        try:
            con = await asyncio.wait_for((await chegou.accept()).connect(), ESPERA)
            while True:
                self._criar(self._canal(con, await con.accept_bi()))
        except (iroh.IrohError, OSError, TimeoutError):
            pass  # o outro lado saiu

    async def _canal(self, con, canal):
        escritor = None
        try:
            if not hmac.compare_digest(await asyncio.wait_for(canal.recv().read_exact(32), ESPERA), self._prova):
                con.close(1, b"recusado")
                return
            leitor, escritor = await asyncio.open_connection("127.0.0.1", self.porta)
            ida, volta = await _juntar(leitor, escritor, canal)
            pedido = asyncio.create_task(volta)
            try:
                await ida
            finally:
                pedido.cancel()
                await asyncio.gather(pedido, return_exceptions=True)
        except (iroh.IrohError, OSError, TimeoutError):
            pass
        finally:
            if escritor:
                escritor.close()


class Ponte(_Rede):
    """No outro computador: uma porta local que leva ao servidor do sócio."""
    def __init__(self, destino, senha):
        self.destino, self._prova = destino, prova(senha)
        self._con, self.porta = None, 0
        super().__init__()

    async def _comecar(self):
        self._vez = asyncio.Lock()
        self._local = await asyncio.start_server(self._pedido, "127.0.0.1", 0)
        self.porta = self._local.sockets[0].getsockname()[1]

    async def _canal(self):
        async with self._vez:
            for nova in (False, True):
                if nova or not self._con or self._con.close_reason() is not None:
                    destino = iroh.EndpointAddr(iroh.EndpointId.from_string(self.destino), None, DICAS.get(self.destino, []))
                    self._con = await asyncio.wait_for(self.ponto.connect(destino, ALPN), ESPERA)
                try:
                    canal = await asyncio.wait_for(self._con.open_bi(), ESPERA)
                    await canal.send().write_all(self._prova)
                    return canal
                except iroh.IrohError:
                    if nova:
                        raise

    async def _pedido(self, leitor, escritor):
        try:
            ida, volta = await _juntar(leitor, escritor, await self._canal())
            pedido = asyncio.create_task(ida)
            try:
                await volta
            finally:
                pedido.cancel()
                await asyncio.gather(pedido, return_exceptions=True)
        except (iroh.IrohError, OSError, TimeoutError):
            pass  # fechar sem resposta já avisa que não há conexão
        finally:
            escritor.close()
