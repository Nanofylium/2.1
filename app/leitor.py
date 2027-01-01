"""Leitura da foto da nota no próprio computador, sem internet (RapidOCR)."""
import io
import re
import threading
from datetime import date

from PIL import Image, ImageOps, ImageStat

from . import documentos
from .livro import Erro

Image.MAX_IMAGE_PIXELS = 60_000_000
_motor, _trava = None, threading.Lock()


def preparar_foto(bruto):
    """Reduz a foto e descarta metadados, como a localização do celular."""
    try:
        img = Image.open(io.BytesIO(bruto), formats=("JPEG", "PNG", "WEBP"))
        img = ImageOps.exif_transpose(img).convert("RGB")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise Erro("Não consegui abrir a foto. Use uma imagem JPG, PNG ou WEBP.") from None
    img.thumbnail((2000, 2000))
    saida = io.BytesIO()
    img.save(saida, "JPEG", quality=82)
    return saida.getvalue()


def escura(jpeg):
    return ImageStat.Stat(Image.open(io.BytesIO(jpeg)).convert("L")).mean[0] < 60


def girar(jpeg):
    """Um quarto de volta para a direita."""
    saida = io.BytesIO()
    Image.open(io.BytesIO(jpeg)).transpose(Image.Transpose.ROTATE_270).save(saida, "JPEG", quality=90)
    return saida.getvalue()


# o leitor troca vírgula por ponto com frequência; por isso os dois valem como separador dos centavos
VALOR = re.compile(r"(?<![\d.,/-])(\d{1,3}(?:[., ]\d{3})+|\d+)\s?[.,]\s?(\d{2})(?![\d.,/%]|\s?(?:KG|UN|LT)\b)", re.I)
DATA = re.compile(r"(?<![\d./-])(\d{2})[/-](\d{2})[/-](\d{4}(?=\d{2}:)|(?:\d{4}|\d{2})(?![\d/-]))")  # a hora às vezes vem colada
EMISSAO = re.compile(r"EMISS|EMITID|DATA DA NOTA")
NAO_TOTAL = re.compile(r"TRIBUT|IMPOSTO|DESCONTO|ITENS|ICMS|\bIPI\b|FRETE|ACR[EÉ]SCIMO|PRODUTOS|SUBTOTAL|SEGURO|ISSQN|TROCO|SERVI")


def _valores(texto):
    achados = [int(re.sub(r"\D", "", a) + b) for a, b in VALOR.findall(texto)]
    return [v for v in achados if 0 < v <= 10**11]


def _peso(texto):
    """Quanto o rótulo indica o valor final da nota (0: não indica)."""
    t = texto.upper()
    if NAO_TOTAL.search(t):
        return 0
    if re.search(r"[AÀ] ?PAGAR|(TOTAL|L[IÍ]QUIDO) DA NOTA", t):
        return 4
    if re.search(r"\bTOTAL\b", t):
        return 3 if re.search(r"VA?L[OA]?R|\bR[$S]", t) else 2
    return 1 if re.search(r"VALOR PAGO|CART[AÃ]O|CARTCRED|D[EÉ]BITO|CR[EÉ]DITO|\bPIX\b|\bTEF\b", t) else 0


def _datas(linha):
    for d, m, a in DATA.findall(linha):
        try:
            lida = date(int(a) + (2000 if len(a) == 2 else 0), int(m), int(d))
        except ValueError:
            continue
        if date(2000, 1, 1) <= lida <= date.today():
            yield lida.isoformat()


def interpretar(linhas, pares=()):
    """Extrai valores, total, data e CNPJ das linhas de texto da nota.

    `pares` traz rótulos cujo valor está na linha de baixo, como nos quadros do DANFE.
    """
    valores, totais, datas, cnpj, da_chave = [], [], [], "", ""
    for linha in linhas:
        achados, chave = _valores(linha), linha.upper()
        valores += achados
        if achados and _peso(linha):
            totais.append((_peso(linha), achados[-1]))
        datas += [(bool(EMISSAO.search(chave)), d) for d in _datas(linha)]
        for c in re.findall(r"(?<!\d)(?:\d{4} ?){11}(?!\d)", linha):  # o CNPJ da chave é sempre o de quem emitiu
            c = c.replace(" ", "")
            if documentos.chave_valida(c) and documentos.cnpj_valido(c[6:20]):
                da_chave = da_chave or c[6:20]
        if not cnpj:
            for c in re.findall(r"[0-9A-Z]{2}[., ]{0,2}[0-9A-Z]{3}[., ]{0,2}[0-9A-Z]{3}[/ ]{0,2}[0-9A-Z]{4}[-. ]{0,2}\d{2}", chave):
                c = documentos.limpo(c)
                if documentos.cnpj_valido(c):
                    cnpj = c
                    break
    for rotulo, texto in pares:
        if _peso(rotulo) >= 3 and _valores(texto):
            totais.append((_peso(rotulo), _valores(texto)[-1]))
        if EMISSAO.search(rotulo.upper()):
            datas += [(True, d) for d in _datas(texto)]
    # o rótulo mais específico vence; entre iguais, o maior valor
    total = max(totais)[1] if totais else (max(valores) if valores else 0)
    dia = next((d for certa, d in datas if certa), datas[0][1] if datas else "")
    return {"total": total, "valores": sorted(set(valores))[:200], "data": dia, "cnpj": da_chave or cnpj}


