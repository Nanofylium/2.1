"""Junta as fotos de um mesmo rascunho: ordem, folha repetida, linha que continua em outra folha,
nota fiscal da mesma compra e total escrito no papel. Nunca apaga nem soma em silêncio: avisa o sócio.

O rascunho é {"folhas": [...], "itens": [...], "obra": ""}. Cada folha tem "foto" (o código da imagem),
"nome", "estado" ("fila", "lida", "nota", "repetida", "usada" ou "ruim") e "aviso".
"""
import re
from datetime import date
from difflib import SequenceMatcher

from .livro import CATEGORIAS
from .manuscrito import SEM_FORMA, _plano


def reais(c):
    return f"{c / 100:,.2f}".translate(str.maketrans(",.", ".,"))


def _dia(d):
    return f"{d[8:]}/{d[5:7]}/{d[:4]}"


def folha(r, foto):
    return next((f for f in r["folhas"] if f["foto"] == foto), None)


def numero(r, foto):
    """Como a folha é chamada na tela: "foto 2"."""
    return f"foto {next((n for n, f in enumerate(r['folhas'], 1) if f['foto'] == foto), 0)}"


def em_ordem(itens):
    """Ordem de data. Linha sem data fica separada, no fim, até o sócio informar."""
    return sorted(itens, key=lambda x: x["data"] or "9999")


def _texto(x):
    return _plano(re.sub(r"[\d.,/$]+", " ", f"{x['quem']} {x['desc']}" if x["quem"] else x["escrito"])).split()


def _parecido(a, b):
    a, b = sorted(_texto(a)), sorted(_texto(b))
    return SequenceMatcher(None, " ".join(a), " ".join(b)).ratio()


def _duvida(x, campo):
    if campo not in x["duvidas"]:
        x["duvidas"] = sorted([*x["duvidas"], campo])


def _pares(velhos, novos):
    """Linhas de duas folhas que parecem a mesma: (velha, nova, campo diferente ou "")."""
    saida, livres = [], list(velhos)
    for passo in ("igual", "sem data", "difere"):
        for n in novos:
            if any(p[1] is n for p in saida):
                continue
            for v in livres:
                dia, valor = v["data"] == n["data"], v["valor"] == n["valor"]
                if passo == "sem data":  # uma das fotos não deixou ler a data
                    dia = not dia and not (v["data"] and n["data"])
                # a IA pode ter trocado entrada por compra em uma das fotos: aí o texto tem de ser quase igual
                if (v["tipo"] == n["tipo"] or _parecido(v, n) > 0.75) and (dia != valor and _parecido(v, n) > 0.75 if passo == "difere" else dia and valor and _parecido(v, n) > 0.5):
                    saida.append((v, n, ("data" if valor else "valor") if passo == "difere" else ""))
                    livres.remove(v)
                    break
    return saida


def _mesma_folha(r, novos):
    """A folha já lida que esta foto repete, e as linhas em comum."""
    for f in r["folhas"]:
        velhos = [x for x in r["itens"] if x["foto"] == f["foto"]]
        pares = _pares(velhos, novos) if f["estado"] == "lida" else []
        iguais = sum(not c for _, _, c in pares)
        if iguais >= 2 and len(pares) >= 0.6 * min(len(velhos), len(novos)):
            return f, pares
    return None, []


