"""Leitura do extrato do banco (OFX ou PDF), taxas avulsas e comparação com o que foi declarado."""
import hashlib
import io
import re
from datetime import date, timedelta

from .livro import Erro

TAMANHO_MAXIMO = 5 * 1024 * 1024
ITENS_MAXIMO = 5000
# Formas que passam pela conta do banco no valor exato e em poucos dias
NO_BANCO = {"Pix", "Transferência", "Boleto", "Cartão de débito", "Cheque", "Débito em conta"}
PRAZO = 5  # dias de diferença aceitos entre a declaração e o banco


def ler(bruto):
    return ler_pdf(bruto) if bruto.lstrip()[:5] == b"%PDF-" else ler_ofx(bruto)


_DINHEIRO = r"(-?)\s*R\$\s*(-?)\s*([\d.]+,\d\d)(?!\d)"
_MOVIMENTO = re.compile(r"(?<![\d/])(\d\d/\d\d/\d{4})\s+((?:(?!R\$).){1,300}?)\s*" + _DINHEIRO + r"\s+" + _DINHEIRO, re.S)


def _iso(d):
    return date(int(d[6:]), int(d[3:5]), int(d[:2])).isoformat()


def _centavos(*partes):
    return (-1 if "-" in partes[:2] else 1) * int(re.sub(r"\D", "", partes[2]))


def ler_pdf(bruto):
    """Extrato em PDF do Santander Empresas. Só aceita se o saldo de cada linha confirmar os valores lidos."""
    import pypdfium2
    if len(bruto) > TAMANHO_MAXIMO:
        raise Erro("O extrato é grande demais. Exporte um período menor.")
    try:
        pdf = pypdfium2.PdfDocument(bruto)
        texto = "\n".join(p.get_textpage().get_text_range() for p in pdf).replace("\r", "")
        pdf.close()
    except Exception:
        raise Erro("Não consegui abrir este PDF. Se ele tem senha, exporte o extrato em OFX.") from None
    if "santander" not in texto.casefold():
        raise Erro("Ainda não sei ler o extrato em PDF deste banco. No site do banco, exporte em OFX ou Money.")
    try:
        linhas = [(_iso(m[1]), re.sub(r"\s+", " ", m[2]).strip(" -"), _centavos(*m.group(3, 4, 5)), _centavos(*m.group(6, 7, 8))) for m in _MOVIMENTO.finditer(texto)]
        periodo = re.search(r"Per[ií]odos?:\s*(\d\d/\d\d/\d{4})\s*a\s*(\d\d/\d\d/\d{4})", texto)
        inicio, fim = (_iso(d) for d in periodo.groups()) if periodo else (None, None)
    except ValueError:
        linhas = []
    if not linhas:
        raise Erro("Não achei movimentos neste PDF. Exporte o extrato em OFX.")
    novo_em_cima = all(a[3] == b[3] + a[2] for a, b in zip(linhas, linhas[1:]))
    if not novo_em_cima and not all(b[3] == a[3] + b[2] for a, b in zip(linhas, linhas[1:])):
        raise Erro("Os valores deste PDF não fecham com o saldo de cada linha. Exporte o extrato em OFX.")
    itens = []
    for dia, t, valor, _ in linhas[::-1] if novo_em_cima else linhas:
        m = re.fullmatch(r"(.*\S)\s+(\d{6,})", t)  # a coluna Documento
        itens.append({"id": m[2] if m else "", "data": dia, "valor": valor, "texto": (m[1] if m else t)[:120]})
    itens = [i for i in itens if i["valor"]]
    if len(itens) > ITENS_MAXIMO:
        raise Erro("O extrato tem movimentos demais. Exporte um período menor.")
    datas = [i["data"] for i in itens]
    conta = re.search(r"Conta:\s*([\d.\-]+)", texto)
    return [{"banco": "033", "conta": re.sub(r"\D", "", conta[1])[-4:] if conta else "", "inicio": min(datas + [inicio or datas[0]]),
             "fim": max(datas + [min(fim or datas[0], date.today().isoformat())]), "itens": itens}]


