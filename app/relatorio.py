"""Livro-caixa mensal para o contador, em CSV e PDF.

Segue a ordem de data, traz o saldo anterior e mostra cada correção como
lançamento próprio, com a referência do original e o motivo.
"""
import csv
import hashlib
import io
import json
from datetime import date, datetime, timedelta, timezone
from itertools import groupby
from xml.sax.saxutils import escape

from .documentos import formatar

BRASILIA = timezone(timedelta(hours=-3))  # fixo, para os dois sócios fecharem o mês igual
COLUNAS = ["Data", "Selo", "Histórico", "CPF/CNPJ", "Documento", "Forma", "Sócio", "Entrada", "Saída", "Saldo"]


def reais(c):
    s = f"{abs(c) // 100:,}".replace(",", ".") + f",{abs(c) % 100:02d}"
    return "-" + s if c < 0 else s


def _movimentos(lancamentos):
    movimentos = []
    for x in lancamentos:
        if x["tipo"] == "correcao":
            sinal = 1 if x["ref_tipo"] == "entrada" else -1
            dia = datetime.fromisoformat(x["em"]).astimezone(BRASILIA).date()
            texto = f"Correção do lançamento {x['ref'][:12]} ({x['ref_quem']}, de {x['ref_data']}): {x['motivo']}"
            m = {"efeito": sinal * x["delta"], "entrada": x["ref_tipo"] == "entrada", "valor": x["delta"], "doc": "", "cnpj": "", "forma": ""}
        else:
            entrada = x["tipo"] == "entrada"
            dia = date.fromisoformat(x["data"])
            det = "Recebimento" if entrada else f"{x['categoria']}: {x['desc']}"
            texto = f"{x['quem']}. {det}. Obra: {x['obra']}"
            m = {"efeito": x["valor"] if entrada else -x["valor"], "entrada": entrada, "valor": x["valor"],
                 "doc": x["doc"], "cnpj": formatar(x["cnpj"]), "forma": x["forma"]}
        movimentos.append({**m, "dia": dia, "ordem": (dia, x["num"]), "texto": texto, "socio": x["socio"], "selo": x["hash"][:12], "hash": x["hash"]})
    movimentos.sort(key=lambda m: m["ordem"])
    return movimentos