def _continuar(r, novos):
    """A última linha de uma folha sem valor e a primeira da outra sem data são uma linha só."""
    for f in reversed(r["folhas"]):
        velhos = sorted((x for x in r["itens"] if x["foto"] == f["foto"] and "pos" in x), key=lambda x: x["pos"])
        if f["estado"] != "lida" or not velhos or not novos:
            continue
        for a, b, comeco in ((velhos[-1], novos[0], False), (novos[-1], velhos[0], True)):
            if a["data"] and not a["valor"] and b["valor"] and not b["data"]:
                velho, novo = (b, a) if comeco else (a, b)
                junto = {**b, "escrito": f"{a['escrito']} [continua na outra folha] {b['escrito']}"[:300], "tipo": a["tipo"], "data": a["data"],
                         "quem": a["quem"] or b["quem"], "desc": " ".join(t for t in (a["desc"], b["desc"]) if t)[:200], "obra": a["obra"] or b["obra"],
                         "foto2": a["foto"], "duvidas": sorted({*a["duvidas"], "valor"} - ({"quem"} if b["quem"] else set()))}
                velho.clear()
                velho.update(junto)
                return [x for x in novos if x is not novo]
    return novos


def _casar_notas(r):
    """A nota fiscal e a linha do caderno da mesma compra viram uma linha só."""
    for n in [x for x in r["itens"] if x.get("so_nota")]:
        perto = []
        for x in r["itens"]:
            if x["tipo"] == "compra" and not x.get("nota") and not x.get("tarifa") and x["valor"] and x["valor"] == n["valor"]:
                longe = abs((date.fromisoformat(x["data"]) - date.fromisoformat(n["data"])).days) if x["data"] and n["data"] else 3
                if longe <= 7:
                    perto.append((longe, x))
        if perto:
            x = min(perto, key=lambda p: p[0])[1]
            x.update({k: n[k] for k in ("nota", "lido", "doc", "cnpj")})
            if not x["data"] and n["data"]:
                x["data"] = n["data"]
                _duvida(x, "data")
            r["itens"] = [y for y in r["itens"] if y is not n]


def acrescentar(r, foto, lido):
    """Põe no rascunho o que a IA leu em uma foto. As correções que o sócio já fez ficam como estão."""
    f, novos = folha(r, foto), lido["itens"]
    f.update(estado="lida", aviso="", titulo=lido["titulo"], total=lido["total"], saldos=lido.get("saldos") or [])
    if not novos:
        f.update(estado="ruim", aviso="Não encontrei lançamentos nesta foto." + (" Ela está escura." if lido.get("escura") else "")
                 + " Se ela estiver deitada, clique em Girar. Se estiver cortada ou tremida, tire outra.")
        return
    mesma, pares = _mesma_folha(r, novos)
    if mesma:
        extras = [n for n in novos if not any(p[1] is n for p in pares)]
        f.update(estado="repetida", de=mesma["foto"], guardadas=[p[1] for p in pares],
                 aviso=f"Parece a mesma folha da {numero(r, mesma['foto'])}. Contei cada linha uma vez só.")
        for v, n, campo in pares:
            if n["data"] and not v["data"]:
                v["data"] = n["data"]
                _duvida(v, "data")
            if n["tipo"] != v["tipo"]:
                _duvida(v, "tipo")
            if campo:  # as duas fotos não dizem o mesmo: quem escolhe é o sócio
                v["outra"] = {"campo": campo, "valor": n[campo], "foto": foto}
                _duvida(v, campo)
        novos = extras
    else:
        novos = _continuar(r, novos)
    r["itens"] = em_ordem(r["itens"] + novos)
    _casar_notas(r)


def acrescentar_nota(r, foto, lido):
    """Foto de nota fiscal no meio das folhas do caderno."""
    folha(r, foto).update(estado="nota", aviso="")
    duvidas = ["quem", "desc"] + ([] if lido["total"] else ["valor"]) + ([] if lido["data"] else ["data"])
    r["itens"].append({"foto": foto, "escrito": "nota fiscal", "tipo": "compra", "data": lido["data"], "valor": lido["total"], "quem": "", "desc": "", "obra": "",
                       "categoria": CATEGORIAS[0], "forma": SEM_FORMA, "duvidas": sorted(duvidas), "so_nota": True, "nota": foto,
                       "lido": {k: lido[k] for k in ("valores", "data", "cnpj", "chave")}, "doc": lido["numero"], "cnpj": lido["cnpj"]})
    _casar_notas(r)
    r["itens"] = em_ordem(r["itens"])


