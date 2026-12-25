"""Leitura do extrato do banco (OFX) e comparação com o que foi declarado."""
import io
import re
from datetime import date

from .livro import Erro

TAMANHO_MAXIMO = 5 * 1024 * 1024
ITENS_MAXIMO = 5000
# Formas que passam pela conta do banco no valor exato e em poucos dias
NO_BANCO = {"Pix", "Transferência", "Boleto", "Cartão de débito", "Cheque"}
PRAZO = 5  # dias de diferença aceitos entre a declaração e o banco


def ler_ofx(bruto):
    """Devolve um extrato por conta, pronto para virar registro."""
    from ofxparse import OfxParser
    if len(bruto) > TAMANHO_MAXIMO:
        raise Erro("O extrato é grande demais. Exporte um período menor.")
    if b"<OFX>" not in bruto.upper():
        raise Erro("Este arquivo não é um extrato OFX. No site do banco, escolha o formato OFX ou Money.")
    try:
        ofx = OfxParser.parse(io.BytesIO(bruto))
        contas = [c for c in ofx.accounts if getattr(c, "statement", None) is not None and hasattr(c.statement, "transactions")]
        saida = []
        for c in contas:
            itens = [{"id": str(t.id or "")[:80], "data": t.date.date().isoformat(), "valor": int(round(t.amount * 100)),
                      "texto": re.sub(r"\s+", " ", " ".join(filter(None, (str(t.payee or ""), str(t.memo or ""))))).strip()[:120]}
                     for t in c.statement.transactions]
            itens = [i for i in itens if i["valor"]]
            if not itens:
                continue
            datas = [i["data"] for i in itens]
            limite = lambda v, padrao: v.date().isoformat() if hasattr(v, "date") else padrao
            inicio = min(limite(c.statement.start_date, min(datas)), min(datas))
            fim = max(min(limite(c.statement.end_date, max(datas)), date.today().isoformat()), max(datas))
            numero = re.sub(r"\W", "", str(c.account_id or ""))
            saida.append({"banco": str(c.routing_number or "")[:20], "conta": numero[-4:], "inicio": inicio, "fim": fim, "itens": itens})
    except Exception:
        raise Erro("Não consegui ler este extrato. Exporte de novo no formato OFX.") from None
    if not saida:
        raise Erro("Este extrato não tem movimentos.")
    if any(len(e["itens"]) > ITENS_MAXIMO for e in saida):
        raise Erro("O extrato tem movimentos demais. Exporte um período menor.")
    return saida


def conferir(lancamentos, extratos, justificativas):
    """Cruza banco e declarações. Cada movimento só casa com um lançamento."""
    motivos = {(j["ref"], j["item"]): j for j in justificativas}
    movimentos, vistos = [], {}
    for e in extratos:
        repetidos = {}
        for i, m in enumerate(e["itens"]):
            # Dois extratos do mesmo período trazem o mesmo movimento. Dentro de um só, iguais são movimentos distintos.
            base = (e["banco"], e["conta"], m["id"], m["data"], m["valor"], m["texto"])
            repetidos[base] = repetidos.get(base, 0) + 1
            chave = (*base, repetidos[base])
            motivo = motivos.get((e["hash"], i))
            if chave in vistos:
                vistos[chave]["motivo"] = vistos[chave]["motivo"] or motivo
                continue
            vistos[chave] = {**m, "ref": e["hash"], "item": i, "conta": e["conta"], "motivo": motivo, "num": 0}
            movimentos.append(vistos[chave])

    candidatos = [x for x in lancamentos if x["tipo"] != "correcao" and x["atual"] and x["forma"] in NO_BANCO]
    pares = []
    for a, m in enumerate(movimentos):
        for b, x in enumerate(candidatos):
            if (m["valor"] > 0) == (x["tipo"] == "entrada") and abs(m["valor"]) == x["atual"]:
                dias = abs((date.fromisoformat(m["data"]) - date.fromisoformat(x["data"])).days)
                if dias <= PRAZO:
                    pares.append((dias, a, b))
    usados_m, usados_x = set(), set()
    for _, a, b in sorted(pares):
        if a not in usados_m and b not in usados_x:
            usados_m.add(a)
            usados_x.add(b)
            movimentos[a]["num"] = candidatos[b]["num"]

    faltam_no_banco = []
    for b, x in enumerate(candidatos):
        if b in usados_x:
            continue
        dia = date.fromisoformat(x["data"])
        if any(e["inicio"] <= x["data"] and (date.fromisoformat(e["fim"]) - dia).days >= PRAZO for e in extratos):
            faltam_no_banco.append(x["num"])
    return {
        "pendentes": sorted((m for m in movimentos if not m["num"] and not m["motivo"]), key=lambda m: m["data"], reverse=True),
        "justificados": [m for m in movimentos if not m["num"] and m["motivo"]],
        "conferidos": len(usados_m), "total": len(movimentos), "semBanco": faltam_no_banco,
    }