def _limites(ano, mes):
    return date(ano, mes, 1), date(ano + mes // 12, mes % 12 + 1, 1)


def fechar(lancamentos, ano, mes):
    """Totais do mês e um selo que muda se qualquer registro do mês ou o saldo anterior mudar."""
    movimentos, (inicio, fim) = _movimentos(lancamentos), _limites(ano, mes)
    do_mes = [m for m in movimentos if inicio <= m["dia"] < fim]
    anterior = sum(m["efeito"] for m in movimentos if m["dia"] < inicio)
    entrou = sum(m["efeito"] for m in do_mes if m["entrada"])
    saiu = -sum(m["efeito"] for m in do_mes if not m["entrada"])
    base = [f"{ano}-{mes:02d}", anterior, entrou, saiu, sorted(m["hash"] for m in do_mes)]
    return {"anterior": anterior, "entrou": entrou, "saiu": saiu, "final": anterior + entrou - saiu, "quantos": len(do_mes),
            "selo": hashlib.sha256(json.dumps(base, separators=(",", ":")).encode()).hexdigest()}


def montar(lancamentos, ano, mes):
    """Devolve (saldo anterior, linhas, saldo final). Valores em centavos."""
    movimentos, (inicio, fim) = _movimentos(lancamentos), _limites(ano, mes)
    saldo = anterior = sum(m["efeito"] for m in movimentos if m["dia"] < inicio)
    linhas = []
    for m in movimentos:
        if inicio <= m["dia"] < fim:
            saldo += m["efeito"]
            linhas.append([m["dia"].strftime("%d/%m/%Y"), m["selo"], m["texto"], m["cnpj"], m["doc"], m["forma"], m["socio"],
                           reais(m["valor"]) if m["entrada"] else "", "" if m["entrada"] else reais(m["valor"]), reais(saldo)])
    return anterior, linhas, saldo


def _seguro(t):
    """Impede que um texto digitado vire fórmula ao abrir no Excel."""
    return "'" + t if t[:1] in ("=", "+", "-", "@", "\t", "\r") else t


def em_csv(anterior, linhas, final):
    s = io.StringIO()
    w = csv.writer(s, delimiter=";")
    w.writerow(COLUNAS)
    w.writerow(["", "", "Saldo anterior"] + [""] * 6 + [reais(anterior)])
    for l in linhas:
        w.writerow([_seguro(c) if i in (2, 4, 5, 6) else c for i, c in enumerate(l)])
    w.writerow(["", "", "Saldo final"] + [""] * 6 + [reais(final)])
    return s.getvalue().encode("utf-8-sig")


def em_pdf(anterior, linhas, final, ano, mes, empresa, cnpj, assinaturas=(), final_do_mes=(), rascunho=False):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    t = ParagraphStyle("t", fontName="Helvetica", fontSize=7.5, leading=9)
    d = ParagraphStyle("d", parent=t, alignment=2)
    n = ParagraphStyle("n", parent=t, fontName="Helvetica-Bold")
    nd = ParagraphStyle("nd", parent=n, alignment=2)
    p = lambda s, e=t: Paragraph(escape(s), e)
    vazio = [""] * 6
    corpo = [[p(c, nd if i > 6 else n) for i, c in enumerate(COLUNAS)], ["", "", p("Saldo anterior", n), *vazio, p(reais(anterior), nd)]]
    # cada lançamento em sua linha e, embaixo, a soma do dia
    somas, soma = [], lambda ls, i: sum(int(l[i].replace(".", "").replace(",", "")) for l in ls if l[i])
    total = lambda nome, ls, saldo: ["", "", p(nome, n), *vazio[:4], *(p(reais(soma(ls, i)) if any(l[i] for l in ls) else "", nd) for i in (7, 8)), p(saldo, nd)]
    for dia, do_dia in groupby(linhas, key=lambda l: l[0]):
        do_dia = list(do_dia)
        corpo += [[p(c, d if i > 6 else t) for i, c in enumerate(l)] for l in do_dia]
        somas.append(len(corpo))
        corpo.append(total(f"Total do dia {dia}", do_dia, do_dia[-1][9]))
    if linhas:
        corpo.append(total("Total do mês", linhas, ""))
    corpo.append(["", "", p("Saldo final", n), *vazio, p(reais(final), nd)])
    tab = Table(corpo, repeatRows=1, colWidths=[x * mm for x in (18, 22, 77, 30, 22, 22, 22, 21, 21, 22)])
    tab.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.grey),
                             ("LINEBELOW", (0, 0), (-1, 0), 1, colors.HexColor("#CC2218")), ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                             *(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#EEEEEE")) for i in somas), *(("NOSPLIT", (0, i - 1), (-1, i)) for i in somas)]))
    s = io.BytesIO()
    titulo = f"Livro-caixa {mes:02d}/{ano}"
    emitido = ("Rascunho gerado" if rascunho else "Relatório emitido") + datetime.now(BRASILIA).strftime(" em %d/%m/%Y às %H:%M:%S (horário de Brasília)")

    def rodape(c, doc):
        c.setFont("Helvetica", 7)
        c.drawString(10 * mm, 7 * mm, "Valores em reais. Controle gerencial gerado pelo Caixa AJ. Não substitui a escrituração feita pelo contador.")
        c.drawRightString(287 * mm, 7 * mm, f"{emitido}. Folha {doc.page}")
    SimpleDocTemplate(s, pagesize=landscape(A4), leftMargin=10 * mm, rightMargin=10 * mm, topMargin=12 * mm, bottomMargin=14 * mm, title=titulo).build([
        Paragraph(escape(empresa), ParagraphStyle("e", fontName="Helvetica-Bold", fontSize=14, leading=18)),
        p(f"CNPJ {formatar(cnpj)}" if cnpj else "CNPJ não informado"),
        Paragraph(titulo, ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=11, leading=18)), p(emitido + ".", n), Spacer(1, 2 * mm), tab, Spacer(1, 6 * mm),
        *([p("Prestação de contas entre os sócios (assinatura eletrônica do Caixa AJ)", n), *map(p, assinaturas)] if assinaturas else []), *map(p, final_do_mes), Spacer(1, 10 * mm),
        Table([["_" * 45, "_" * 45, "_" * 45], ["Sócio", "Sócio", "Contador e CRC"]], style=[("ALIGN", (0, 0), (-1, -1), "CENTER"), ("FONTSIZE", (0, 0), (-1, -1), 8), ("NOSPLIT", (0, 0), (-1, -1))]),
    ], onFirstPage=rodape, onLaterPages=rodape)
    return s.getvalue()


def ficha(empresa, codigo, socios):
    """Ficha de recuperação: o que é preciso para trazer tudo de volta em um computador novo."""
    from reportlab.graphics.barcode.qr import QrCodeWidget
    from reportlab.graphics.shapes import Drawing
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    texto = ParagraphStyle("t", fontName="Helvetica", fontSize=11, leading=15, spaceAfter=8)
    titulo = ParagraphStyle("h", parent=texto, fontName="Helvetica-Bold", fontSize=18, leading=23)
    mono = ParagraphStyle("m", parent=texto, fontName="Courier", fontSize=9.5, leading=13, splitLongWords=1)
    p = lambda t, e=texto: Paragraph(escape(t), e)
    q = QrCodeWidget(codigo, barLevel="L")
    x0, y0, x1, y1 = q.getBounds()
    lado = 230
    d = Drawing(lado, lado, transform=[lado / (x1 - x0), 0, 0, lado / (y1 - y0), 0, 0])
    d.add(q)
    saida = io.BytesIO()
    SimpleDocTemplate(saida, pagesize=A4, leftMargin=56, rightMargin=56, topMargin=50, bottomMargin=50, title="Ficha de recuperação do Caixa AJ").build([
        p("Ficha de recuperação do Caixa AJ", titulo), p(f"{empresa}. Sócios: {', '.join(socios)}."),
        p("Guarde esta ficha fora do computador, em lugar fechado, como um cofre. Quem tem o código abaixo consegue ler os dados do caixa. Não mande por e-mail nem por grupo."),
        p("Para recuperar tudo em um computador novo:"),
        p("1. Baixe o CaixaAJ e abra."), p('2. Clique em "Usar código de conexão" e cole o código desta ficha. O QR code traz o mesmo texto.'),
        p("3. Confirme os dois sócios e entre com a sua senha de sempre."),
        p("A senha não está nesta ficha e ninguém consegue recuperá-la. Sem ela, dá para ver os dados, mas não para lançar em seu nome."),
        Spacer(1, 6), p(codigo, mono), Spacer(1, 6), d])
    return saida.getvalue()