def separar(r, foto):
    """O sócio disse que são folhas diferentes: as linhas que tinham ficado de fora entram."""
    f = folha(r, foto)
    if not f or f["estado"] != "repetida":
        return
    for x in r["itens"]:
        if x.get("outra", {}).get("foto") == foto:
            del x["outra"]
    r["itens"] = em_ordem(r["itens"] + [{**x, "distinto": True} for x in f.pop("guardadas")])
    f.update(estado="lida", aviso="")


def tirar(r, foto):
    """Tira a foto e as linhas que vieram só dela."""
    r["folhas"] = [f for f in r["folhas"] if f["foto"] != foto]
    saida = []
    for x in r["itens"]:
        if x.get("nota") == foto and not x.get("so_nota"):  # a linha do caderno continua, sem a nota
            x = {k: v for k, v in x.items() if k not in ("nota", "lido", "doc", "cnpj")}
        elif x["foto"] == foto:
            continue
        if x.get("foto2") == foto:
            x = {k: v for k, v in x.items() if k != "foto2"}
        if x.get("outra", {}).get("foto") == foto:
            x = {k: v for k, v in x.items() if k != "outra"}
        saida.append(x)
    r["itens"] = saida if r["folhas"] else [x for x in saida if not x.get("tarifa")]
    for f in r["folhas"]:
        if f.get("de") == foto:  # a cópia passa a valer no lugar da que saiu
            r["itens"] = em_ordem(r["itens"] + f.pop("guardadas"))
            f.update(estado="lida", aviso="")
            del f["de"]
    return r


def repetidos(r, lancamentos):
    """Pergunta sobre a linha que parece já estar no caixa ou aparece duas vezes."""
    vistos = {}
    for x in lancamentos:
        if x["tipo"] in ("entrada", "compra"):
            vistos[x["tipo"], x["data"], x["atual"]] = f"Mesmo dia e valor do lançamento {x['num']} ({x['quem']}), que já está no caixa."
    for x in r["itens"]:
        k = (x["tipo"], x["data"], x["valor"])
        x["repetido"] = ""
        if x.get("tarifa"):  # o código dela já impede contar duas vezes
            continue
        if x["valor"] and x["data"]:
            if not x.get("distinto"):
                x["repetido"] = vistos.get(k, "")
            vistos.setdefault(k, f"Mesmo dia e valor de outra linha ({x['quem'] or x['escrito']}), da {numero(r, x['foto'])}.")
    return r["itens"]


def periodo(r):
    """Primeiro e último dia da folha, contando os saldos escritos nela."""
    dias = [x["data"] for x in r["itens"] if x["data"] and not x.get("tarifa")] + [s["data"] for f in r["folhas"] if f["estado"] == "lida" for s in f.get("saldos", []) if s["data"]]
    return (min(dias), max(dias)) if dias else ("", "")


def por_tarifas(r, taxas, usadas, fechados, de_novo=True):
    """Põe no rascunho as taxas do extrato que são do período da folha. Devolve quantas entraram, a soma e por que as outras ficaram de fora."""
    de, ate = periodo(r)
    tem, conta = {x.get("tarifa") for x in r["itens"]}, {"postas": 0, "soma": 0, "outras": 0, "usadas": 0}
    vistas = r.setdefault("taxas", [])
    for t in taxas:
        # mês que os sócios já assinaram não muda: a taxa fica no dia da cobrança
        dia = t["cobrada"] if t["dia"][:7] in fechados else t["dia"]
        if not de or not de <= dia <= ate:
            conta["outras"] += 1
        elif t["codigo"] in usadas:
            conta["usadas"] += 1
        elif t["codigo"] not in tem and (de_novo or t["codigo"] not in vistas):
            tem.add(t["codigo"])
            vistas.append(t["codigo"])
            conta["postas"] += 1
            conta["soma"] += t["valor"]
            r["itens"].append({"foto": "", "escrito": f"{t['texto']}, R$ {reais(t['valor'])}, cobrada em {_dia(t['cobrada'])}", "tipo": "compra", "data": dia, "duvidas": [] if t["certo"] else ["data"], **da_tarifa(t)})
    r["itens"] = em_ordem(r["itens"])
    return conta


