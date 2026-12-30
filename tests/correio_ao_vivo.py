"""Confere os servidores públicos do Nostr com dados aleatórios. Roda no GitHub."""
import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import nostr_sdk as ns  # noqa: E402

from app import correio  # noqa: E402


async def um(s):
    caixa, dados, url = correio.Caixa(os.urandom(32)), os.urandom(correio.PEDACO), ns.RelayUrl.parse(s)
    c = ns.Client()
    try:
        await c.add_relay(url)
        await c.try_connect()
        comeco = time.monotonic()
        for i in range(12):
            r = await c.send_event(caixa.fechar("fotos", caixa.nome(i), {"i": i}, dados))
            if not r.success:
                return s, f"recusou o {i}: {list(r.failed.values())}"
        lidos = await (await c.relay(url)).fetch_events(ns.Filter().author(caixa.chaves["fotos"].public_key()).kind(correio.TIPO), timeout=correio.PRAZO)
        assert {caixa.abrir(e)[0]["i"] for e in lidos} == set(range(12)) and all(caixa.abrir(e)[1] == dados for e in lidos)
        return s, f"ok em {time.monotonic() - comeco:.1f} s"
    except Exception as e:
        return s, repr(e)
    finally:
        await c.shutdown()


async def todos():
    return await asyncio.gather(*(asyncio.wait_for(um(s), 90) for s in correio.SERVIDORES))

resultados = asyncio.run(todos())
print(*resultados, sep="\n")
sys.exit(sum(r.startswith("ok") for _, r in resultados) < 3)
