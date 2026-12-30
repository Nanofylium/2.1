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


def _juntar(leitor, escritor, canal):
    """As duas cópias: do programa local para o canal e do canal para o programa local."""
    envia, recebe = canal.send(), canal.recv()

    async def gravar(dados):
        escritor.write(dados)
        await escritor.drain()

    async def nada():
        pass
    return _copiar(leitor.read, envia.write_all, envia.finish), _copiar(recebe.read, gravar, nada)


async def _ate_o_fim(resposta, pedido):
    pedido = asyncio.create_task(pedido)
    try:
        await resposta
    finally:
        pedido.cancel()
        await asyncio.gather(pedido, return_exceptions=True)


class Ligacao:
    """Atende quem prova que tem o código e abre portas locais que levam aos outros computadores."""
    def __init__(self, segredo, senha, porta, novo_par=lambda quem: None):
        self._segredo, self._prova, self.porta, self._novo_par = bytes.fromhex(segredo), prova(senha), porta, novo_par
        self.ponto = None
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
        self._criar(self._atender())

    def na_internet(self):
        return self.ponto.addr().relay_url() is not None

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

    # ---------- quem chega ----------
    async def _atender(self):
        while chegou := await self.ponto.accept_next():
            self._criar(self._conexao(chegou))

    async def _conexao(self, chegou):
        try:
            con = await asyncio.wait_for((await chegou.accept()).connect(), ESPERA)
            while True:
                self._criar(self._entregar(con, await con.accept_bi()))
        except (iroh.IrohError, OSError, TimeoutError):
            pass  # o outro lado saiu

    async def _entregar(self, con, canal):
        escritor = None
        try:
            if not hmac.compare_digest(await asyncio.wait_for(canal.recv().read_exact(32), ESPERA), self._prova):
                con.close(1, b"recusado")
                return
            self._novo_par(str(con.remote_id()))
            leitor, escritor = await asyncio.open_connection("127.0.0.1", self.porta)
            ida, volta = _juntar(leitor, escritor, canal)
            await _ate_o_fim(ida, volta)
        except (iroh.IrohError, OSError, TimeoutError):
            pass
        finally:
            if escritor:
                escritor.close()

    # ---------- chamar o outro ----------
    def ponte(self, destino):
        """Devolve a porta local que leva ao banco de dados do outro computador."""
        return self._chamar(self._ponte(destino), 10)

    async def _ponte(self, destino):
        estado = {"con": None, "vez": asyncio.Lock()}

        async def pedido(leitor, escritor):
            try:
                ida, volta = _juntar(leitor, escritor, await self._canal(destino, estado))
                await _ate_o_fim(volta, ida)
            except (iroh.IrohError, OSError, TimeoutError):
                pass  # fechar sem resposta já avisa que não há conexão
            finally:
                escritor.close()
        local = await asyncio.start_server(pedido, "127.0.0.1", 0)
        return local.sockets[0].getsockname()[1]

    async def _canal(self, destino, estado):
        async with estado["vez"]:
            for nova in (False, True):
                con = estado["con"]
                if nova or not con or con.close_reason() is not None:
                    onde = iroh.EndpointAddr(iroh.EndpointId.from_string(destino), None, DICAS.get(destino, []))
                    con = estado["con"] = await asyncio.wait_for(self.ponto.connect(onde, ALPN), ESPERA)
                try:
                    canal = await asyncio.wait_for(con.open_bi(), ESPERA)
                    await canal.send().write_all(self._prova)
                    return canal
                except iroh.IrohError:
                    if nova:
                        raise
