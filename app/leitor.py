"""Leitura da foto da nota no próprio computador, sem internet (RapidOCR)."""
import io
import re
import threading
from datetime import date

from PIL import Image, ImageOps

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


VALOR = re.compile(r"(?<![\d.,])(\d{1,3}(?:[. ]\d{3})+|\d+)\s?,\s?(\d{2})(?![\d,])")


def interpretar(linhas):
    """Extrai valores, total, data e CNPJ das linhas de texto da nota."""
    valores, totais, dia, cnpj = [], [], "", ""
    for linha in linhas:
        achados = [int(re.sub(r"\D", "", a) + b) for a, b in VALOR.findall(linha)]
        achados = [v for v in achados if 0 < v <= 10**11]
        valores += achados
        chave = linha.upper()
        if achados and re.search(r"TOTAL|A PAGAR|VALOR PAGO", chave) and not re.search(r"TRIBUT|IMPOSTO|DESCONTO|ITENS", chave):
            totais.append((bool(re.search(r"A PAGAR|TOTAL R\$|TOTAL DA NOTA", chave)), achados[-1]))
        if not dia:
            for d, m, a in re.findall(r"(\d{2})[/-](\d{2})[/-](\d{4})", linha):
                try:
                    lida = date(int(a), int(m), int(d))
                except ValueError:
                    continue
                if date(2000, 1, 1) <= lida <= date.today():
                    dia = lida.isoformat()
                    break
        if not cnpj:
            for c in re.findall(r"[0-9A-Z]{2}[. ]?[0-9A-Z]{3}[. ]?[0-9A-Z]{3}[/ ]?[0-9A-Z]{4}[- ]?\d{2}", chave):
                c = documentos.limpo(c)
                if documentos.cnpj_valido(c):
                    cnpj = c
                    break
    # o rótulo mais específico vence; entre iguais, o maior valor
    total = max(totais)[1] if totais else (max(valores) if valores else 0)
    return {"total": total, "valores": sorted(set(valores))[:200], "data": dia, "cnpj": cnpj}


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


def _em_linhas(caixas, textos):
    """Junta trechos que estão na mesma altura, como rótulo e valor."""
    itens = []
    for c, t in zip(caixas, textos):
        ys, xs = [p[1] for p in c], [p[0] for p in c]
        itens.append(((min(ys) + max(ys)) / 2, max(ys) - min(ys), min(xs), t))
    linhas = []
    for y, alt, x, t in sorted(itens):
        if linhas and abs(linhas[-1]["y"] - y) < 0.5 * max(alt, 1):
            linhas[-1]["t"].append((x, t))
        else:
            linhas.append({"y": y, "t": [(x, t)]})
    return ["  ".join(t for _, t in sorted(l["t"])) for l in linhas]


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
    return interpretar(_em_linhas(r.boxes.tolist(), r.txts))