BANCOS = {"33": "Banco Santander", "1": "Banco do Brasil", "104": "Caixa Econômica Federal", "237": "Bradesco", "341": "Itaú", "748": "Sicredi", "756": "Sicoob", "260": "Nubank", "77": "Banco Inter"}


def tarifas(e):
    """Taxas avulsas de um extrato. Cada uma tem um código próprio, o mesmo em qualquer extrato que a mostre,
    e o dia da operação que a gerou, que costuma ser anterior ao da cobrança."""
    saida, vezes = [], {}
    banco = e["banco"].lstrip("0")
    for i, m in enumerate(e["itens"]):
        if m["valor"] > 0 or not re.search(r"(?i)\b(tarifas?|taxas?|tar)\b", m["texto"]) or re.search(r"(?i)cesta|pacote|mensal|manuten", m["texto"]):
            continue
        dia = ""
        if d := re.search(r"(?<!\d)(\d\d/\d\d/\d{4})(?!\d)", m["texto"]):
            try:
                dia = _iso(d[1])
            except ValueError:
                pass
            if not (date.fromisoformat(m["data"]) - timedelta(days=60)).isoformat() <= dia <= m["data"]:
                dia = ""
        base = (banco, e["conta"], m["data"], m["valor"])  # sem o texto, que muda entre o PDF e o OFX
        vezes[base] = vezes.get(base, 0) + 1
        certo = bool(dia)
        if not dia:  # o banco não disse: vale o último dia anterior com Pix, e o sócio confere
            dia = max((x["data"] for x in e["itens"] if x["data"] < m["data"] and x["valor"] < 0 and re.search(r"(?i)\bpix\b", x["texto"]) and not re.search(r"(?i)tarifa|taxa", x["texto"])), default=m["data"])
        saida.append({"item": i, "codigo": hashlib.sha256(repr((*base, vezes[base])).encode()).hexdigest(), "cobrada": m["data"], "dia": dia, "certo": certo,
                      "valor": -m["valor"], "texto": m["texto"], "banco": BANCOS.get(banco, "Banco")})
    return saida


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
        repetidos, taxas = {}, {t["item"]: t["codigo"] for t in tarifas(e)}
        for i, m in enumerate(e["itens"]):
            # Dois extratos do mesmo período trazem o mesmo movimento. Dentro de um só, iguais são movimentos distintos.
            # O texto e o código mudam entre o PDF e o OFX, então a conta é pela quantidade de movimentos iguais no dia.
            base = (e["banco"].lstrip("0"), e["conta"], m["data"], m["valor"])
            repetidos[base] = repetidos.get(base, 0) + 1
            chave = (*base, repetidos[base])
            motivo = motivos.get((e["hash"], i))
            if chave in vistos:
                vistos[chave]["motivo"] = vistos[chave]["motivo"] or motivo
                continue
            vistos[chave] = {**m, "ref": e["hash"], "item": i, "conta": e["conta"], "motivo": motivo, "num": 0, "tarifa": taxas.get(i, "")}
            movimentos.append(vistos[chave])

    lancadas = {x["tarifa"]: x["num"] for x in lancamentos if x.get("tarifa") and x["atual"]}
    usados_m, usados_x = set(), set()
    for a, m in enumerate(movimentos):
        if m["tarifa"] in lancadas:
            usados_m.add(a)
            m["num"] = lancadas[m["tarifa"]]
    candidatos = [x for x in lancamentos if x["tipo"] != "correcao" and x["atual"] and x["forma"] in NO_BANCO and not x.get("tarifa")]
    pares = []
    for a, m in enumerate(movimentos):
        for b, x in enumerate(candidatos):
            if (m["valor"] > 0) == (x["tipo"] == "entrada") and abs(m["valor"]) == x["atual"]:
                dias = abs((date.fromisoformat(m["data"]) - date.fromisoformat(x["data"])).days)
                if dias <= PRAZO:
                    pares.append((dias, a, b))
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
