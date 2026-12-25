"""Livro-caixa mensal para o contador, em CSV e PDF.

Segue a ordem de data, traz o saldo anterior e mostra cada correção como
lançamento próprio, com a referência do original e o motivo.
"""
import csv
import io
from datetime import date, datetime
from xml.sax.saxutils import escape

from .documentos import formatar

COLUNAS = ["Data", "Selo", "Histórico", "CPF/CNPJ", "Documento", "Forma", "Sócio", "Entrada", "Saída", "Saldo"]


def reais(c):
    s = f"{abs(c) // 100:,}".replace(",", ".") + f",{abs(c) % 100:02d}"
    return "-" + s if c < 0 else s


def montar(lancamentos, ano, mes):
    """Devolve (saldo anterior, linhas, saldo final). Valores em centavos."""
    movimentos = []
    for x in lancamentos:
        if x["tipo"] == "correcao":
            sinal = 1 if x["ref_tipo"] == "entrada" else -1
            dia = datetime.fromisoformat(x["em"]).astimezone().date()
            texto = f"Correção do lançamento {x['ref'][:12]} ({x['ref_quem']}, de {x['ref_data']}): {x['motivo']}"
            m = {"efeito": sinal * x["delta"], "entrada": x["ref_tipo"] == "entrada", "valor": x["delta"], "doc": "", "cnpj": "", "forma": ""}
        else:
            entrada = x["tipo"] == "entrada"
            dia = date.fromisoformat(x["data"])
            det = "Recebimento" if entrada else f"{x['categoria']}: {x['desc']}"
            texto = f"{x['quem']}. {det}. Obra: {x['obra']}"
            m = {"efeito": x["valor"] if entrada else -x["valor"], "entrada": entrada, "valor": x["valor"],
                 "doc": x["doc"], "cnpj": formatar(x["cnpj"]), "forma": x["forma"]}
        movimentos.append({**m, "dia": dia, "ordem": (dia, x["num"]), "texto": texto, "socio": x["socio"], "selo": x["hash"][:12]})
    movimentos.sort(key=lambda m: m["ordem"])
    inicio = date(ano, mes, 1)
    fim = date(ano + mes // 12, mes % 12 + 1, 1)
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


def em_pdf(anterior, linhas, final, ano, mes, empresa, cnpj):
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
    corpo += [[p(c, d if i > 6 else t) for i, c in enumerate(l)] for l in linhas]
    corpo.append(["", "", p("Saldo final", n), *vazio, p(reais(final), nd)])
    tab = Table(corpo, repeatRows=1, colWidths=[x * mm for x in (18, 22, 77, 30, 22, 22, 22, 21, 21, 22)])
    tab.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.grey),
                             ("LINEBELOW", (0, 0), (-1, 0), 1, colors.HexColor("#CC2218")), ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 2)]))
    s = io.BytesIO()
    titulo = f"Livro-caixa {mes:02d}/{ano}"

    def rodape(c, doc):
        c.setFont("Helvetica", 7)
        c.drawString(10 * mm, 7 * mm, "Valores em reais. Controle gerencial gerado pelo Caixa AJ. Não substitui a escrituração feita pelo contador.")
        c.drawRightString(287 * mm, 7 * mm, f"Folha {doc.page}")
    SimpleDocTemplate(s, pagesize=landscape(A4), leftMargin=10 * mm, rightMargin=10 * mm, topMargin=12 * mm, bottomMargin=14 * mm, title=titulo).build([
        Paragraph(escape(empresa), ParagraphStyle("e", fontName="Helvetica-Bold", fontSize=14, leading=18)),
        p(f"CNPJ {formatar(cnpj)}" if cnpj else "CNPJ não informado"),
        Paragraph(titulo, ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=11, leading=18)), tab, Spacer(1, 18 * mm),
        Table([["_" * 45, "_" * 45, "_" * 45], ["Sócio", "Sócio", "Contador e CRC"]], style=[("ALIGN", (0, 0), (-1, -1), "CENTER"), ("FONTSIZE", (0, 0), (-1, -1), 8)]),
    ], onFirstPage=rodape, onLaterPages=rodape)
    return s.getvalue()