def ler_chave(bruto):
    """Lê a chave de acesso no QR code ou no código de barras da nota.

    Só usa o texto do código. O endereço do QR code nunca é aberto.
    """
    import zxingcpp
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(bruto))).convert("L")
    for c in zxingcpp.read_barcodes(img):
        for t in re.findall(r"(?<![0-9A-Z])[0-9]{6}[0-9A-Z]{12}[0-9]{26}(?![0-9A-Z])", c.text):
            if documentos.chave_valida(t):
                return t
    return ""


def _trechos(caixas, textos):
    """Posição de cada trecho com a foto desentortada pela inclinação mais comum do texto."""
    import math
    import statistics
    lados = [(c[1][0] - c[0][0], c[1][1] - c[0][1], c) for c in caixas]
    angulos = [math.atan2(y, x) for x, y, c in lados if math.hypot(x, y) > 4 * math.dist(c[0], c[3])]
    giro = statistics.median(angulos) if angulos else 0
    sen, cos = math.sin(-giro), math.cos(-giro)
    itens = []
    for c, t in zip(caixas, textos):
        p = [(x * cos - y * sen, x * sen + y * cos) for x, y in c]
        alt = max((math.dist(p[0], p[3]) + math.dist(p[1], p[2])) / 2, 1)
        itens.append({"x0": (p[0][0] + p[3][0]) / 2, "x1": (p[1][0] + p[2][0]) / 2, "ye": (p[0][1] + p[3][1]) / 2,
                      "yd": (p[1][1] + p[2][1]) / 2, "alt": alt, "t": t})
    return itens


def _em_linhas(caixas, textos):
    """Junta trechos que estão na mesma altura, como rótulo e valor.

    O papel costuma estar curvo: cada trecho procura a linha cuja ponta direita está mais perto dele.
    """
    linhas = []
    for i in sorted(_trechos(caixas, textos), key=lambda i: i["x0"]):
        perto = []
        for l in linhas:
            u = l[-1]
            if i["x0"] < u["x1"] - u["alt"]:
                continue
            larg = max(u["x1"] - u["x0"], 1)
            # trecho curto não dá inclinação confiável
            sobe = (u["yd"] - u["ye"]) / larg if larg > 6 * u["alt"] else 0
            erro = min(abs(i["ye"] - u["yd"] - sobe * (i["x0"] - u["x1"]) * k) for k in (0, 0.5, 1))
            if erro < 0.6 * min(max(i["alt"], u["alt"]), 1.5 * min(i["alt"], u["alt"])):
                perto.append((erro, id(l), l))
        if perto:
            min(perto)[2].append(i)
        else:
            linhas.append([i])
    linhas.sort(key=lambda l: l[0]["ye"])
    return ["  ".join(i["t"] for i in l) for l in linhas]


def _pares(caixas, textos):
    """Rótulo e o texto logo abaixo dele, para notas em quadros."""
    itens = _trechos(caixas, textos)
    for r in itens:
        if not (_peso(r["t"]) >= 3 or EMISSAO.search(r["t"].upper())) or _valores(r["t"]):
            continue
        y, abaixo = (r["ye"] + r["yd"]) / 2, []
        for i in itens:
            d = (i["ye"] + i["yd"]) / 2 - y
            if 0.6 * r["alt"] < d < 3.5 * r["alt"] and min(i["x1"], r["x1"] + r["alt"]) > max(i["x0"], r["x0"] - r["alt"]):
                abaixo.append((d, i["t"]))
        if abaixo:
            yield r["t"], min(abaixo)[1]


def ler_nota(jpeg):
    global _motor
    import numpy as np
    with _trava:
        if _motor is None:
            from rapidocr import RapidOCR
            _motor = RapidOCR(params={"Global.log_level": "error"})
        rgb = np.asarray(Image.open(io.BytesIO(jpeg)).convert("RGB"))
        r = _motor(rgb[:, :, ::-1])
    if r.boxes is None or not r.txts:
        return interpretar([])
    caixas = r.boxes.tolist()
    return interpretar(_em_linhas(caixas, r.txts), list(_pares(caixas, r.txts)))