def da_tarifa(t):
    nome = re.sub(r"\s*\d\d/\d\d/\d{4}", "", t["texto"]).strip()[:120]
    return {"valor": t["valor"], "quem": t["banco"], "desc": f"{nome}, cobrada em {_dia(t['cobrada'])}", "obra": "Taxas do banco", "categoria": "Tarifa bancária",
            "forma": "Débito em conta", "tarifa": t["codigo"]}


def saldo_inicial(r, lancamentos):
    """O saldo mais antigo do papel, para oferecer como ponto de partida quando o caixa ainda não tem nada antes dele."""
    s = min((s for f in r["folhas"] if f["estado"] == "lida" for s in f.get("saldos", []) if s["data"]), key=lambda s: s["data"], default=None)
    antes = s and any(x["tipo"] == "entrada" and x["data"] <= s["data"] for x in [*lancamentos, *r["itens"]])
    return s if s and not antes else None


def saldos(r):
    """Confere os saldos escritos no papel: o primeiro, mais o que entrou, menos o que saiu, tem de dar o último."""
    s = sorted((s for f in r["folhas"] if f["estado"] == "lida" for s in f.get("saldos", []) if s["data"]), key=lambda s: s["data"])
    if len(s) < 2 or s[0]["data"] == s[-1]["data"]:
        return ""
    de, ate = s[0], s[-1]
    conta = lambda comeco: sum(x["valor"] * (1 if x["tipo"] == "entrada" else -1) for x in r["itens"] if x["data"] and comeco(x["data"]) and x["data"] <= ate["data"] and not x.get("inicial"))
    # o papel não diz se o primeiro saldo é de antes ou de depois das compras daquele dia: valem os dois
    com, sem = (de["valor"] + conta(f) for f in (lambda d: d >= de["data"], lambda d: d > de["data"]))
    if ate["valor"] in (com, sem):
        return ""
    perto = min(com, sem, key=lambda v: abs(v - ate["valor"]))
    falta = ate["valor"] - perto
    return (f"O papel diz R$ {reais(de['valor'])} no caixa em {_dia(de['data'])} e R$ {reais(ate['valor'])} em {_dia(ate['data'])}. Pelas linhas, sobrariam R$ {reais(perto)}: "
            f"{'faltam' if falta < 0 else 'sobram'} R$ {reais(abs(falta))} no papel. Pode haver um valor lido errado ou {'uma compra' if falta < 0 else 'uma entrada'} que não foi anotada.")


def totais(r):
    """Compara o total escrito em cada folha com a soma das linhas."""
    def somas(itens):
        e, c = (sum(x["valor"] for x in itens if x["tipo"] == t) for t in ("entrada", "compra"))
        return {e, c, e - c, c - e, e + c}
    saida = {}
    for f in r["folhas"]:
        t = f.get("total")
        da = [x for x in r["itens"] if f["foto"] in (x["foto"], x.get("foto2"))]
        if f["estado"] != "lida" or not t or not da:
            continue
        partes = {}
        for x in da:
            partes.setdefault(x.get("parte", ""), []).append(x)
        if t not in somas(da) | somas(r["itens"]) | set().union(*(somas(p) for p in partes.values())):
            e, c = (sum(x["valor"] for x in da if x["tipo"] == k) for k in ("entrada", "compra"))
            saida[f["foto"]] = f"O total escrito no papel é R$ {reais(t)}, mas as linhas somam R$ {reais(e)} de entradas e R$ {reais(c)} de compras. Pode faltar uma linha ou haver um valor errado."
    return saida
